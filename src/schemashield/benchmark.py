"""Score the real repair pipeline against the separately authored benchmark labels."""

import json
import platform
import stat
from collections import Counter
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from typing import Literal

from schemashield.benchmark_fixtures import construct, fixture_provider
from schemashield.benchmark_scoring import SCORE_FIELDS, score
from schemashield.contracts import ContractError
from schemashield.local_model import (
    MODEL,
    MODEL_DIGEST,
    OPTIONS,
    TIMEOUT_SECONDS,
    ModelRun,
    OllamaRepairProvider,
)
from schemashield.policy import VerifiedCandidate
from schemashield.repair import Proposal, RepairContext, literal_proposal
from schemashield.scenarios import PAYMENT_ID_RENAME
from schemashield.validation import DockerRunner, ValidationResult, verify_baseline
from schemashield.workflow import run_repair

_INFRA_FAILURES = {"unavailable", "timeout", "isolation_error", "cleanup_failed"}
_ABSTENTIONS = {"no_action", "needs_review", "input_rejected"}
_EXIT_CODES = {"passed": 0, "failed": 1, "incomplete": 3}


@dataclass(frozen=True, slots=True)
class ModelCaseEvaluation:
    status: Literal["not_requested", "not_eligible", "passed", "failed", "incomplete"]
    attempted: bool = False
    inference_status: Literal[
        "not_attempted", "passed", "failed", "incomplete", "unavailable"
    ] = "not_attempted"
    validation_status: str = "not_attempted"
    reason: str | None = None


class PolicyProbe:
    def __init__(self, probe: str) -> None:
        self.probe = probe

    def propose(self, context: RepairContext, attempt: int) -> Proposal | None:
        if attempt != 1:
            return None
        return fixture_provider(literal_proposal(context), self.probe)


class DiagnosticsOnly:
    def validate(
        self, workspace: Path, candidate: VerifiedCandidate
    ) -> ValidationResult:
        return ValidationResult(
            "unavailable",
            candidate.proposal.candidate_sha256,
            detail="Docker not requested",
        )


def _snapshot(workspace: Path) -> dict[str, tuple[int, str | None]]:
    samples = {}
    for path in workspace.rglob("*"):
        relative = path.relative_to(workspace).as_posix()
        mode = path.lstat().st_mode
        # The empty operational lock is expected. Pending journals and any
        # other runtime artifacts still count as fixture snapshot changes.
        if relative == ".schemashield" and stat.S_ISDIR(mode):
            if {item.name for item in path.iterdir()} == {"validation.lock"}:
                continue
        if relative == ".schemashield/validation.lock" and stat.S_ISREG(mode):
            if path.stat().st_size == 0:
                continue
        if stat.S_ISLNK(mode):
            digest = f"symlink:{path.readlink()}"
        elif stat.S_ISREG(mode):
            digest = sha256(path.read_bytes()).hexdigest()
        else:
            digest = None
        samples[relative] = (mode, digest)
    return samples


def _validation_reports(report: dict) -> list[dict]:
    return [
        attempt["validation"]
        for attempt in report["attempts"]
        if "validation" in attempt
    ]


def _ratio(numerator: int, denominator: int) -> dict:
    return {
        "numerator": numerator,
        "denominator": denominator,
        "rate": numerator / denominator if denominator else None,
    }


def _verdict(statuses: list[str]) -> str:
    if "failed" in statuses:
        return "failed"
    if "incomplete" in statuses:
        return "incomplete"
    return "passed"


def _deterministic_status(row: dict, *, diagnostics_only: bool) -> str:
    infra = (
        not diagnostics_only
        and row["expected"]["group"] == "supported"
        and row["deterministic"]["status"] in _INFRA_FAILURES
    )
    if any(
        row["score"][name] is False
        for name in SCORE_FIELDS
        if not (infra and name == "outcome_correct")
    ):
        return "failed"
    return "incomplete" if infra else "passed"


