"""Mode-specific integration evidence from the trusted Docker harness."""

from dataclasses import asdict, replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from schemashield._validation_bundle import VerificationMode, bundle_sha256
from schemashield.contracts import load_contract
from schemashield.demo_workspace import copy_fixture
from schemashield.diagnostics import diagnose
from schemashield.incident_evidence import (
    approval_logged,
    candidate_for,
    proposal_from,
    validation_receipt,
)
from schemashield.incident_state import (
    EvidenceLimit,
    IncidentError,
    IsolationUnavailable,
    State,
)
from schemashield.incidents import Incidents
from schemashield.policy import PolicyRejected, verify_candidate
from schemashield.repair import RepairRejected, prepare_repair, read_adapter
from schemashield.scenarios import PAYMENT_ID_RENAME
from schemashield.storage import MAX_RECORD_BYTES, bounded_json, event, incident
from schemashield.validation import (
    DockerRunner,
    SourceVerifier,
    VerificationResult,
    passing_verification,
    verify_baseline,
)


def _verify_source(
    service: Incidents, reference: Path, mode: VerificationMode, live: bytes
) -> VerificationResult:
    if isinstance(service.runner, DockerRunner):
        result = service.runner.verify_source(
            reference, mode, live, owner=service.workspace
        )
    elif isinstance(service.runner, SourceVerifier):
        result = service.runner.verify_source(reference, mode, live)
    else:
        raise IsolationUnavailable("isolated source verification is unavailable")
    try:
        bounded_json(asdict(result), MAX_RECORD_BYTES - 1024)
    except EvidenceLimit as exc:
        return VerificationResult(
            "integrity_error", sha256(live).hexdigest(), mode, detail=str(exc)
        )
    return result


def _live_unchanged(workspace: Path, snapshot: bytes) -> bool:
    try:
        return read_adapter(workspace) == snapshot
    except (OSError, ValueError):
        return False


def baseline(service: Incidents) -> dict:
    with service._command():
        if not isinstance(service.runner, SourceVerifier):
            raise IsolationUnavailable("isolated source verification is unavailable")
        try:
            evidence = asdict(verify_baseline(service.workspace, service.runner))
            bounded_json(evidence)
            return evidence
        except (OSError, ValueError) as exc:
            raise IncidentError(
                "cannot verify that the original adapter and trusted inputs are intact"
            ) from exc


def verify_integration(service: Incidents, incident_id: str, version: int) -> dict:
    workspace = service.workspace
    with (
        service._command(),
        TemporaryDirectory(prefix="schemashield-reference-") as directory,
    ):
        reference = Path(directory)
        with service.store.transaction(write=False) as db:
            row = incident(db, incident_id)
            if row["version"] != version:
                raise IncidentError("stale incident version")
            if row["state"] not in {State.APPLIED, State.ROLLED_BACK}:
                raise IncidentError("verify only an applied or rolled back incident")
            candidate = candidate_for(db, row, row["attempts"])
            approval = db.execute(
                "SELECT * FROM approvals WHERE incident_id = ?", (incident_id,)
            ).fetchone()
            journal = {
                item["kind"]: item
                for item in db.execute(
                    """SELECT * FROM mutations WHERE incident_id = ?
                       AND candidate_id = ? AND status = 'COMPLETED'""",
                    (incident_id, candidate["id"]),
                )
            }
            is_applied = row["state"] == State.APPLIED
            kind = "apply" if is_applied else "rollback"
            mode: VerificationMode = "applied" if is_applied else "restored"
            applied = journal.get("apply")
            snapshot = journal.get(kind)
            if (
                applied is None
                or snapshot is None
                or approval is None
                or approval["candidate_id"] != candidate["id"]
                or approval["decision"] != "approve"
                or not approval_logged(db, approval)
            ):
                raise IncidentError("approved mutation evidence is missing")
            original = applied["original_snapshot"]
            if (
                sha256(original).hexdigest() != candidate["source_sha256"]
                or applied["before_sha256"] != candidate["source_sha256"]
                or applied["after_sha256"] != candidate["candidate_sha256"]
                or approval["candidate_sha256"] != candidate["candidate_sha256"]
            ):
                raise IncidentError(
                    "mutation snapshot does not match the approved candidate"
                )
            try:
                live = read_adapter(workspace)
                live_sha256 = sha256(live).hexdigest()
                expected = (
                    candidate["candidate_sha256"]
                    if is_applied
                    else candidate["source_sha256"]
                )
                if live_sha256 != expected or live_sha256 != snapshot["after_sha256"]:
                    raise IncidentError("adapter conflicts with the recorded mutation")
                if is_applied:
                    copy_fixture(workspace, reference, original=original)
                    proof = validation_receipt(
                        db, reference, candidate, historical_read_only=True
                    )
                    if proof["receipt_sha256"] != approval["receipt_sha256"]:
                        raise IncidentError("approved validation receipt changed")
                    diagnostic = diagnose(reference, PAYMENT_ID_RENAME)
                    context = prepare_repair(reference, PAYMENT_ID_RENAME, diagnostic)
                    if context.hint_sha256 != candidate["hint_sha256"]:
                        raise IncidentError("trusted migration hint changed")
                    proposal = proposal_from(candidate)
                    verify_candidate(
                        reference, context, replace(proposal, content=live)
                    )
                else:
                    if (
                        snapshot["before_sha256"] != candidate["candidate_sha256"]
                        or snapshot["original_snapshot"] != original
                    ):
                        raise IncidentError(
                            "rollback snapshot does not match the journal"
                        )
                    reference = workspace
                    old, target = (
                        load_contract(Path(path), workspace=workspace).sha256
                        for path in (
                            PAYMENT_ID_RENAME.old_contract,
                            PAYMENT_ID_RENAME.new_contract,
                        )
                    )
                    if (old, target) != (
                        candidate["old_contract_sha256"],
                        candidate["target_contract_sha256"],
                    ):
                        raise IncidentError("recorded contract hashes changed")
                bundle = bundle_sha256(reference)
            except (OSError, ValueError, RepairRejected, PolicyRejected) as exc:
                raise IncidentError(
                    "cannot verify the recorded source and trusted inputs"
                ) from exc
        result = _verify_source(service, reference, mode, live)
        unchanged = _live_unchanged(workspace, live)
        passed = unchanged and passing_verification(result, mode, live_sha256, bundle)
        evidence = {
            "state": row["state"],
            "version": version,
            "live_sha256": live_sha256,
            "passed": passed,
            "result": asdict(result),
        }
        with service.store.transaction() as db:
            event(
                db,
                incident_id,
                "INTEGRATION_VERIFIED" if passed else "INTEGRATION_CHECK_FAILED",
                **evidence,
            )
        if not unchanged:
            raise IncidentError("adapter changed during isolated verification")
        if result.status in {"unavailable", "isolation_error", "cleanup_failed"}:
            raise IsolationUnavailable(
                "isolated verification unavailable. Inspect the audit timeline."
            )
        return evidence
