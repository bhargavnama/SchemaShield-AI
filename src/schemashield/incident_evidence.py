"""Persist and verify incident evidence without exposing source snapshots."""

import json
import sqlite3
from dataclasses import asdict, fields
from hashlib import sha256
from pathlib import Path

from schemashield._evidence_json import load_evidence
from schemashield._validation_bundle import bundle_sha256
from schemashield.diagnostics import Diagnostic
from schemashield.incident_state import EvidenceLimit, IncidentError
from schemashield.policy import VerifiedCandidate
from schemashield.repair import LiteralEdit, Proposal
from schemashield.storage import (
    MAX_DIAGNOSTIC_BYTES,
    MAX_DIFF_BYTES,
    bounded_json,
    json_text,
    uid,
    utc_now,
)
from schemashield.validation import ValidationResult, passing_evidence

_CURRENT_RECEIPT_FIELDS = {field.name for field in fields(ValidationResult)}


def analysis_binding(
    diagnostic: Diagnostic, hint_sha256: str | None
) -> dict[str, object]:
    evidence = {
        "changes": [asdict(item) for item in diagnostic.changes],
        "impacts": [asdict(item) for item in diagnostic.impacts],
    }
    return {
        "source_sha256": diagnostic.source_sha256,
        "old_sha256": diagnostic.old.sha256,
        "target_sha256": diagnostic.target.sha256,
        "hint_sha256": hint_sha256,
        "diagnostic_sha256": sha256(
            bounded_json(evidence, MAX_DIAGNOSTIC_BYTES).encode()
        ).hexdigest(),
    }


def require_analysis_binding(
    db: sqlite3.Connection, incident_id: str, binding: dict[str, object]
) -> None:
    if not _event_matches(db, incident_id, "ANALYZED", **binding):
        raise IncidentError(
            "analysis inputs or evidence changed or are missing; "
            "reanalyze in a new incident"
        )
    # Confirm the persisted views agree with the versioned analysis event.
    try:
        changes = [
            load_evidence(row[0])
            for row in db.execute(
                "SELECT evidence_json FROM changes "
                "WHERE incident_id = ? ORDER BY ordinal",
                (incident_id,),
            )
        ]
        impacts = [
            load_evidence(row[0])
            for row in db.execute(
                "SELECT i.evidence_json FROM impacts i "
                "JOIN changes c ON c.id = i.change_id "
                "WHERE c.incident_id = ? ORDER BY i.ordinal",
                (incident_id,),
            )
        ]
        proof = json_text({"changes": changes, "impacts": impacts})
        if sha256(proof.encode()).hexdigest() == binding["diagnostic_sha256"]:
            return
    except (ValueError, RecursionError):
        pass
    raise IncidentError(
        "persisted analysis evidence changed; reanalyze in a new incident"
    )


def save_analysis(
    db: sqlite3.Connection, incident_id: str, diagnostic: Diagnostic
) -> None:
    keys = {}
    for index, change in enumerate(diagnostic.changes):
        keys[change.id] = uid()
        db.execute(
            "INSERT INTO changes VALUES (?, ?, ?, ?, ?)",
            (keys[change.id], incident_id, change.id, index, json_text(asdict(change))),
        )
    for index, impact in enumerate(diagnostic.impacts):
        db.execute(
            "INSERT INTO impacts VALUES (?, ?, ?, ?)",
            (uid(), keys[impact.change_id], index, json_text(asdict(impact))),
        )