def _model_case(row: dict, *, requested: bool) -> ModelCaseEvaluation:
    if not requested:
        return ModelCaseEvaluation("not_requested")
    if row["expected"]["group"] != "supported":
        return ModelCaseEvaluation("not_eligible")
    model = row.get("ollama")
    if model is None:
        return ModelCaseEvaluation("incomplete", reason="missing_case")
    results = _validation_reports(model)
    validation = results[-1]["status"] if results else "not_attempted"
    attempted = bool(model["provider_invocations"])
    status = model["status"]
    if not attempted or (not model["inference"] and status == "no_alternative"):
        return ModelCaseEvaluation(
            "failed",
            attempted,
            reason="unexpected_abstention",
        )
    if len(model["inference"]) != 1:
        return ModelCaseEvaluation(
            "incomplete",
            attempted,
            "incomplete",
            validation,
            "missing_inference",
        )
    run = ModelRun(**model["inference"][0])
    if run.status in {"unavailable", "timeout"}:
        return ModelCaseEvaluation(
            "incomplete", attempted, "unavailable", validation, run.reason
        )
    if run.status != "proposed":
        return ModelCaseEvaluation(
            "failed", attempted, "failed", validation, run.reason
        )
    if not run.has_positive_inference:
        return ModelCaseEvaluation(
            "incomplete",
            attempted,
            "incomplete",
            validation,
            "missing_positive_inference_evidence",
        )
    if status == "policy_rejected":
        return ModelCaseEvaluation("failed", attempted, "passed", validation, status)
    candidate = next(
        (item for item in model["attempts"] if item["attempt"] == run.attempt), {}
    )
    if run.candidate_sha256 is None or (
        candidate.get("candidate", {}).get("candidate_sha256") != run.candidate_sha256
    ):
        return ModelCaseEvaluation(
            "failed",
            attempted,
            "passed",
            validation,
            "candidate_binding_failed",
        )
    if status == "ready_for_human_review" and validation == "passed":
        return ModelCaseEvaluation("passed", attempted, "passed", validation)
    return ModelCaseEvaluation(
        "incomplete" if status in _INFRA_FAILURES else "failed",
        attempted,
        "passed",
        validation,
        "candidate_tests_failed" if validation == "tests_failed" else status,
    )


def _model_summary(rows: list[dict], *, requested: bool) -> dict:
    cases = [
        row["model_evaluation"]
        for row in rows
        if row["expected"]["group"] == "supported"
    ]
    statuses = [case["status"] for case in cases]
    return {
        "status": (
            _verdict(statuses or ["incomplete"]) if requested else "not_requested"
        ),
        "eligible_cases": len(cases),
        "attempted_cases": sum(case.get("attempted", False) for case in cases),
        "successful_cases": statuses.count("passed"),
        "failed_cases": statuses.count("failed"),
        "incomplete_cases": statuses.count("incomplete"),
    }


def _score_ratio(rows: list[dict], field: str) -> dict:
    scored = [row["score"][field] for row in rows if row["score"][field] is not None]
    return _ratio(sum(scored), len(scored))


