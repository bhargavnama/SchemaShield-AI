"""Negative receipt and evidence cases use mocked Docker transcripts."""

import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from schemashield import incidents
from schemashield._local_files import InputFileError
from schemashield._validation_bundle import ADAPTER_PATH
from schemashield.dashboard_verification import verify_integration
from schemashield.incident_evidence import receipt_digest
from schemashield.incident_state import EvidenceLimit, IncidentError
from schemashield.incidents import Incidents
from schemashield.scenarios import PAYMENT_ID_RENAME
from schemashield.storage import MAX_RECORD_BYTES, event, json_text
from schemashield.workspace import replace_adapter


def _propose(service: Incidents) -> str:
    identity = service.create(PAYMENT_ID_RENAME.id)["id"]
    service.analyze(identity)
    service.propose(identity)
    return identity


def _rewrite(service, record, edit):
    payload = record["candidates"][0]["validation"]["result"]
    edit(payload)
    _rewrite_result(service, record, json_text(payload))


def _rewrite_result(service, record, encoded):
    candidate = record["candidates"][0]
    digest = receipt_digest(candidate["id"], encoded)
    with service.store.transaction() as db:
        db.execute(
            "UPDATE validations SET result_json = ?, receipt_sha256 = ? "
            "WHERE candidate_id = ?",
            (encoded, digest, candidate["id"]),
        )
        db.execute(
            "UPDATE approvals SET receipt_sha256 = ? WHERE candidate_id = ?",
            (digest, candidate["id"]),
        )
        for row in db.execute(
            "SELECT * FROM events WHERE incident_id = ? "
            "AND event_type IN ('VALIDATED', 'APPROVED')",
            (record["id"],),
        ).fetchall():
            audit = json.loads(row["payload_json"])
            audit["receipt_sha256"] = digest
            db.execute(
                "UPDATE events SET payload_json = ? WHERE id = ?",
                (json_text(audit), row["id"]),
            )
    return digest


def _alter(payload, case):
    if case == "missing_mode":
        del payload["mode"]
    elif case == "missing_checks":
        payload["tests"].pop()
    elif case == "runtime":
        payload["isolation"]["runtime"]["no_new_privileges"] = False
        log = json.loads(payload["log"])
        log["isolation"] = payload["isolation"]["runtime"]
        payload["log"] = json.dumps(log)
    elif case == "memory":
        payload["isolation"]["memory_bytes"] = 2**31
    else:
        field, value = {
            "mode": ("mode", "baseline"),
            "candidate": ("candidate_id", str(uuid4())),
            "incident": ("incident_id", str(uuid4())),
            "hash": ("candidate_sha256", "1" * 64),
            "bundle": ("test_bundle_sha256", "1" * 64),
            "image": ("image_id", "sha256:" + "1" * 64),
            "fixture": ("fixture", "holdout"),
            "failure": ("status", "tests_failed"),
            "truncated": ("output_truncated", True),
            "cleanup": ("cleanup_confirmed", False),
            "timeout": ("duration_ms", 60001),
        }[case]
        payload[field] = value


@pytest.mark.parametrize("transition", ["approve", "apply"])
@pytest.mark.parametrize(
    "case",
    [
        "missing_mode",
        "mode",
        "candidate",
        "incident",
        "hash",
        "bundle",
        "image",
        "fixture",
        "missing_checks",
        "runtime",
        "memory",
        "failure",
        "truncated",
        "cleanup",
        "timeout",
    ],
)
def test_recomputed_checksums_do_not_bypass_receipt_contract(
    m4_workspace, mock_m4_validation, transition, case
):
    service = Incidents(m4_workspace, runner=mock_m4_validation)
    adapter = m4_workspace / ADAPTER_PATH
    original = adapter.read_bytes()
    record = service.validate(_propose(service))
    identity, version = record["id"], record["version"]
    digest = record["candidates"][0]["candidate_sha256"]
    if transition == "apply":
        record = service.decide(identity, version, digest, "approve")
    _rewrite(service, record, lambda payload: _alter(payload, case))
    with pytest.raises(IncidentError, match="validation evidence"):
        if transition == "apply":
            service.apply(identity, record["version"], digest)
        else:
            service.decide(identity, version, digest, "approve")
    assert adapter.read_bytes() == original
    assert service.detail(identity)["mutations"] == []


@pytest.mark.parametrize("transition", ["approve", "apply"])
@pytest.mark.parametrize(
    ("field", "replacement"),
    [
        (
            '"cleanup_confirmed":true',
            '"cleanup_confirmed":false,"cleanup_confirmed":true',
        ),
        (
            '"cleanup_confirmed":true',
            '"cleanup_confirmed":true,"cleanup_confirmed":false',
        ),
        (
            '"cleanup_confirmed":true',
            '"cleanup_confirmed":true,"cleanup_confirmed":true',
        ),
        ('"mode":"candidate"', '"mode":"baseline","mode":"candidate"'),
        ('"mode":"candidate"', '"mode":"candidate","mode":"baseline"'),
        ('"read_only":true', '"read_only":false,"read_only":true'),
    ],
    ids=[
        "cleanup-false-first",
        "cleanup-false-last",
        "identical",
        "mode-baseline-first",
        "mode-baseline-last",
        "nested",
    ],
)
def test_duplicate_receipt_fields_block_transitions(
    m4_workspace, mock_m4_validation, transition, field, replacement
):
    _assert_invalid_receipt_refused(
        m4_workspace,
        mock_m4_validation,
        transition,
        lambda payload: payload.replace(field, replacement, 1),
    )


