import json
import os
import shutil
import sys
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from unittest.mock import Mock

import pytest

from schemashield import cli
from schemashield._validation_bundle import (
    ADAPTER_PATH,
    BUNDLE_FILES,
    CONTRACT_V2,
)
from schemashield.diagnostics import diagnose
from schemashield.incidents import Incidents
from schemashield.policy import PolicyRejected, VerifiedCandidate, verify_candidate
from schemashield.repair import (
    HINT_PATH,
    DeterministicRepairProvider,
    Proposal,
    RepairContext,
    RepairRejected,
    prepare_repair,
)
from schemashield.scenarios import PAYMENT_ID_RENAME
from schemashield.validation import ValidationResult, ValidationStatus
from schemashield.workflow import run_repair

ROOT = Path(__file__).resolve().parents[2]
PROVIDER = DeterministicRepairProvider()


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    for relative in (*BUNDLE_FILES, HINT_PATH):
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / relative, target)
    return tmp_path


def _context(workspace: Path) -> RepairContext:
    return prepare_repair(
        workspace, PAYMENT_ID_RENAME, diagnose(workspace, PAYMENT_ID_RENAME)
    )


def _proposal(context: RepairContext) -> Proposal:
    proposal = PROVIDER.propose(context, 1)
    assert proposal is not None
    return proposal


def test_verified_proposal_changes_only_the_response_key(workspace: Path) -> None:
    context = _context(workspace)
    proposal = _proposal(context)
    result = verify_candidate(workspace, context, proposal)
    original = (workspace / ADAPTER_PATH).read_bytes()
    expected = original.replace(
        b'payload["transaction_id"]', b'payload["payment_id"]', 1
    )
    assert proposal.content == expected
    assert proposal.source_sha256 == sha256(original).hexdigest()
    assert proposal.candidate_sha256 == sha256(expected).hexdigest()
    assert context.impact.line == 18
    assert proposal.edit.expected_original_expression == 'payload["transaction_id"]'
    assert proposal.edit.replacement_expression == 'payload["payment_id"]'
    assert '+"transaction_id"' not in result.diff
    assert '+    return {"transaction_id": payload["payment_id"]' in result.diff
    assert result.changed_lines == 2
    assert (workspace / ADAPTER_PATH).read_bytes() == original


@pytest.mark.parametrize(
    "path",
    [
        "../adapter.py",
        "/tmp/adapter.py",
        "demo/consumer/../providers/v2.py",
        "tests/unit/test_contracts.py",
        CONTRACT_V2,
        HINT_PATH,
        "Dockerfile.validation",
        "other/adapter.py",
    ],
)
def test_policy_rejects_every_other_path(workspace: Path, path: str) -> None:
    context = _context(workspace)
    with pytest.raises(PolicyRejected, match="single authorized adapter"):
        verify_candidate(
            workspace, context, replace(_proposal(context), relative_path=path)
        )


@pytest.mark.parametrize(
    "addition",
    [
        b"\nimport subprocess\n",
        b"\nprint('unrelated statement')\n",
        b"\n# comment\n",
        b"\n" * 51,
        b"\ninvalid syntax ???\n",
    ],
)
def test_policy_rejects_unrelated_bytes_even_with_correct_hash(
    workspace: Path, addition: bytes
) -> None:
    context = _context(workspace)
    proposal = _proposal(context)
    content = proposal.content + addition
    with pytest.raises(PolicyRejected, match="outside the authorized literal key"):
        verify_candidate(
            workspace,
            context,
            replace(
                proposal, content=content, candidate_sha256=sha256(content).hexdigest()
            ),
        )


def test_policy_rejects_changed_canonical_output_key(workspace: Path) -> None:
    context = _context(workspace)
    proposal = _proposal(context)
    content = proposal.content.replace(
        b'return {"transaction_id":', b'return {"payment_id":'
    )
    with pytest.raises(PolicyRejected, match="outside the authorized literal key"):
        verify_candidate(
            workspace,
            context,
            replace(
                proposal, content=content, candidate_sha256=sha256(content).hexdigest()
            ),
        )


def test_candidate_bytes_must_match_recorded_hash(workspace: Path) -> None:
    context = _context(workspace)
    proposal = _proposal(context)
    with pytest.raises(PolicyRejected, match="candidate hash"):
        verify_candidate(
            workspace, context, replace(proposal, content=proposal.content + b" ")
        )


def test_candidate_expected_expression_must_match(workspace: Path) -> None:
    context = _context(workspace)
    proposal = _proposal(context)
    edit = replace(proposal.edit, expected_original_expression='payload["amount"]')
    with pytest.raises(PolicyRejected, match="original expression"):
        verify_candidate(workspace, context, replace(proposal, edit=edit))


