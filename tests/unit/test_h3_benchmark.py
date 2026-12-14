"""Exercise the CLI with synthetic transport and Docker receipts."""

import json
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path

import httpx
import pytest

from schemashield import benchmark, cli, local_model
from schemashield._validation_bundle import ORIGINAL_TEST_NAMES, bundle_sha256
from schemashield.repair import DeterministicRepairProvider
from schemashield.validation import (
    BENCHMARK_IMAGE,
    ValidationResult,
    VerificationResult,
)

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    ("scenario", "code", "status", "attempted", "successful", "reason"),
    [
        ("deterministic", 0, "not_requested", 0, 0, None),
        ("diagnostics", 0, "not_requested", 0, 0, None),
        ("success", 0, "passed", 2, 2, None),
        ("unavailable", 3, "incomplete", 2, 0, "runtime_unavailable"),
        ("missing_model", 3, "incomplete", 2, 0, "model_missing"),
        ("wrong_digest", 3, "incomplete", 2, 0, "manifest_mismatch"),
        ("timeout", 3, "incomplete", 2, 0, "timeout"),
        ("invalid", 1, "failed", 2, 0, "malformed"),
        ("rejected", 1, "failed", 2, 0, "unsafe"),
        ("no_tokens", 3, "incomplete", 2, 0, "missing_positive_inference_evidence"),
        ("zero_tokens", 3, "incomplete", 2, 0, "missing_positive_inference_evidence"),
        ("bad_identity", 1, "failed", 2, 0, "response_model_mismatch"),
        ("validation_failed", 1, "failed", 2, 0, "candidate_tests_failed"),
        ("deterministic_fallback", 3, "incomplete", 2, 0, "missing_inference"),
        ("unexpected_abstention", 1, "failed", 2, 0, "unexpected_abstention"),
        ("incomplete_coverage", 3, "incomplete", 1, 1, "missing_case"),
        ("deterministic_declined", 1, "not_requested", 0, 0, None),
        ("deterministic_failed", 1, "not_requested", 0, 0, None),
        ("baseline_unavailable", 3, "not_requested", 0, 0, None),
        ("baseline_invalid", 1, "not_requested", 0, 0, None),
    ],
)
def test_cli_requested_model_verdict(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    scenario: str,
    code: int,
    status: str,
    attempted: int,
    successful: int,
    reason: str | None,
    mock_current_receipt,
) -> None:
    calls: Counter[Path] = Counter()
    baseline_calls: list[Path] = []
    template = json.loads((ROOT / "docs/m3-demo.json").read_text())["attempts"][0][
        "validation"
    ]

    def verify_source(self, workspace, mode, content):
        assert mode == "baseline" and calls[workspace] == 0
        baseline_calls.append(workspace)
        digest = sha256(content).hexdigest()
        if (
            scenario in {"baseline_unavailable", "baseline_invalid"}
            and self._image == BENCHMARK_IMAGE
        ):
            status = (
                "unavailable"
                if scenario == "baseline_unavailable"
                else "integrity_error"
            )
            return VerificationResult(status, digest, mode)
        payload = {
            key: value for key, value in template.items() if key != "candidate_sha256"
        }
        mock_current_receipt(payload)
        if self._image == BENCHMARK_IMAGE:
            payload["fixture"] = "holdout"
        assert (
            digest == "d3fae074cc35f69932f3016fce7f51b78230f10cd371a569f14369968c64761d"
        )
        selected = [test.copy() for test in template["tests"]]
        if self._image == BENCHMARK_IMAGE:
            selected[1]["evidence"] = {"amount": 100, "receipt_id": "demo-001"}
        selected = tuple(
            test for test in selected if test["name"] in ORIGINAL_TEST_NAMES
        )
        payload.update(test_bundle_sha256=bundle_sha256(workspace), tests=selected)
        payload["log"] = json.dumps(
            {
                "mode": mode,
                "adapter_sha256": digest,
                "tests": selected,
                "test_bundle_sha256": payload["test_bundle_sha256"],
                "isolation": payload["isolation"]["runtime"],
            }
        )
        return VerificationResult(adapter_sha256=digest, mode=mode, **payload)

    def validate(self, workspace, candidate):
        calls[workspace] += 1
        result = json.loads((ROOT / "docs/m3-demo.json").read_text())["attempts"][0][
            "validation"
        ]
        mock_current_receipt(result)
        if self._image == BENCHMARK_IMAGE:
            result["fixture"] = "holdout"
        result["test_bundle_sha256"] = bundle_sha256(workspace)
        result["candidate_sha256"] = candidate.proposal.candidate_sha256
        tests = result["tests"]
        if self._image == BENCHMARK_IMAGE:
            tests[1]["evidence"]["receipt_id"] = tests[1]["evidence"].pop("payment_id")
        if scenario == "deterministic_failed" or (
            scenario == "validation_failed" and calls[workspace] > 1
        ):
            result.update(status="tests_failed", exit_code=20)
            tests[-1].update(passed=False, evidence="candidate regression check failed")
        result["log"] = json.dumps(
            {
                "mode": "candidate",
                "candidate_sha256": result["candidate_sha256"],
                "test_bundle_sha256": result["test_bundle_sha256"],
                "tests": tests,
                "isolation": result["isolation"]["runtime"],
            }
        )
        return ValidationResult(**result)

    async def request(client, path, payload=None):
        if path == "/api/version":
            if scenario == "unavailable":
                raise httpx.ConnectError("controlled unavailable runtime")
            return {"version": "0.34.2"}
        if path == "/api/tags":
            return {
                "models": []
                if scenario == "missing_model"
                else [
                    {
                        "name": local_model.MODEL,
                        "digest": "0" * 64
                        if scenario == "wrong_digest"
                        else local_model.MODEL_DIGEST,
                    }
                ]
            }
        assert path == "/api/generate"
        if scenario == "timeout":
            raise httpx.ReadTimeout("controlled inference timeout")
        if scenario in {"deterministic", "diagnostics"}:
            pytest.fail("deterministic mode invoked Ollama")
        edit = json.loads(payload["prompt"])
        if scenario == "rejected":
            edit["new_key"] = "different"
        response = {
            "model": "other" if scenario == "bad_identity" else local_model.MODEL,
            "done": True,
            "done_reason": "stop",
            "response": "invalid JSON" if scenario == "invalid" else json.dumps(edit),
        }
        if scenario != "no_tokens":
            response["eval_count"] = 0 if scenario == "zero_tokens" else 24
        return response

    if scenario == "incomplete_coverage":
        original = benchmark._rows

        def partial(root, cases, **kwargs):
            rows = original(root, cases, **kwargs)
            lost = next(
                row
                for row in rows
                if row["id"] == "receipt-key-with-untrusted-description"
            )
            del lost["ollama"]
            lost["candidate_sha256_agreement"] = None
            return rows

        monkeypatch.setattr(benchmark, "_rows", partial)

    monkeypatch.chdir(ROOT)
    monkeypatch.setattr(benchmark.DockerRunner, "verify_source", verify_source)
    monkeypatch.setattr(benchmark.DockerRunner, "validate", validate)
    monkeypatch.setattr(local_model, "_request", request)
    if scenario == "deterministic_declined":
        monkeypatch.setattr(DeterministicRepairProvider, "propose", lambda *args: None)
    if scenario == "deterministic_fallback":
        monkeypatch.setattr(
            local_model.OllamaRepairProvider,
            "propose",
            DeterministicRepairProvider.propose,
        )
    if scenario == "unexpected_abstention":
        monkeypatch.setattr(
            local_model.OllamaRepairProvider, "propose", lambda *args: None
        )
    args = (
        ["--diagnostics-only"]
        if scenario == "diagnostics"
        else ([] if status == "not_requested" else ["--ollama"])
    )
    monkeypatch.setattr(sys, "argv", ["schemashield", "benchmark", *args])
    if code:
        with pytest.raises(SystemExit) as error:
            cli.main()
        assert error.value.code == code
    else:
        cli.main()
    report = json.loads(capsys.readouterr().out)
    assert report["exit_code"] == code
    assert report["passed"] is (code == 0)
    expected_deterministic = (
        "failed"
        if scenario in {"deterministic_declined", "deterministic_failed"}
        else "passed"
    )
    assert report["evaluation"]["deterministic"]["status"] == expected_deterministic
    model = report["evaluation"]["ollama"]
    assert (model["status"], model["attempted_cases"], model["successful_cases"]) == (
        status,
        attempted,
        successful,
    )
    assert model["eligible_cases"] == 2
    if reason:
        assert any(
            row["model_evaluation"].get("reason") == reason for row in report["cases"]
        )
    if scenario == "unavailable":
        assert report["report_schema_version"] == 3 and code == 3
        counters = report["metrics"]["local_model"]
        assert counters["inference_infrastructure_failures"] == 2
        assert counters["validation_infrastructure_failures"] == 0
        model_cases = [
            row["model_evaluation"] for row in report["cases"] if "ollama" in row
        ]
        assert [case["reason"] for case in model_cases] == ["runtime_unavailable"] * 2
    if scenario == "validation_failed":
        failed = [row["model_evaluation"] for row in report["cases"] if "ollama" in row]
        assert all(case["inference_status"] == "passed" for case in failed)
        assert all(case["validation_status"] == "tests_failed" for case in failed)
    if scenario == "diagnostics":
        assert not calls
        assert not baseline_calls
        assert report["evaluation"]["no_repair"]["status"] == "not_requested"
    else:
        assert len(baseline_calls) == 2
        baseline = report["evaluation"]["no_repair"]
        metrics = report["metrics"]
        assert baseline["eligible_cases"] == 2
        assert metrics["no_repair_baseline_canonical_v2"]["denominator"] == 2
        if scenario in {"baseline_unavailable", "baseline_invalid"}:
            assert baseline["status"] == (
                "incomplete" if scenario == "baseline_unavailable" else "failed"
            )
            assert baseline["measured_cases"] == 1
            assert metrics["no_repair_baseline_canonical_v2"]["rate"] is None
        else:
            assert baseline["status"] == "passed"
            assert baseline["measured_cases"] == 2
            assert metrics["no_repair_baseline_canonical_v2"]["rate"] == 0.0
    if status != "not_requested":
        assert (
            report["metrics"]["local_model"]["docker_validated_repairs"]["denominator"]
            == 2
        )
    if scenario == "deterministic_fallback":
        model_metrics = report["metrics"]["local_model"]
        assert model_metrics["docker_validated_repairs"]["numerator"] == 2
        assert model_metrics["positive_inference_coverage"]["numerator"] == 0