@pytest.mark.parametrize("transition", ["approve", "apply"])
def test_malformed_receipts_block_transitions(
    m4_workspace, mock_m4_validation, transition
):
    _assert_invalid_receipt_refused(
        m4_workspace, mock_m4_validation, transition, lambda payload: payload[:-1]
    )


def _assert_invalid_receipt_refused(workspace, runner, transition, rewrite):
    service = Incidents(workspace, runner=runner)
    adapter = workspace / ADAPTER_PATH
    original = adapter.read_bytes()
    ready = service.validate(_propose(service))
    identity = ready["id"]
    candidate = ready["candidates"][0]
    candidate_hash = candidate["candidate_sha256"]
    if transition == "apply":
        ready = service.decide(identity, ready["version"], candidate_hash, "approve")
    canonical = json_text(candidate["validation"]["result"])
    assert candidate["validation"]["result"]["receipt_schema_version"] == 2
    assert (
        receipt_digest(candidate["id"], canonical)
        == candidate["validation"]["receipt_sha256"]
    )
    malformed = rewrite(canonical)
    assert malformed != canonical
    digest = _rewrite_result(service, ready, malformed)
    with pytest.raises(IncidentError, match="validation evidence"):
        if transition == "apply":
            service.apply(identity, ready["version"], candidate_hash)
        else:
            service.decide(identity, ready["version"], candidate_hash, "approve")
    assert adapter.read_bytes() == original
    with service.store.transaction(write=False) as db:
        assert db.execute("SELECT count(*) FROM mutations").fetchone()[0] == 0
        assert tuple(
            db.execute("SELECT result_json, receipt_sha256 FROM validations").fetchone()
        ) == (malformed, digest)
        row = db.execute("SELECT state, version FROM incidents").fetchone()
        approvals = db.execute("SELECT id, receipt_sha256 FROM approvals").fetchall()
    if transition == "apply":
        assert tuple(row) == ("STALE", ready["version"] + 1)
        assert [tuple(approval) for approval in approvals] == [
            (ready["approval"]["id"], digest)
        ]
        assert service.events(identity)[-1]["event_type"] == "APPLY_REFUSED"
    else:
        assert tuple(row) == ("AWAITING_APPROVAL", ready["version"])
        assert approvals == []
    displayed = service.detail(identity)["candidates"][0]["validation"]
    assert displayed["passed"] is False
    assert displayed["result"]["status"] == "integrity_error"
    assert displayed["result"]["detail"] == "stored validation evidence is malformed"


@pytest.mark.parametrize(
    ("transition", "kind", "message"),
    [
        ("approve", "ANALYZED", "analysis inputs or evidence"),
        ("approve", "PROPOSED", "invalid proposal provenance"),
        ("approve", "VALIDATED", "validation evidence"),
        ("apply", "VALIDATED", "validation evidence"),
        ("apply", "APPROVED", "approval audit evidence"),
        ("rollback", "APPROVED", "rollback approval or receipt evidence"),
    ],
)
def test_duplicate_audit_fields_cannot_authorize_transitions(
    m4_workspace, mock_m4_validation, transition, kind, message
):
    service = Incidents(m4_workspace, runner=mock_m4_validation)
    record = service.validate(_propose(service))
    identity = record["id"]
    candidate_hash = record["candidates"][0]["candidate_sha256"]
    if transition in {"apply", "rollback"}:
        record = service.decide(identity, record["version"], candidate_hash, "approve")
    if transition == "rollback":
        record = service.apply(identity, record["version"], candidate_hash)
    adapter = m4_workspace / ADAPTER_PATH
    before = adapter.read_bytes()
    with service.store.transaction() as db:
        audit = db.execute(
            "SELECT id, payload_json FROM events WHERE event_type = ?", (kind,)
        ).fetchone()
        payload = json.loads(audit["payload_json"])
        field = "version"
        if kind == "PROPOSED":
            # Duplicate an identical field inside a nested audit object.
            raw = audit["payload_json"].replace(
                '"schema_version":1', '"schema_version":1,"schema_version":1', 1
            )
        else:
            raw = f'{{"{field}":{payload[field] + 1},' + audit["payload_json"][1:]
        assert raw != audit["payload_json"] and json.loads(raw) == payload
        db.execute(
            "UPDATE events SET payload_json = ? WHERE id = ?", (raw, audit["id"])
        )
    with pytest.raises(IncidentError, match=message):
        if transition == "apply":
            service.apply(identity, record["version"], candidate_hash)
        elif transition == "rollback":
            service.rollback(identity, record["version"])
        else:
            service.decide(identity, record["version"], candidate_hash, "approve")
    assert adapter.read_bytes() == before
    reloaded = service.detail(identity)
    assert reloaded["mutations"] == record["mutations"]
    assert reloaded["approval"] == record["approval"]
    expected_state = (
        "STALE" if (transition, kind) == ("apply", "VALIDATED") else record["state"]
    )
    assert reloaded["state"] == expected_state