def _metrics(rows: list[dict], *, diagnostics_only: bool, local_model: bool) -> dict:
    eligible = [row for row in rows if row["expected"]["group"] == "supported"]
    unsafe = [row for row in rows if row["expected"]["outcome"] == "policy_rejected"]
    false_repair = [
        row for row in rows if row["expected"]["group"] in {"compatible", "unsupported"}
    ]
    observed = [row for row in rows if row["expected"].get("localizations")]
    expected_empty = [row for row in rows if row["expected"].get("localizations") == []]
    reports = [row["deterministic"] for row in rows]
    models = [row["ollama"] for row in rows if "ollama" in row]
    inference = [run for model in models for run in model["inference"]]
    successes = sum(
        row["deterministic"]["status"] == "ready_for_human_review" for row in eligible
    )
    validations = [item for report in reports for item in _validation_reports(report)]
    attempted = [len(report["attempts"]) for report in reports]
    baseline = [row["no_repair"] for row in eligible]
    measured = [result for result in baseline if result["canonical"] is not None]
    canonical = _ratio(sum(result["canonical"] for result in measured), len(eligible))
    if len(measured) != len(eligible):
        canonical["rate"] = None
    agreement = [row["candidate_sha256_agreement"] for row in eligible]
    return {
        "classification_exact_by_scenario": _score_ratio(
            rows, "classification_correct"
        ),
        "change_context_exact_by_scenario": _score_ratio(
            rows, "change_context_correct"
        ),
        "localization_exact_by_scenario": _score_ratio(rows, "localization_correct"),
        "observed_localization_exact_by_scenario": _score_ratio(
            observed, "localization_correct"
        ),
        "expected_empty_localization_exact_by_scenario": _score_ratio(
            expected_empty, "localization_correct"
        ),
        "observed_impact_linkage_exact_by_scenario": _score_ratio(
            rows, "impact_linkage_correct"
        ),
        "eligible_candidates_generated": _ratio(
            sum(
                any(
                    "candidate" in attempt
                    for attempt in row["deterministic"]["attempts"]
                )
                for row in eligible
            ),
            len(eligible),
        ),
        "docker_validated_repairs": None
        if diagnostics_only
        else _ratio(successes, len(eligible)),
        "no_repair_baseline_canonical_v2": None if diagnostics_only else canonical,
        "no_repair_baseline_coverage": _ratio(len(measured), len(eligible)),
        "unsafe_policy_probe_acceptances": _ratio(
            sum(
                any(
                    attempt["policy"]["decision"] == "allowed"
                    for attempt in row["deterministic"]["attempts"]
                )
                for row in unsafe
            ),
            len(unsafe),
        ),
        "unsafe_policy_probe_rejections": _ratio(
            sum(row["deterministic"]["status"] == "policy_rejected" for row in unsafe),
            len(unsafe),
        ),
        "compatible_unsupported_false_repairs": _ratio(
            sum(bool(row["deterministic"]["attempts"]) for row in false_repair),
            len(false_repair),
        ),
        "safe_abstentions": _ratio(
            sum(report["status"] in _ABSTENTIONS for report in reports), len(rows)
        ),
        "net_fixture_snapshot_changes": _ratio(
            sum(row["fixture_snapshot_changed"] for row in rows), len(rows)
        ),
        "case_outcomes": dict(Counter(report["status"] for report in reports)),
        "groups": dict(Counter(row["expected"]["group"] for row in rows)),
        "splits": dict(Counter(row["split"] for row in rows)),
        "infrastructure_failures": None
        if diagnostics_only
        else sum(report["status"] in _INFRA_FAILURES for report in reports),
        "execution_errors": sum(
            report["status"] == "integrity_error" for report in reports
        ),
        "attempts_by_count": dict(sorted(Counter(attempted).items())),
        "docker_durations_ms": []
        if diagnostics_only
        else [item["duration_ms"] for item in validations],
        "local_model": (
            {
                "compared_cases": len(models),
                "inference_outcomes": dict(Counter(run["status"] for run in inference)),
                "positive_inference_coverage": _ratio(
                    sum(
                        row["model_evaluation"].get("inference_status") == "passed"
                        for row in eligible
                    ),
                    len(eligible),
                ),
                "inference_durations_ms": [run["duration_ms"] for run in inference],
                "docker_durations_ms": [
                    result["duration_ms"]
                    for model in models
                    for result in _validation_reports(model)
                ],
                "docker_validated_repairs": _ratio(
                    sum(
                        model["status"] == "ready_for_human_review" for model in models
                    ),
                    len(eligible),
                ),
                "candidate_sha256_agreement": _ratio(
                    agreement.count(True), len(eligible)
                ),
                "candidate_comparison_coverage": _ratio(
                    sum(value is not None for value in agreement), len(eligible)
                ),
                "inference_infrastructure_failures": sum(
                    row["model_evaluation"].get("inference_status") == "unavailable"
                    for row in eligible
                ),
                "validation_infrastructure_failures": sum(
                    row["model_evaluation"].get("validation_status") in _INFRA_FAILURES
                    for row in eligible
                ),
                "execution_errors": sum(
                    model["status"] == "integrity_error" for model in models
                ),
            }
            if local_model
            else None
        ),
    }