@pytest.mark.parametrize(
    ("relative", "error"),
    [
        (ADAPTER_PATH, "source hash"),
        (CONTRACT_V2, "contract hashes"),
        (HINT_PATH, "hint changed"),
    ],
)
def test_policy_checks_stale_live_inputs(
    workspace: Path, relative: str, error: str
) -> None:
    context = _context(workspace)
    path = workspace / relative
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(PolicyRejected, match=error):
        verify_candidate(workspace, context, _proposal(context))


@pytest.mark.parametrize("link", ["symlink", "hardlink"])
def test_policy_does_not_accept_linked_adapter(workspace: Path, link: str) -> None:
    context = _context(workspace)
    original = workspace / ADAPTER_PATH
    relocated = original.rename(workspace / "outside.py")
    if link == "symlink":
        original.symlink_to(relocated)
    else:
        os.link(relocated, original)
    with pytest.raises(PolicyRejected, match="trusted inputs cannot be read safely"):
        verify_candidate(workspace, context, _proposal(context))


def test_rename_requires_trusted_evidence(workspace: Path) -> None:
    (workspace / HINT_PATH).unlink()
    with pytest.raises(RepairRejected, match="trusted migration hint is missing"):
        _context(workspace)


def test_hint_duplicate_keys_are_rejected(workspace: Path) -> None:
    path = workspace / HINT_PATH
    path.write_text(path.read_text().replace("{", '{"method":"GET",', 1))
    with pytest.raises(RepairRejected, match="hint is missing or invalid"):
        _context(workspace)


def test_dynamic_or_duplicate_access_stops_planning(workspace: Path) -> None:
    path = workspace / ADAPTER_PATH
    source = path.read_text().replace(
        "    return {",
        '    computed = "transaction_id"\n    payload[computed]\n    return {',
    )
    path.write_text(source)
    with pytest.raises(RepairRejected, match="impact is ambiguous"):
        _context(workspace)


def test_unsupported_composition_stops_planning(workspace: Path) -> None:
    path = workspace / CONTRACT_V2
    data = json.loads(path.read_bytes())
    data["components"]["schemas"]["PaymentV2"]["oneOf"] = [{"type": "object"}]
    path.write_text(json.dumps(data))
    with pytest.raises(RepairRejected, match="unsupported changes"):
        _context(workspace)


def test_trusted_hint_still_requires_compatible_field_types(workspace: Path) -> None:
    path = workspace / CONTRACT_V2
    contract = json.loads(path.read_bytes())
    contract["components"]["schemas"]["PaymentV2"]["properties"]["payment_id"][
        "type"
    ] = "integer"
    path.write_text(json.dumps(contract))
    fixture = workspace / HINT_PATH
    hint = json.loads(fixture.read_bytes())
    hint["target_contract_sha256"] = sha256(path.read_bytes()).hexdigest()
    fixture.write_text(json.dumps(hint))
    with pytest.raises(RepairRejected, match="equivalent required primitive"):
        _context(workspace)


class MockRunner:
    def __init__(self, *statuses: ValidationStatus) -> None:
        self.statuses = iter(statuses)
        self.calls = 0

    def validate(
        self, workspace: Path, candidate: VerifiedCandidate
    ) -> ValidationResult:
        self.calls += 1
        status = next(self.statuses)
        identity = candidate.proposal.candidate_sha256
        return ValidationResult(status, identity)


class RepeatProvider:
    def propose(self, context: RepairContext, attempt: int) -> Proposal:
        return _proposal(context)


class BadProvider:
    def propose(self, context: RepairContext, attempt: int) -> Proposal:
        return replace(_proposal(context), relative_path="tests/validation.py")


def test_workflow_never_sends_rejected_proposal_to_runner(workspace: Path) -> None:
    runner = MockRunner()
    report = run_repair(
        workspace, PAYMENT_ID_RENAME, provider=BadProvider(), runner=runner
    )
    assert report["status"] == "policy_rejected"
    assert runner.calls == 0
    assert report["live_adapter_unchanged"] is True


@pytest.mark.parametrize(
    "status", ["timeout", "unavailable", "integrity_error", "cleanup_failed"]
)
def test_infrastructure_failure_is_never_retried(
    workspace: Path, status: ValidationStatus
) -> None:
    runner = MockRunner(status)
    report = run_repair(
        workspace, PAYMENT_ID_RENAME, provider=RepeatProvider(), runner=runner
    )
    assert report["status"] == status
    assert runner.calls == 1


def test_deterministic_provider_has_no_alternative_after_failed_tests(
    workspace: Path,
    mock_m4_test_failure,
) -> None:
    runner = mock_m4_test_failure
    report = run_repair(workspace, PAYMENT_ID_RENAME, runner=runner)
    assert report["status"] == "no_alternative"
    assert runner.calls == 1


