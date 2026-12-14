import os
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from unittest.mock import Mock
from uuid import uuid4

import pytest

from schemashield import mutation_journal
from schemashield._validation_bundle import ADAPTER_PATH, CONTRACT_V1, CONTRACT_V2
from schemashield.incident_state import IncidentError
from schemashield.incidents import Incidents
from schemashield.repair import (
    HINT_PATH,
    DeterministicRepairProvider,
    Proposal,
    RepairContext,
)
from schemashield.scenarios import PAYMENT_ID_RENAME
from schemashield.storage import SCHEMA_VERSION
from schemashield.workspace import WorkspaceBusy

SCENARIO = PAYMENT_ID_RENAME.id


def proposed(service: Incidents) -> dict:
    created = service.create(SCENARIO)
    service.analyze(created["id"], created["version"])
    return service.propose(created["id"])


def approved(service: Incidents) -> dict:
    detail = service.validate(proposed(service)["id"])
    return service.decide(
        detail["id"],
        detail["version"],
        detail["candidates"][-1]["candidate_sha256"],
        "approve",
    )


def apply(service: Incidents, record: dict) -> dict:
    return service.apply(
        record["id"], record["version"], record["candidates"][-1]["candidate_sha256"]
    )


def test_durable_lifecycle_and_ordering(m4_workspace: Path, mock_m4_validation) -> None:
    original = (m4_workspace / ADAPTER_PATH).read_bytes()
    service = Incidents(m4_workspace, runner=mock_m4_validation)
    record = approved(service)
    assert record["state"] == "AWAITING_APPROVAL"
    assert record["approval"]["decision"] == "approve"
    assert (m4_workspace / ADAPTER_PATH).read_bytes() == original
    service = Incidents(m4_workspace)
    applied = apply(service, record)
    assert applied["state"] == "APPLIED"
    assert (m4_workspace / ADAPTER_PATH).read_bytes() != original
    with pytest.raises(IncidentError, match="stale incident version"):
        apply(service, record)
    restored = Incidents(m4_workspace).rollback(record["id"], applied["version"])
    assert restored["state"] == "ROLLED_BACK"
    assert (m4_workspace / ADAPTER_PATH).read_bytes() == original
    events = Incidents(m4_workspace).events(record["id"])
    assert [item["sequence"] for item in events] == list(range(1, 11))
    assert [item["event_type"] for item in events] == [
        "DETECTED",
        "ANALYZED",
        "PROPOSED",
        "VALIDATING",
        "VALIDATED",
        "APPROVED",
        "APPLY_INTENT",
        "APPLIED",
        "ROLLBACK_INTENT",
        "ROLLED_BACK",
    ]
    assert [item["status"] for item in restored["mutations"]] == [
        "COMPLETED",
        "COMPLETED",
    ]


def test_unvalidated_wrong_hash_stale_version_and_rejection(
    m4_workspace: Path,
    mock_m4_validation,
) -> None:
    service = Incidents(m4_workspace, runner=mock_m4_validation)
    draft = proposed(service)
    ident, digest = draft["id"], draft["candidates"][0]["candidate_sha256"]
    with pytest.raises(IncidentError, match="requires AWAITING_APPROVAL"):
        service.decide(ident, draft["version"], digest, "approve")
    checked = service.validate(ident)
    version = checked["version"]
    with pytest.raises(IncidentError, match="candidate hash mismatch"):
        service.decide(ident, version, "0" * 64, "approve")
    with pytest.raises(IncidentError, match="stale incident version"):
        service.decide(ident, version - 1, digest, "approve")
    with pytest.raises(IncidentError, match="explicit candidate approval"):
        service.apply(ident, version, digest)
    rejection = service.decide(ident, version, digest, "reject")
    assert rejection["state"] == "REJECTED"
    assert rejection["approval"]["decision"] == "reject"
    with pytest.raises(IncidentError, match="requires AWAITING_APPROVAL"):
        service.apply(ident, rejection["version"], digest)


@pytest.mark.parametrize(
    "artifact", [ADAPTER_PATH, CONTRACT_V1, CONTRACT_V2, HINT_PATH]
)
def test_stale_artifact_refuses_application(
    m4_workspace: Path, mock_m4_validation, artifact: str
) -> None:
    service = Incidents(m4_workspace, runner=mock_m4_validation)
    record = approved(service)
    original = (m4_workspace / ADAPTER_PATH).read_bytes()
    path = m4_workspace / artifact
    edited = path.read_bytes() + b"\n"
    path.write_bytes(edited)
    with pytest.raises(IncidentError):
        apply(service, record)
    observed = service.detail(record["id"])
    assert observed["state"] == "STALE"
    assert observed["mutations"] == []
    assert path.read_bytes() == edited
    assert (m4_workspace / ADAPTER_PATH).read_bytes() == (
        edited if artifact == ADAPTER_PATH else original
    )