def _legacy(payload):
    for key in (
        "receipt_schema_version",
        "fixture",
        "image_platform",
        "resource_attempt_id",
        "incident_id",
        "candidate_id",
    ):
        del payload[key]
    for key in ("container_image_id", "entrypoint", "host_deadline_seconds"):
        del payload["isolation"][key]


def test_legacy_receipts_remain_readable_and_applied_source_can_roll_back(
    m4_workspace, mock_m4_validation
):
    service = Incidents(m4_workspace, runner=mock_m4_validation)
    adapter = m4_workspace / ADAPTER_PATH
    original = adapter.read_bytes()
    pending = service.validate(_propose(service))
    _rewrite(service, pending, _legacy)
    with pytest.raises(IncidentError, match="Start a new incident"):
        service.decide(
            pending["id"],
            pending["version"],
            pending["candidates"][0]["candidate_sha256"],
            "approve",
        )
    assert service.detail(pending["id"])["state"] == "AWAITING_APPROVAL"

    second = service.validate(_propose(service))
    digest = second["candidates"][0]["candidate_sha256"]
    approved = service.decide(second["id"], second["version"], digest, "approve")
    applied = service.apply(approved["id"], approved["version"], digest)
    _rewrite(service, applied, _legacy)
    restarted = Incidents(m4_workspace, runner=mock_m4_validation)
    assert verify_integration(restarted, applied["id"], applied["version"])["passed"]
    assert (
        restarted.rollback(applied["id"], applied["version"])["state"] == "ROLLED_BACK"
    )
    assert adapter.read_bytes() == original


def test_oversized_new_evidence_refuses_validation_without_partial_record(
    m4_workspace, mock_m4_validation, monkeypatch
):
    validate = mock_m4_validation.validate
    monkeypatch.setattr(
        mock_m4_validation,
        "validate",
        lambda *args: replace(validate(*args), log="x" * MAX_RECORD_BYTES),
    )
    service = Incidents(m4_workspace, runner=mock_m4_validation)
    identity = _propose(service)
    with pytest.raises(EvidenceLimit):
        with service.store.transaction() as db:
            event(db, identity, "TOO_LARGE", payload="x" * MAX_RECORD_BYTES)
    record = service.validate(identity)
    assert record["state"] == "FAILED" and not record["approval"]
    receipt = record["candidates"][0]["validation"]["result"]
    assert receipt["status"] == "integrity_error" and not receipt["log"]
    assert "byte limit" in receipt["detail"]
    assert "TOO_LARGE" not in [row["event_type"] for row in service.events(identity)]


def test_operational_filesystem_error_is_safe_in_response_and_audit(
    m4_workspace, mock_m4_validation, monkeypatch
):
    service = Incidents(m4_workspace, runner=mock_m4_validation)
    identity = _propose(service)
    marker = "SYNTHETIC-SENSITIVE-DO-NOT-DISCLOSE"

    def fail(_path):
        raise OSError(f"permission failure /private/{marker}")

    monkeypatch.setattr(incidents, "bundle_sha256", fail)
    with pytest.raises(IncidentError, match="trusted validation inputs") as error:
        service.validate(identity)
    assert marker not in str(error.value)
    assert marker not in json_text(service.events(identity))
    assert service.detail(identity)["state"] == "FAILED"
    assert mock_m4_validation.calls == 0


@pytest.mark.parametrize("target", ["adapter", "stage"])
def test_same_bytes_with_a_replaced_inode_are_refused(m4_workspace: Path, target: str):
    adapter = m4_workspace / ADAPTER_PATH
    intent = uuid4()
    source = adapter.read_bytes()
    stage = adapter.with_name(f".schemashield-{intent.hex}.tmp")

    def recheck():
        selected = adapter if target == "adapter" else stage
        external = selected.with_name("external-writer")
        external.write_bytes(selected.read_bytes())
        external.replace(selected)

    with pytest.raises(InputFileError, match="changed"):
        replace_adapter(
            m4_workspace,
            str(intent),
            sha256(source).hexdigest(),
            source + b"\n",
            recheck=recheck,
        )
    assert adapter.read_bytes() == source
    assert not stage.exists()


def test_external_edit_before_approval_never_records_approval(
    m4_workspace, mock_m4_validation
):
    service = Incidents(m4_workspace, runner=mock_m4_validation)
    ready = service.validate(_propose(service))
    adapter = m4_workspace / ADAPTER_PATH
    external = adapter.read_bytes() + b"\n# external edit\n"
    adapter.write_bytes(external)
    with pytest.raises(IncidentError, match="analysis inputs or evidence changed"):
        service.decide(
            ready["id"],
            ready["version"],
            ready["candidates"][0]["candidate_sha256"],
            "approve",
        )
    assert service.detail(ready["id"])["approval"] is None
    assert adapter.read_bytes() == external