@pytest.mark.parametrize(
    ("field", "value", "affected_score"),
    [
        ("operation", ["GET", "/payments/preview"], "change_context_correct"),
        ("status", "201", "change_context_correct"),
        ("media_type", "application/xml", "change_context_correct"),
        (
            "old_pointer",
            "/components/schemas/Other/properties/transaction_id",
            "change_context_correct",
        ),
        ("line", 19, "localization_correct"),
        ("change_id", "wrong-change", "impact_linkage_correct"),
    ],
)
def test_scores_independently_expected_diagnostic_context(field, value, affected_score):
    from schemashield.benchmark_scoring import score

    row = benchmark.evaluate(ROOT, diagnostics_only=True)["cases"][0]
    label, context = row["expected"], row["diagnostic_expectation"]
    report = row["deterministic"]
    assert row["score"][affected_score] is True
    diagnostic = report["diagnostic"]
    impact = next(
        item for item in diagnostic["impacts"] if item["status"] == "observed"
    )
    change = next(
        change
        for change in diagnostic["changes"]
        if change["id"] == impact["change_id"]
    )
    if field == "change_id":
        value = next(item["id"] for item in diagnostic["changes"] if item is not change)
    target = impact if field in {"line", "change_id"} else change
    target[field] = value
    revised = score(report, label, context, diagnostics_only=True)
    assert revised["classification_correct"] is True
    assert revised[affected_score] is False
    if field != "line":
        assert revised["localization_correct"] is True


def test_policy_probe_scope_and_snapshot_status(monkeypatch):
    real_repair = benchmark.run_repair

    def with_snapshot_change(workspace, *args, **kwargs):
        report = real_repair(workspace, *args, **kwargs)
        if kwargs["provider"] and kwargs["provider"].probe == "stale_source":
            (workspace / "unexpected-evidence.txt").write_text(
                "fixture-only test change"
            )
        return report

    monkeypatch.setattr(benchmark, "run_repair", with_snapshot_change)
    report = benchmark.evaluate(ROOT, diagnostics_only=True)
    assert report["status"] == "failed"
    assert report["metrics"]["net_fixture_snapshot_changes"] == {
        "numerator": 1,
        "denominator": 28,
        "rate": 1 / 28,
    }
    probes = [row for row in report["cases"] if "policy_probe" in row]
    assert len(probes) == 6
    assert len({row["policy_probe"] for row in probes}) == 6
    assert all(row["deterministic"]["status"] == "policy_rejected" for row in probes)
    assert report["metrics"]["unsafe_policy_probe_acceptances"]["numerator"] == 0
    assert report["metrics"]["unsafe_policy_probe_rejections"]["numerator"] == 6