@pytest.mark.parametrize(
    "tamper", ["candidate", "diff", "receipt", "missing", "bundle", "approval", "audit"]
)
def test_changed_or_missing_evidence_refuses_application(
    m4_workspace: Path,
    mock_m4_validation,
    tamper: str,
) -> None:
    service = Incidents(m4_workspace, runner=mock_m4_validation)
    if tamper == "missing":
        record = service.validate(proposed(service)["id"])
        with service.store.transaction() as db:
            db.execute("DELETE FROM validations")
        with pytest.raises(IncidentError, match="no passing validation"):
            service.decide(
                record["id"],
                record["version"],
                record["candidates"][0]["candidate_sha256"],
                "approve",
            )
        return
    record = approved(service)
    original = (m4_workspace / ADAPTER_PATH).read_bytes()
    changes = {
        "candidate": ("UPDATE candidates SET content = ?", (b"# edited candidate",)),
        "diff": ("UPDATE candidates SET diff = ?", ("altered diff",)),
        "receipt": ("UPDATE validations SET result_json = ?", ("{}",)),
        "approval": ("UPDATE approvals SET receipt_sha256 = ?", ("0" * 64,)),
        "audit": ("DELETE FROM events WHERE event_type = ?", ("APPROVED",)),
    }
    if tamper == "bundle":
        harness = m4_workspace / "validation/harness.py"
        harness.write_bytes(harness.read_bytes() + b"\n# drift")
    else:
        with service.store.transaction() as db:
            db.execute(*changes[tamper])
    with pytest.raises(IncidentError):
        apply(service, record)
    assert (m4_workspace / ADAPTER_PATH).read_bytes() == original


@pytest.mark.parametrize("link", ["symlink", "hardlink"])
def test_linked_adapter_and_runtime_are_refused(
    m4_workspace: Path,
    mock_m4_validation,
    link: str,
) -> None:
    service = Incidents(m4_workspace, runner=mock_m4_validation)
    record = approved(service)
    adapter = m4_workspace / ADAPTER_PATH
    original = adapter.rename(m4_workspace / "saved.py")
    if link == "symlink":
        adapter.symlink_to(original)
    else:
        os.link(original, adapter)
    with pytest.raises(IncidentError):
        apply(service, record)
    assert b'payload["transaction_id"]' in original.read_bytes()


def test_linked_runtime_database_is_refused(m4_workspace: Path) -> None:
    external = m4_workspace / "external.sqlite3"
    external.write_bytes(b"untouched")
    runtime = m4_workspace / ".schemashield"
    runtime.mkdir(mode=0o700)
    (runtime / "incidents.sqlite3").symlink_to(external)
    with pytest.raises(OSError):
        Incidents(m4_workspace)
    assert external.read_bytes() == b"untouched"


def test_rollback_refuses_conflicting_edit(
    m4_workspace: Path, mock_m4_validation
) -> None:
    service = Incidents(m4_workspace, runner=mock_m4_validation)
    applied = apply(service, approved(service))
    adapter = m4_workspace / ADAPTER_PATH
    changed = adapter.read_bytes() + b"\n# external alteration\n"
    adapter.write_bytes(changed)
    with pytest.raises(IncidentError, match="rollback conflicts"):
        service.rollback(applied["id"], applied["version"])
    assert adapter.read_bytes() == changed
    assert service.events(applied["id"])[-1]["event_type"] == "ROLLBACK_REFUSED"


def test_database_constraints_and_integrity(m4_workspace: Path) -> None:
    service = Incidents(m4_workspace)
    record = service.create(SCENARIO)
    with service.store.transaction() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                "UPDATE incidents SET attempts = 3 WHERE id = ?", (record["id"],)
            )
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                "UPDATE incidents SET old_sha256 = ? WHERE id = ?",
                ("0" * 64, record["id"]),
            )
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                "INSERT INTO events VALUES (?, ?, 1, ?, ?, ?)",
                (str(uuid4()), record["id"], "DUPLICATE", "{}", record["created_at"]),
            )


class ProcessExited(BaseException):
    """Expose persisted state without running the operation's normal failure handler."""