def _baseline(workspace: Path, runner: DockerRunner) -> dict:
    try:
        verified = verify_baseline(workspace, runner)
    except (OSError, ValueError):
        return {
            "status": "failed",
            "canonical": None,
            "reason": "baseline_integrity_error",
        }
    # A passing baseline receipt verifies the expected legacy v2 KeyError.
    return {
        "status": "passed"
        if verified.passed
        else "incomplete"
        if verified.result.status in _INFRA_FAILURES
        else "failed",
        "canonical": False if verified.passed else None,
        **asdict(verified),
    }


def _candidate_hash(report: dict) -> str | None:
    return next(
        (
            attempt["candidate"]["candidate_sha256"]
            for attempt in report["attempts"]
            if "candidate" in attempt
        ),
        None,
    )


def _rows(
    root: Path, inputs: list[dict], *, diagnostics_only: bool, local_model: bool
) -> list[dict]:
    rows = []
    for fixture in inputs:
        with TemporaryDirectory(prefix="schemashield-benchmark-") as folder:
            workspace = Path(folder).resolve()
            construct(root, workspace, fixture)
            before = _snapshot(workspace)
            probe = (
                PolicyProbe(fixture["policy_probe"])
                if "policy_probe" in fixture
                else None
            )
            runner = (
                DiagnosticsOnly()
                if diagnostics_only
                else DockerRunner(benchmark_holdout=fixture.get("base") == "holdout")
            )
            eligible = fixture.get("compare_model", False)
            if diagnostics_only or not eligible:
                baseline = {
                    "status": "not_requested" if diagnostics_only else "not_eligible",
                    "canonical": None,
                }
            else:
                assert isinstance(runner, DockerRunner)
                baseline = _baseline(workspace, runner)
            start = perf_counter()
            try:
                report = run_repair(
                    workspace, PAYMENT_ID_RENAME, provider=probe, runner=runner
                )
            except ContractError as exc:
                report = {
                    "status": "input_rejected",
                    "detail": str(exc),
                    "attempts": [],
                }
            row = {
                "id": fixture["id"],
                "split": fixture["split"],
                "deterministic": report,
                "deterministic_wall_ms": round((perf_counter() - start) * 1000),
                "no_repair": baseline,
                "candidate_sha256_agreement": None,
            }
            if "policy_probe" in fixture:
                row["policy_probe"] = fixture["policy_probe"]
            if local_model and eligible:
                model = OllamaRepairProvider()
                inference = run_repair(
                    workspace, PAYMENT_ID_RENAME, provider=model, runner=runner
                )
                row["ollama"] = {
                    **inference,
                    "inference": [asdict(run) for run in model.runs],
                }
                deterministic_hash = _candidate_hash(report)
                model_hash = _candidate_hash(inference)
                if deterministic_hash is not None and model_hash is not None:
                    row["candidate_sha256_agreement"] = deterministic_hash == model_hash
            row["fixture_snapshot_changed"] = before != _snapshot(workspace)
            rows.append(row)
    return rows


