"""Bounded, read-only repair orchestration."""

from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from typing import Protocol

from schemashield._local_files import InputFileError
from schemashield._validation_bundle import bundle_sha256
from schemashield.diagnostics import Diagnostic, diagnose
from schemashield.policy import PolicyRejected, VerifiedCandidate, verify_candidate
from schemashield.repair import (
    DeterministicRepairProvider,
    RepairProvider,
    RepairRejected,
    prepare_repair,
    read_adapter,
)
from schemashield.scenarios import Scenario
from schemashield.validation import (
    DockerRunner,
    ValidationResult,
    candidate_test_failed,
    passing_evidence,
)

MAX_ATTEMPTS = 2


class ValidationRunner(Protocol):
    def validate(
        self, workspace: Path, candidate: VerifiedCandidate
    ) -> ValidationResult: ...


def _candidate_metadata(candidate: VerifiedCandidate) -> dict[str, object]:
    proposal = candidate.proposal
    return {
        "relative_path": proposal.relative_path,
        "source_sha256": proposal.source_sha256,
        "old_contract_sha256": proposal.old_contract_sha256,
        "target_contract_sha256": proposal.target_contract_sha256,
        "candidate_sha256": proposal.candidate_sha256,
        "edit": asdict(proposal.edit),
        "unified_diff": candidate.diff,
    }


def _attempt_repairs(
    workspace: Path,
    scenario: Scenario,
    diagnostic: Diagnostic,
    provider: RepairProvider,
    runner: ValidationRunner,
    attempts: list[dict[str, object]],
    report: dict[str, object],
) -> tuple[str, str]:
    if all(change.classification == "compatible" for change in diagnostic.changes):
        return "no_action", "no change requires repair"
    try:
        context = prepare_repair(workspace, scenario, diagnostic)
    except RepairRejected as exc:
        return "needs_review", str(exc)
    report["migration_evidence"] = {
        "hint": asdict(context.hint),
        "hint_sha256": context.hint_sha256,
        "removed_change_id": context.removed_change_id,
        "added_change_id": context.added_change_id,
        "impact": asdict(context.impact),
    }
    for number in range(1, MAX_ATTEMPTS + 1):
        try:
            report["provider_invocations"] = number
            proposal = provider.propose(context, number)
            if proposal is None:
                return (
                    "no_alternative",
                    "provider has no further candidate",
                )
            candidate = verify_candidate(workspace, context, proposal)
        except RepairRejected as exc:
            return "needs_review", str(exc)
        except PolicyRejected as exc:
            attempts.append(
                {
                    "attempt": number,
                    "policy": {"decision": "rejected", "detail": str(exc)},
                }
            )
            return "policy_rejected", str(exc)
        identity = candidate.proposal.candidate_sha256
        try:
            bundle = bundle_sha256(workspace)
        except (OSError, InputFileError):
            return "integrity_error", "could not identify the trusted validation bundle"
        result = runner.validate(workspace, candidate)
        attempts.append(
            {
                "attempt": number,
                "candidate": _candidate_metadata(candidate),
                "policy": {
                    "decision": "allowed",
                    "changed_lines": candidate.changed_lines,
                },
                "validation": asdict(result),
            }
        )
        if result.candidate_sha256 != identity:
            return (
                "integrity_error",
                "validation evidence identifies a different candidate",
            )
        if passing_evidence(result, identity, bundle):
            return "ready_for_human_review", ""
        if result.status in {"passed", "tests_failed"} and not candidate_test_failed(
            result, identity, bundle
        ):
            return "integrity_error", "validation evidence did not verify"
        if result.status != "tests_failed":
            return result.status, result.detail
    return "attempts_exhausted", "candidate tests failed on both allowed attempts"


def run_repair(
    workspace: Path,
    scenario: Scenario,
    *,
    provider: RepairProvider | None = None,
    runner: ValidationRunner | None = None,
) -> dict[str, object]:
    diagnostic = diagnose(workspace, scenario)
    attempts: list[dict[str, object]] = []
    report: dict[str, object] = {
        "diagnostic": diagnostic.report(scenario.id),
        "attempts": attempts,
        "provider_invocations": 0,
    }
    initial_hash: str | None = None
    final_hash: str | None = None
    try:
        initial_hash = sha256(read_adapter(workspace)).hexdigest()
        status, detail = _attempt_repairs(
            workspace,
            scenario,
            diagnostic,
            provider or DeterministicRepairProvider(),
            runner or DockerRunner(),
            attempts,
            report,
        )
    except (OSError, InputFileError):
        status, detail = "needs_review", "live adapter cannot be read safely"
    try:
        final_hash = sha256(read_adapter(workspace)).hexdigest()
    except (OSError, InputFileError):
        pass
    unchanged = initial_hash is not None and initial_hash == final_hash
    if initial_hash is not None and not unchanged:
        status, detail = (
            "source_changed",
            "live adapter changed during the demonstration",
        )
    report.update(
        status=status,
        detail=detail,
        original_live_adapter_sha256=initial_hash,
        final_live_adapter_sha256=final_hash,
        live_adapter_unchanged=unchanged,
    )
    return report