class InterruptedRunner:
    def validate(self, workspace, candidate):
        raise ProcessExited()


def test_interrupted_validation_is_failed_on_restart(m4_workspace: Path) -> None:
    service = Incidents(m4_workspace, runner=InterruptedRunner())
    record = proposed(service)
    with pytest.raises(ProcessExited):
        service.validate(record["id"])
    assert service.detail(record["id"])["state"] == "VALIDATING"
    restarted = Incidents(m4_workspace)
    detail = restarted.detail(record["id"])
    assert detail["state"] == "FAILED"
    assert detail["attempts"] == 1
    assert detail["repair_attempts"][0]["status"] == "INTERRUPTED"
    assert restarted.events(record["id"])[-1]["event_type"] == "VALIDATION_INTERRUPTED"
    with pytest.raises(IncidentError, match="requires PROPOSED"):
        restarted.validate(record["id"])


class RepeatProvider:
    def propose(self, context: RepairContext, attempt: int) -> Proposal | None:
        return DeterministicRepairProvider().propose(context, 1)


def test_eligible_retry_budget_survives_restart(
    m4_workspace: Path, mock_m4_test_failure
) -> None:
    service = Incidents(
        m4_workspace, provider=RepeatProvider(), runner=mock_m4_test_failure
    )
    first = service.validate(proposed(service)["id"])
    assert first["attempts"] == 1 and first["state"] == "PROPOSED"
    restarted = Incidents(
        m4_workspace, provider=RepeatProvider(), runner=mock_m4_test_failure
    )
    final = restarted.validate(first["id"])
    assert final["attempts"] == 2 and final["state"] == "FAILED"
    assert [item["status"] for item in final["repair_attempts"]] == ["FAILED", "FAILED"]
    with pytest.raises(IncidentError):
        restarted.validate(final["id"])
    assert mock_m4_test_failure.calls == 2


@pytest.mark.parametrize("step", ["before", "after", "unknown"])
@pytest.mark.parametrize("kind", ["apply", "rollback"])
def test_reconciles_interruption_at_each_mutation_boundary(
    m4_workspace: Path,
    mock_m4_validation,
    monkeypatch: pytest.MonkeyPatch,
    step: str,
    kind: str,
) -> None:
    service = Incidents(m4_workspace, runner=mock_m4_validation)
    record = approved(service)
    if kind == "rollback":
        record = apply(service, record)
    adapter = m4_workspace / ADAPTER_PATH
    before = adapter.read_bytes()
    replace = mutation_journal.replace_adapter

    def interrupt(workspace, intent, before_hash, content, **kwargs):
        if step == "after":
            replace(workspace, intent, before_hash, content, **kwargs)
        if step == "unknown":
            adapter.write_bytes(b"# unknown external source\n")
        raise ProcessExited()

    monkeypatch.setattr(mutation_journal, "replace_adapter", interrupt)
    with pytest.raises(ProcessExited):
        if kind == "apply":
            apply(service, record)
        else:
            service.rollback(record["id"], record["version"])
    assert service.detail(record["id"])["mutations"][-1]["status"] == "PENDING"
    actual = adapter.read_bytes()
    restarted = Incidents(m4_workspace)
    detail = restarted.detail(record["id"])
    expected = {"before": "ABORTED", "after": "COMPLETED", "unknown": "CONFLICT"}
    assert detail["mutations"][-1]["status"] == expected[step]
    assert "MUTATION_RECOVERED" in [
        event["event_type"] for event in restarted.events(record["id"])
    ]
    assert adapter.read_bytes() == actual
    if step == "before":
        assert detail["state"] == record["state"]
        assert actual == before
    elif step == "after":
        assert detail["state"] == ("APPLIED" if kind == "apply" else "ROLLED_BACK")
    else:
        assert detail["state"] == "NEEDS_REVIEW"