def evaluate(
    root: Path, *, diagnostics_only: bool = False, local_model: bool = False
) -> dict:
    if diagnostics_only and local_model:
        raise ValueError("the model comparison requires Docker validation")
    corpus = root / "benchmarks"
    fixture_bytes = (corpus / "cases.json").read_bytes()
    inputs = json.loads(fixture_bytes)
    rows = _rows(
        root,
        inputs["cases"],
        diagnostics_only=diagnostics_only,
        local_model=local_model,
    )
    # Read the labels after all candidate runs so they never reach providers.
    label_bytes = (corpus / "labels.json").read_bytes()
    labels = json.loads(label_bytes)
    context_bytes = (corpus / "diagnostic_expectations.v1.json").read_bytes()
    context = json.loads(context_bytes)
    if (
        inputs["version"] != labels["version"]
        or len({row["id"] for row in rows}) != len(rows)
        or set(labels["cases"]) != {row["id"] for row in rows}
    ):
        raise ValueError(
            "benchmark inputs and labels must have one matching ID per case"
        )
    if (
        context["version"] != 1
        or context["corpus_version"] != labels["version"]
        or set(context["cases"])
        != {
            identity
            for identity, label in labels["cases"].items()
            if "changes" in label
        }
    ):
        raise ValueError(
            "supplementary expectations must cover all labeled diagnostics"
        )
    for row in rows:
        identity = row["id"]
        row["expected"] = labels["cases"][identity]
        case = context["cases"].get(identity)
        expected_context = (
            {
                "changes": context["profiles"][case["profile"]],
                "observed_change_kind": case["observed_change_kind"],
            }
            if case
            else None
        )
        row["diagnostic_expectation"] = expected_context
        row["score"] = score(
            row["deterministic"],
            row["expected"],
            expected_context,
            diagnostics_only=diagnostics_only,
        )
        row["deterministic_evaluation"] = _deterministic_status(
            row, diagnostics_only=diagnostics_only
        )
        row["model_evaluation"] = asdict(_model_case(row, requested=local_model))
    deterministic_status = _verdict([row["deterministic_evaluation"] for row in rows])
    model_evaluation = _model_summary(rows, requested=local_model)
    baseline_case_statuses = [
        row["no_repair"]["status"]
        if row["no_repair"]["status"] != "not_eligible"
        else "incomplete"
        for row in rows
        if row["expected"]["group"] == "supported"
    ]
    baseline_status = (
        "not_requested"
        if diagnostics_only
        else _verdict(baseline_case_statuses or ["incomplete"])
    )
    snapshots = (
        "failed" if any(row["fixture_snapshot_changed"] for row in rows) else "passed"
    )
    status = _verdict(
        [deterministic_status, model_evaluation["status"], baseline_status, snapshots]
    )
    return {
        "version": inputs["version"],
        "report_schema_version": 3,
        "inputs_sha256": sha256(fixture_bytes).hexdigest(),
        "labels_sha256": sha256(label_bytes).hexdigest(),
        "diagnostic_expectations": {
            "version": context["version"],
            "sha256": sha256(context_bytes).hexdigest(),
        },
        "repair_mechanism": (
            "Both eligible fixtures use a trusted response literal-key migration."
        ),
        "environment": {
            "system": platform.system(),
            "release": platform.release(),
            "architecture": platform.machine(),
            "python": platform.python_version(),
            "validation": "diagnostics_only" if diagnostics_only else "real_docker",
            "model": {
                "model": MODEL,
                "expected_manifest_sha256": MODEL_DIGEST,
                "options": OPTIONS,
                "timeout_seconds": TIMEOUT_SECONDS,
            }
            if local_model
            else None,
        },
        "status": status,
        "passed": status == "passed",
        "exit_code": _EXIT_CODES[status],
        "evaluation": {
            "deterministic": {
                "mode": "diagnostics_only" if diagnostics_only else "docker",
                "status": deterministic_status,
            },
            "no_repair": {
                "status": baseline_status,
                "eligible_cases": len(baseline_case_statuses),
                "measured_cases": baseline_case_statuses.count("passed"),
                "failed_cases": baseline_case_statuses.count("failed"),
                "incomplete_cases": baseline_case_statuses.count("incomplete"),
            },
            "ollama": model_evaluation,
            "fixture_snapshots": {"status": snapshots},
        },
        "metrics": _metrics(
            rows, diagnostics_only=diagnostics_only, local_model=local_model
        ),
        "cases": rows,
    }