def test_only_test_failures_can_reach_and_exhaust_the_attempt_budget(
    workspace: Path,
    mock_m4_test_failure,
) -> None:
    runner = mock_m4_test_failure
    report = run_repair(
        workspace, PAYMENT_ID_RENAME, provider=RepeatProvider(), runner=runner
    )
    assert report["status"] == "attempts_exhausted"
    assert runner.calls == 2
    assert report["live_adapter_unchanged"] is True


@pytest.mark.parametrize("status", ["passed", "tests_failed"])
def test_unverified_evidence_cannot_pass_or_trigger_retry(
    workspace: Path, status: ValidationStatus
) -> None:
    class UnverifiedRunner(MockRunner):
        def validate(
            self, workspace: Path, candidate: VerifiedCandidate
        ) -> ValidationResult:
            self.calls += 1
            return ValidationResult(status, candidate.proposal.candidate_sha256)

    runner = UnverifiedRunner()
    report = run_repair(
        workspace, PAYMENT_ID_RENAME, provider=RepeatProvider(), runner=runner
    )
    assert report["status"] == "integrity_error"
    assert runner.calls == 1


def test_overwritten_response_field_cannot_be_repaired(workspace: Path) -> None:
    path = workspace / ADAPTER_PATH
    path.write_text(
        path.read_text().replace(
            "    return {",
            '    payload["transaction_id"] = "local"\n    return {',
        )
    )
    with pytest.raises(RepairRejected, match="impact is ambiguous"):
        _context(workspace)


@pytest.mark.parametrize("alternative", ["status", "media"])
def test_ambiguous_representation_cannot_be_repaired(
    workspace: Path, alternative: str
) -> None:
    from schemashield._validation_bundle import CONTRACT_V1

    hint_path = workspace / HINT_PATH
    hint = json.loads(hint_path.read_bytes())
    for relative, key in (
        (CONTRACT_V1, "old_contract_sha256"),
        (CONTRACT_V2, "target_contract_sha256"),
    ):
        path = workspace / relative
        data = json.loads(path.read_bytes())
        responses = data["paths"]["/payments/demo-001"]["get"]["responses"]
        if alternative == "status":
            responses["201"] = {"description": "Other successful response"}
        else:
            responses["200"]["content"]["application/problem+json"] = {}
        path.write_text(json.dumps(data))
        hint[key] = sha256(path.read_bytes()).hexdigest()
    hint_path.write_text(json.dumps(hint))
    diagnostic = diagnose(workspace, PAYMENT_ID_RENAME)
    removed = next(c for c in diagnostic.changes if c.kind == "response_field_removed")
    (impact,) = [i for i in diagnostic.impacts if i.change_id == removed.id]
    assert (impact.status, impact.reason) == (
        "unknown",
        "ambiguous_response_representation",
    )
    with pytest.raises(RepairRejected, match="impact is ambiguous"):
        _context(workspace)


@pytest.mark.parametrize(
    "prefix",
    [
        pytest.param("    return None\n", id="return"),
        pytest.param('    raise ValueError("early exit")\n', id="raise"),
        pytest.param(
            "    try:\n        return None\n    finally:\n        pass\n",
            id="try-return-finally-pass",
        ),
        pytest.param("    while True:\n        continue\n", id="infinite-loop"),
        pytest.param(
            "    try:\n        raise ValueError\n"
            "    except ValueError:\n        pass\n",
            id="unsupported-reachable-handler",
        ),
    ],
)
def test_nonexecuting_or_unresolved_subscripts_cannot_be_repaired(
    workspace: Path, prefix: str
) -> None:
    path = workspace / ADAPTER_PATH
    source = path.read_text().replace(
        "    response = await", prefix + "    response = await", 1
    )
    compile(source, str(path), "exec")
    path.write_text(source)
    diagnostic = diagnose(workspace, PAYMENT_ID_RENAME)
    assert all(impact.status == "unknown" for impact in diagnostic.impacts)
    with pytest.raises(RepairRejected, match="impact is ambiguous"):
        prepare_repair(workspace, PAYMENT_ID_RENAME, diagnostic)


def test_annotation_only_subscript_cannot_be_repaired(workspace: Path) -> None:
    path = workspace / ADAPTER_PATH
    source = path.read_text().replace(
        '    return {"transaction_id": payload["transaction_id"],',
        '    note: payload["transaction_id"] = None\n'
        '    return {"transaction_id": "local",',
    )
    compile(source, str(path), "exec")
    path.write_text(source)
    diagnostic = diagnose(workspace, PAYMENT_ID_RENAME)
    assert all(impact.status == "unknown" for impact in diagnostic.impacts)
    with pytest.raises(RepairRejected, match="impact is ambiguous"):
        prepare_repair(workspace, PAYMENT_ID_RENAME, diagnostic)