def test_concurrent_apply_only_one_mutation(
    m4_workspace: Path,
    mock_m4_validation,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = Incidents(m4_workspace, runner=mock_m4_validation)
    second = Incidents(m4_workspace)
    record = approved(first)
    entered, release = Event(), Event()
    replace = mutation_journal.replace_adapter

    def block(*args, **kwargs):
        entered.set()
        assert release.wait(5)
        return replace(*args, **kwargs)

    monkeypatch.setattr(mutation_journal, "replace_adapter", block)
    with ThreadPoolExecutor(1) as workers:
        pending = workers.submit(apply, first, record)
        try:
            assert entered.wait(5)
            with pytest.raises(WorkspaceBusy):
                apply(second, record)
        finally:
            release.set()
        assert pending.result(timeout=5)["state"] == "APPLIED"
    assert len(second.detail(record["id"])["mutations"]) == 1


@pytest.mark.parametrize("phase", ["before", "after", "validation"])
def test_recovery_after_actual_process_exit(
    m4_workspace: Path, mock_m4_validation, phase: str
) -> None:
    service = Incidents(m4_workspace, runner=mock_m4_validation)
    record = proposed(service) if phase == "validation" else approved(service)
    digest = record["candidates"][-1]["candidate_sha256"]
    original = (m4_workspace / ADAPTER_PATH).read_bytes()
    script = """
import os
import sys
from pathlib import Path
from schemashield import mutation_journal
from schemashield.incidents import Incidents

path, incident_id, version, digest, phase = sys.argv[1:]
replace = mutation_journal.replace_adapter

def interrupt(*args, **kwargs):
    if phase == "after":
        replace(*args, **kwargs)
    os._exit(73)

class InterruptedRunner:
    validate = interrupt

service = Incidents(Path(path), runner=InterruptedRunner())
if phase == "validation":
    service.validate(incident_id)
else:
    if phase == "before":
        os.replace = interrupt
    else:
        mutation_journal.replace_adapter = interrupt
    service.apply(incident_id, int(version), digest)
"""
    process = subprocess.run(
        [
            sys.executable,
            "-c",
            script,
            str(m4_workspace),
            record["id"],
            str(record["version"]),
            digest,
            phase,
        ],
        check=False,
        timeout=15,
        capture_output=True,
    )
    assert process.returncode == 73, process.stderr
    stages = (m4_workspace / ADAPTER_PATH).parent.glob(".schemashield-*.tmp")
    assert len(list(stages)) == (1 if phase == "before" else 0)
    restarted = Incidents(m4_workspace)
    assert not list((m4_workspace / ADAPTER_PATH).parent.glob(".schemashield-*.tmp"))
    detail = restarted.detail(record["id"])
    expected = {
        "before": "AWAITING_APPROVAL",
        "after": "APPLIED",
        "validation": "FAILED",
    }
    assert detail["state"] == expected[phase]
    if phase == "validation":
        assert detail["repair_attempts"][0]["status"] == "INTERRUPTED"
    else:
        assert detail["mutations"][0]["status"] == (
            "COMPLETED" if phase == "after" else "ABORTED"
        )
    assert ((m4_workspace / ADAPTER_PATH).read_bytes() != original) is (
        phase == "after"
    )


def test_concurrent_validation_and_startup_do_not_duplicate_live_work(
    m4_workspace: Path,
    mock_m4_validation,
) -> None:
    entered, release = Event(), Event()

    class BlockingRunner:
        def validate(self, workspace, candidate):
            entered.set()
            assert release.wait(5)
            return mock_m4_validation.validate(workspace, candidate)

    first = Incidents(m4_workspace, runner=BlockingRunner())
    record = proposed(first)
    with ThreadPoolExecutor(1) as workers:
        running = workers.submit(first.validate, record["id"], record["version"])
        try:
            assert entered.wait(5)
            second = Incidents(m4_workspace, runner=mock_m4_validation)
            assert second.detail(record["id"])["state"] == "VALIDATING"
            with pytest.raises(WorkspaceBusy):
                second.validate(record["id"], record["version"])
        finally:
            release.set()
        assert running.result(timeout=5)["state"] == "AWAITING_APPROVAL"
    assert mock_m4_validation.calls == 1


def test_contract_is_rechecked_after_intent_commit(
    m4_workspace: Path,
    mock_m4_validation,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = Incidents(m4_workspace, runner=mock_m4_validation)
    record = approved(service)
    original = (m4_workspace / ADAPTER_PATH).read_bytes()
    contract = m4_workspace / CONTRACT_V2
    replace = mutation_journal.replace_adapter

    def stale(*args, **kwargs):
        contract.write_bytes(contract.read_bytes() + b"\n")
        return replace(*args, **kwargs)

    monkeypatch.setattr(mutation_journal, "replace_adapter", stale)
    with pytest.raises(IncidentError, match="mutation aborted"):
        apply(service, record)
    assert service.detail(record["id"])["mutations"][0]["status"] == "ABORTED"
    assert (m4_workspace / ADAPTER_PATH).read_bytes() == original


def test_no_action_for_identical_contracts(m4_workspace: Path) -> None:
    (m4_workspace / CONTRACT_V2).write_bytes((m4_workspace / CONTRACT_V1).read_bytes())
    result = proposed(Incidents(m4_workspace))
    assert result["state"] == "NO_ACTION"
    assert result["candidates"] == []


@pytest.mark.parametrize(
    ("relative", "before", "after"),
    [
        (ADAPTER_PATH, b"    return {", b"    # Source moved\n    return {"),
        (ADAPTER_PATH, b'return {"transaction_id":', b'return {"other":'),
        (CONTRACT_V1, b'"1.0.0"', b'"1.0.1"'),
        (CONTRACT_V2, b'"2.0.0"', b'"2.0.1"'),
        (HINT_PATH, b"{", b"{\n"),
    ],
)
def test_proposal_refuses_drift_and_preserves_analysis(
    m4_workspace,
    relative,
    before,
    after,
):
    service = Incidents(m4_workspace)
    record = service.create(SCENARIO)
    analysis = service.analyze(record["id"], record["version"])
    events = service.events(record["id"])
    path = m4_workspace / relative
    source = path.read_bytes()
    assert before in source
    path.write_bytes(source.replace(before, after, 1))
    with pytest.raises(IncidentError, match="reanalyze in a new incident"):
        service.propose(record["id"], analysis["version"])
    assert service.detail(record["id"]) == analysis
    assert service.events(record["id"]) == events
    if relative == ADAPTER_PATH and b"Source moved" in after:
        fresh = proposed(service)
        assert fresh["state"] == "PROPOSED"
        assert [
            impact["line"]
            for impact in fresh["impacts"]
            if impact["status"] == "observed"
        ] == [19]
        assert fresh["candidates"][0]["edit"]["line"] == 19


def test_proposal_after_restart_uses_persisted_bound_analysis(m4_workspace):
    from hashlib import sha256

    service = Incidents(m4_workspace)
    record = service.create(SCENARIO)
    analysis = service.analyze(record["id"], record["version"])
    binding = service.events(record["id"])[-1]["payload"]
    for key, relative in (
        ("source_sha256", ADAPTER_PATH),
        ("old_sha256", CONTRACT_V1),
        ("target_sha256", CONTRACT_V2),
        ("hint_sha256", HINT_PATH),
    ):
        assert (
            binding[key] == sha256((m4_workspace / relative).read_bytes()).hexdigest()
        )
    assert len(binding["diagnostic_sha256"]) == 64
    restarted = Incidents(m4_workspace)
    with pytest.raises(IncidentError, match="stale incident version"):
        restarted.propose(record["id"], record["version"])
    result = restarted.propose(record["id"], analysis["version"])
    assert result["state"] == "PROPOSED"
    assert result["candidates"][0]["source_sha256"] == binding["source_sha256"]
    assert result["impacts"] == analysis["impacts"]


@pytest.mark.parametrize("operation", ["analyze", "propose"])
def test_concurrent_analysis_or_proposal_only_records_one_transition(
    m4_workspace, operation
):
    from threading import Barrier

    first, second = Incidents(m4_workspace), Incidents(m4_workspace)
    record = first.create(SCENARIO)
    if operation == "propose":
        record = first.analyze(record["id"], record["version"])
    barrier = Barrier(2)

    def advance(service):
        barrier.wait(timeout=5)
        try:
            return getattr(service, operation)(record["id"], record["version"])
        except IncidentError as exc:
            return str(exc)

    with ThreadPoolExecutor(2) as workers:
        outcomes = list(workers.map(advance, (first, second)))
    (winner,) = [result for result in outcomes if isinstance(result, dict)]
    (refusal,) = [result for result in outcomes if isinstance(result, str)]
    assert refusal in {
        "another workspace operation is in progress",
        "stale incident version",
    }
    assert winner["version"] == record["version"] + 1
    assert len(first.events(record["id"])) == winner["version"]


@pytest.mark.parametrize("stage", ["propose", "validate", "approve", "apply"])
def test_historical_unbound_analysis_is_readable_but_cannot_advance(
    m4_workspace,
    mock_m4_validation,
    stage,
):
    service = Incidents(m4_workspace, runner=mock_m4_validation)
    record = service.create(SCENARIO)
    record = service.analyze(record["id"], record["version"])
    if stage in {"validate", "approve", "apply"}:
        record = service.propose(record["id"], record["version"])
    if stage in {"approve", "apply"}:
        record = service.validate(record["id"], record["version"])
        digest = record["candidates"][0]["candidate_sha256"]
    if stage == "apply":
        record = service.decide(record["id"], record["version"], digest, "approve")
    ident, version = record["id"], record["version"]
    with service.store.transaction() as db:
        db.execute(
            """UPDATE events SET payload_json = ?
               WHERE incident_id = ? AND event_type = 'ANALYZED'""",
            (
                '{"changes":2,"impacts":2,"previous_state":"DETECTED","state":"ANALYZED","version":2}',
                ident,
            ),
        )
    restarted = Incidents(m4_workspace)
    assert restarted.detail(ident) == record
    historical = restarted.events(ident)[1]["payload"]
    with pytest.raises(IncidentError, match="reanalyze in a new incident"):
        if stage == "approve":
            restarted.decide(ident, version, digest, "approve")
        elif stage == "apply":
            restarted.apply(ident, version, digest)
        else:
            getattr(restarted, stage)(ident, version)
    assert restarted.events(ident)[1]["payload"] == historical
    assert restarted.detail(ident)["mutations"] == []


def test_proposal_rejects_persisted_impact_mismatch(m4_workspace):
    service = Incidents(m4_workspace)
    record = service.create(SCENARIO)
    analysis = service.analyze(record["id"], record["version"])
    with service.store.transaction() as db:
        db.execute("UPDATE impacts SET evidence_json = '{}'")
    with pytest.raises(IncidentError, match="persisted analysis evidence changed"):
        service.propose(record["id"], analysis["version"])


@pytest.mark.parametrize("mode", ["baseline", "restored"])
def test_source_verification_is_not_a_candidate_approval_receipt(
    m4_workspace,
    mock_m4_validation,
    mode,
):
    import json
    from dataclasses import asdict

    from schemashield.incident_evidence import receipt_digest
    from schemashield.storage import json_text

    service = Incidents(m4_workspace, runner=mock_m4_validation)
    record = service.validate(proposed(service)["id"])
    ident = record["id"]
    candidate = record["candidates"][0]
    source = (m4_workspace / ADAPTER_PATH).read_bytes()
    result = mock_m4_validation.verify_source(m4_workspace, mode, source)
    substitute = json_text(asdict(result))
    digest = receipt_digest(candidate["id"], substitute)
    with service.store.transaction() as db:
        db.execute(
            "UPDATE validations SET result_json = ?, receipt_sha256 = ?",
            (substitute, digest),
        )
        event_row = db.execute(
            "SELECT id, payload_json FROM events WHERE event_type = 'VALIDATED'"
        ).fetchone()
        event_payload = json.loads(event_row["payload_json"])
        event_payload["receipt_sha256"] = digest
        db.execute(
            "UPDATE events SET payload_json = ? WHERE id = ?",
            (json_text(event_payload), event_row["id"]),
        )
    with pytest.raises(IncidentError, match="validation evidence"):
        service.decide(
            ident, record["version"], candidate["candidate_sha256"], "approve"
        )
    assert (m4_workspace / ADAPTER_PATH).read_bytes() == source
    assert service.detail(ident)["approval"] is None


@pytest.mark.parametrize(
    "prefix",
    [
        pytest.param(
            "    try:\n        return None\n    finally:\n        pass\n",
            id="try-return-finally-pass",
        ),
        pytest.param("    while True:\n        continue\n", id="infinite-loop"),
        pytest.param("    1 / 0\n", id="division-expression"),
        pytest.param("    unused = 1 / 0\n", id="division-rhs"),
    ],
)
def test_unresolved_reachability_refuses_incident_proposal(
    m4_workspace: Path, prefix: str
) -> None:
    path = m4_workspace / ADAPTER_PATH
    original = path.read_text()
    source = original.replace(
        "    response = await", prefix + "    response = await", 1
    )
    compile(source, str(path), "exec")
    path.write_text(source)
    provider, runner = Mock(), Mock()
    # A proposal call on the baseline would still produce the real candidate.
    provider.propose.side_effect = DeterministicRepairProvider().propose
    service = Incidents(m4_workspace, provider=provider, runner=runner)
    created = service.create(SCENARIO)
    analyzed = service.analyze(created["id"], created["version"])
    result = service.propose(analyzed["id"], analyzed["version"])

    assert result["state"] == "NEEDS_REVIEW"
    assert result["candidates"] == result["mutations"] == []
    assert result["attempts"] == 0
    provider.propose.assert_not_called()
    runner.validate.assert_not_called()
    assert path.read_bytes() == source.encode("utf-8")