def save_candidate(
    db: sqlite3.Connection,
    incident_id: str,
    number: int,
    candidate: VerifiedCandidate,
    hint_sha256: str,
) -> str:
    proposal = candidate.proposal
    if len(candidate.diff.encode()) > MAX_DIFF_BYTES:
        raise EvidenceLimit("candidate diff exceeds its byte limit")
    candidate_id = uid()
    db.execute(
        """INSERT INTO candidates VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            candidate_id,
            incident_id,
            number,
            proposal.relative_path,
            proposal.source_sha256,
            proposal.old_contract_sha256,
            proposal.target_contract_sha256,
            hint_sha256,
            proposal.candidate_sha256,
            proposal.content,
            json_text(asdict(proposal.edit)),
            candidate.diff,
            candidate.changed_lines,
            utc_now(),
        ),
    )
    return candidate_id


def candidate_for(db: sqlite3.Connection, row: sqlite3.Row, number: int) -> sqlite3.Row:
    candidate = db.execute(
        "SELECT * FROM candidates WHERE incident_id = ? AND attempt = ?",
        (row["id"], number),
    ).fetchone()
    if candidate is None:
        raise IncidentError("candidate evidence is missing")
    return candidate


def proposal_from(row: sqlite3.Row) -> Proposal:
    try:
        return Proposal(
            row["relative_path"],
            row["source_sha256"],
            row["old_contract_sha256"],
            row["target_contract_sha256"],
            LiteralEdit(**load_evidence(row["edit_json"])),
            row["candidate_sha256"],
            row["content"],
        )
    except (TypeError, ValueError, RecursionError) as exc:
        raise IncidentError("candidate edit evidence is invalid") from exc


def receipt_digest(candidate_id: str, result_json: str) -> str:
    return sha256(f"{candidate_id}\n{result_json}".encode()).hexdigest()


def save_validation(
    db: sqlite3.Connection, candidate_id: str, result: ValidationResult, *, passed: bool
) -> str:
    payload = bounded_json(asdict(result))
    digest = receipt_digest(candidate_id, payload)
    db.execute(
        "INSERT INTO validations VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            uid(),
            candidate_id,
            int(passed),
            result.test_bundle_sha256,
            digest,
            payload,
            utc_now(),
        ),
    )
    return digest


def validation_receipt(
    db: sqlite3.Connection,
    workspace: Path,
    candidate: sqlite3.Row,
    *,
    historical_read_only: bool = False,
) -> sqlite3.Row:
    validation = db.execute(
        """SELECT v.*, a.status AS attempt_status
           FROM validations v JOIN attempts a ON a.candidate_id = v.candidate_id
           WHERE v.candidate_id = ? AND a.incident_id = ? AND a.number = ?""",
        (candidate["id"], candidate["incident_id"], candidate["attempt"]),
    ).fetchone()
    if (
        validation is None
        or validation["passed"] != 1
        or validation["attempt_status"] != "PASSED"
    ):
        raise IncidentError("candidate has no passing validation")
    try:
        payload = validation["result_json"]
        digest = receipt_digest(candidate["id"], payload)
        bundle = bundle_sha256(workspace)
        evidence = load_evidence(payload)
        result = ValidationResult(**evidence)
        if result.receipt_schema_version is None and not historical_read_only:
            raise IncidentError(
                "historical validation cannot authorize a new transition. "
                "Start a new incident and validate again."
            )
        scope = {
            "receipt_schema_version": 2,
            "image_id": result.image_id,
            "image_platform": result.image_platform,
            "fixture": result.fixture,
            "resource_attempt_id": result.resource_attempt_id,
        }
        current = (
            evidence.keys() == _CURRENT_RECEIPT_FIELDS
            and result.fixture == "primary"
            and result.incident_id == candidate["incident_id"]
            and result.candidate_id == candidate["id"]
            and passing_evidence(result, candidate["candidate_sha256"], bundle)
        )
        # Applied incidents may still run a fresh read-only verification.
        # Their original approval and journal retain the original evidence.
        if historical_read_only and "receipt_schema_version" not in evidence:
            current = (
                evidence.get("mode", "candidate") == "candidate"
                and result.candidate_sha256 == candidate["candidate_sha256"]
                and result.test_bundle_sha256 == bundle
                and result.status == "passed"
                and result.cleanup_confirmed is True
            )
            scope = {}
        if (
            digest == validation["receipt_sha256"]
            and bundle == validation["test_bundle_sha256"]
            and current
            and _event_matches(
                db,
                candidate["incident_id"],
                "VALIDATED",
                candidate_id=candidate["id"],
                candidate_sha256=candidate["candidate_sha256"],
                receipt_sha256=digest,
                **scope,
            )
        ):
            return validation
    except (OSError, ValueError, TypeError, RecursionError):
        pass
    raise IncidentError("validation evidence or trusted test bundle has changed")


def _event_matches(
    db: sqlite3.Connection, incident_id: str, kind: str, **expected: object
) -> bool:
    rows = db.execute(
        "SELECT payload_json FROM events WHERE incident_id = ? AND event_type = ?",
        (incident_id, kind),
    )
    matched = False
    for row in rows:
        try:
            payload = load_evidence(row[0])
        except (TypeError, ValueError, RecursionError):
            return False
        if not isinstance(payload, dict):
            return False
        matched |= all(k in payload and payload[k] == v for k, v in expected.items())
    return matched


def approval_logged(db: sqlite3.Connection, approval: sqlite3.Row) -> bool:
    return _event_matches(
        db,
        approval["incident_id"],
        "APPROVED",
        approval_id=approval["id"],
        candidate_sha256=approval["candidate_sha256"],
        receipt_sha256=approval["receipt_sha256"],
        version=approval["incident_version"],
        actor_label=approval["actor_label"],
    )


def candidate_view(db: sqlite3.Connection, candidate: sqlite3.Row) -> dict:
    result = dict(candidate)
    del result["content"]
    result["edit"] = json.loads(result.pop("edit_json"))
    validation = db.execute(
        "SELECT * FROM validations WHERE candidate_id = ?", (candidate["id"],)
    ).fetchone()
    if validation is None:
        result["validation"] = None
    else:
        proof = dict(validation)
        proof["passed"] = bool(proof["passed"])
        try:
            payload = load_evidence(proof.pop("result_json"))
            if not isinstance(payload, dict):
                raise ValueError("expected a receipt object")
            proof["result"] = payload
        except (TypeError, ValueError, RecursionError):
            proof["passed"] = False
            proof["result"] = asdict(
                ValidationResult(
                    "integrity_error",
                    candidate["candidate_sha256"],
                    detail="stored validation evidence is malformed",
                )
            )
        result["validation"] = proof
    return result