def test_annotated_assignment_rhs_is_repair_eligible(workspace: Path) -> None:
    path = workspace / ADAPTER_PATH
    source = path.read_text().replace(
        '    return {"transaction_id": payload["transaction_id"],',
        '    key: str = payload["transaction_id"]\n    return {"transaction_id": key,',
    )
    path.write_text(source)
    context = _context(workspace)
    candidate = _proposal(context)
    assert context.impact.line == 18
    assert b'key: str = payload["payment_id"]' in candidate.content
    assert verify_candidate(workspace, context, candidate).changed_lines == 2


@pytest.mark.parametrize(
    ("original", "replacement", "line", "reason"),
    [
        pytest.param(
            "    response = await",
            "    1 / 0\n    response = await",
            19,
            "unresolved_reachability",
            id="division-expression",
        ),
        pytest.param(
            "    response = await",
            "    unused = 1 / 0\n    response = await",
            19,
            "unresolved_reachability",
            id="division-rhs",
        ),
        pytest.param(
            "    payload = response.json()\n",
            "    payload = response.json()\n    alias = False or payload\n",
            19,
            "unresolved_reachability",
            id="false-or-payload-alias",
        ),
        pytest.param(
            '    return {"transaction_id": payload["transaction_id"], '
            '"amount": payload["amount"]}',
            "    alias = True and payload\n"
            "    fresh = await client.get(PAYMENT_PATH)\n"
            "    body = fresh.json()\n"
            '    return {"transaction_id": body["transaction_id"], '
            '"amount": body["amount"]}',
            21,
            "unresolved_reachability",
            id="true-and-payload-alias-with-fresh-bindings",
        ),
        pytest.param(
            'payload["transaction_id"]',
            'payload or payload["transaction_id"]',
            18,
            "unverified_response_origin",
            id="payload-or-literal-subscript-fallback",
        ),
    ],
)
def test_unsupported_expression_stops_planner_cli_and_incidents(
    workspace: Path,
    original: str,
    replacement: str,
    line: int,
    reason: str,
    monkeypatch,
    capsys,
) -> None:
    path = workspace / ADAPTER_PATH
    observed = _context(workspace).impact
    live = path.read_bytes()
    assert live.count(original.encode()) == 1
    source = live.replace(original.encode(), replacement.encode(), 1)
    compile(source, str(path), "exec")
    path.write_bytes(source)
    diagnostic = diagnose(workspace, PAYMENT_ID_RENAME)
    removed = next(c for c in diagnostic.changes if c.kind == "response_field_removed")
    (impact,) = [item for item in diagnostic.impacts if item.change_id == removed.id]
    assert (impact.status, impact.reason, impact.line) == (
        "unknown",
        reason,
        line,
    )
    with pytest.raises(RepairRejected, match="impact is ambiguous"):
        prepare_repair(workspace, PAYMENT_ID_RENAME, diagnostic)
    forged = replace(
        diagnostic,
        impacts=tuple(
            replace(
                item,
                status=observed.status,
                reason=observed.reason,
                evidence=observed.evidence,
            )
            if item == impact
            else item
            for item in diagnostic.impacts
        ),
    )
    with pytest.raises(
        RepairRejected, match="source no longer matches the diagnosed impact"
    ):
        prepare_repair(workspace, PAYMENT_ID_RENAME, forged)

    # Run the CLI entry point with tripwires at the provider and validation boundaries.
    provider, runner = Mock(runs=[]), Mock()
    monkeypatch.setattr(cli, "OllamaRepairProvider", lambda: provider)
    monkeypatch.setattr("schemashield.workflow.DockerRunner", lambda: runner)
    monkeypatch.chdir(workspace)
    monkeypatch.setattr(
        sys,
        "argv",
        ["schemashield", "repair", PAYMENT_ID_RENAME.id, "--provider", "ollama"],
    )
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 1
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "needs_review"
    assert report["attempts"] == report["model"]["inference"] == []
    assert "migration_evidence" not in report
    assert report["live_adapter_unchanged"] is True
    provider.propose.assert_not_called()
    runner.validate.assert_not_called()
    assert path.read_bytes() == source

    service = Incidents(workspace, provider=provider, runner=runner)
    created = service.create(PAYMENT_ID_RENAME.id)
    analyzed = service.analyze(created["id"], created["version"])
    result = service.propose(analyzed["id"], analyzed["version"])
    assert result["state"] == "NEEDS_REVIEW"
    assert result["candidates"] == result["mutations"] == []
    assert result["attempts"] == 0
    provider.propose.assert_not_called()
    runner.validate.assert_not_called()
    assert path.read_bytes() == source
