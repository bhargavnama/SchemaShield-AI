"""Reconcile SQLite intents against the authorized adapter's actual bytes."""

import sqlite3
from collections.abc import Callable
from hashlib import sha256
from typing import Literal

from schemashield._evidence_json import load_evidence
from schemashield._local_files import InputFileError
from schemashield.incident_evidence import approval_logged, receipt_digest
from schemashield.incident_state import IncidentError, State
from schemashield.repair import read_adapter
from schemashield.storage import Store, event, incident, transition, uid, utc_now
from schemashield.workspace import clear_staging, replace_adapter

MutationKind = Literal["apply", "rollback"]


def begin_mutation(
    db: sqlite3.Connection,
    row: sqlite3.Row,
    candidate_id: str,
    kind: MutationKind,
    original: bytes,
    before: str,
    after: str,
) -> str:
    if db.execute(
        "SELECT 1 FROM mutations WHERE status IN ('CONFLICT','PENDING')"
    ).fetchone():
        raise IncidentError("workspace has an unresolved mutation journal entry")
    if kind == "rollback":
        approval = _approved_candidate(db, row, candidate_id)
        if approval is None or row["version"] != approval["approved_version"] + 1:
            raise IncidentError("rollback approval or receipt evidence is invalid")
    intent_id = uid()
    db.execute(
        """INSERT INTO mutations (id, incident_id, candidate_id, kind, status,
               original_snapshot, before_sha256, after_sha256,
               incident_version, created_at)
           VALUES (?, ?, ?, ?, 'PENDING', ?, ?, ?, ?, ?)""",
        (
            intent_id,
            row["id"],
            candidate_id,
            kind,
            original,
            before,
            after,
            row["version"],
            utc_now(),
        ),
    )
    event(
        db,
        row["id"],
        f"{kind.upper()}_INTENT",
        intent_id=intent_id,
        before_sha256=before,
        after_sha256=after,
        version=row["version"],
    )
    return intent_id


def _approved_candidate(
    db: sqlite3.Connection, row: sqlite3.Row, candidate_id: str
) -> sqlite3.Row | None:
    approval = db.execute(
        "SELECT * FROM approvals WHERE incident_id = ? AND candidate_id = ?",
        (row["id"], candidate_id),
    ).fetchone()
    if approval is None or not approval_logged(db, approval):
        return None
    candidate = db.execute(
        """SELECT c.*, a.candidate_sha256 AS approved_hash,
                  a.incident_version AS approved_version,
                  a.decision, a.receipt_sha256 AS approved_receipt,
                  v.receipt_sha256, v.result_json, v.passed
           FROM candidates c
           JOIN approvals a ON a.candidate_id = c.id
           JOIN validations v ON v.candidate_id = c.id
           WHERE c.id = ? AND c.incident_id = ?""",
        (candidate_id, row["id"]),
    ).fetchone()
    if (
        candidate is None
        or candidate["decision"] != "approve"
        or candidate["passed"] != 1
        or candidate["approved_receipt"] != candidate["receipt_sha256"]
        or receipt_digest(candidate_id, candidate["result_json"])
        != candidate["receipt_sha256"]
        or (candidate["old_contract_sha256"], candidate["target_contract_sha256"])
        != (row["old_sha256"], row["target_sha256"])
    ):
        return None
    # Historical rollback uses the original approval and bytes. Require an
    # unambiguous receipt without imposing a newer schema on those records.
    try:
        if isinstance(load_evidence(candidate["result_json"]), dict):
            return candidate
    except (TypeError, ValueError, RecursionError):
        pass
    return None


def _intent_valid(db: sqlite3.Connection, item: sqlite3.Row, row: sqlite3.Row) -> bool:
    candidate = _approved_candidate(db, row, item["candidate_id"])
    applying = item["kind"] == "apply"
    if (
        candidate is None
        or row["version"] != item["incident_version"]
        or row["version"] != candidate["approved_version"] + (0 if applying else 1)
        or row["state"] != (State.AWAITING_APPROVAL if applying else State.APPLIED)
    ):
        return False
    source_hash = item["before_sha256"] if applying else item["after_sha256"]
    candidate_hash = item["after_sha256"] if applying else item["before_sha256"]
    return (
        sha256(item["original_snapshot"]).hexdigest()
        == source_hash
        == candidate["source_sha256"]
        and sha256(candidate["content"]).hexdigest()
        == candidate_hash
        == candidate["candidate_sha256"]
        == candidate["approved_hash"]
    )


def reconcile(store: Store, intent_id: str, *, recovered: bool) -> str:
    """Called with the workspace lock held, including during startup recovery."""
    with store.transaction() as db:
        item = db.execute(
            "SELECT * FROM mutations WHERE id = ?", (intent_id,)
        ).fetchone()
        if item is None or item["status"] != "PENDING":
            raise IncidentError("mutation intent is missing or already resolved")
        row = incident(db, item["incident_id"])
        try:
            clear_staging(store.workspace, intent_id)
            actual_hash = sha256(read_adapter(store.workspace)).hexdigest()
        except (OSError, InputFileError, ValueError):
            actual_hash = None
        valid = _intent_valid(db, item, row)
        if valid and actual_hash == item["after_sha256"]:
            outcome = "COMPLETED"
        elif valid and actual_hash == item["before_sha256"]:
            outcome = "ABORTED"
        else:
            outcome = "CONFLICT"
        db.execute(
            "UPDATE mutations SET status = ?, finished_at = ? WHERE id = ?",
            (outcome, utc_now(), intent_id),
        )
        if recovered:
            event(
                db,
                row["id"],
                "MUTATION_RECOVERED",
                intent_id=intent_id,
                outcome=outcome,
                actual_sha256=actual_hash,
            )
        if outcome == "COMPLETED":
            target = State.APPLIED if item["kind"] == "apply" else State.ROLLED_BACK
            transition(
                db,
                row,
                target,
                target.value,
                intent_id=intent_id,
                source_sha256=actual_hash,
            )
        elif outcome == "ABORTED":
            event(db, row["id"], "MUTATION_ABORTED", intent_id=intent_id)
        elif row["state"] in {State.AWAITING_APPROVAL, State.APPLIED}:
            transition(
                db,
                row,
                State.NEEDS_REVIEW,
                "MUTATION_CONFLICT",
                intent_id=intent_id,
                actual_sha256=actual_hash,
            )
        else:
            event(
                db,
                row["id"],
                "MUTATION_CONFLICT",
                intent_id=intent_id,
                actual_sha256=actual_hash,
            )
        return outcome


def execute_replacement(
    store: Store,
    intent_id: str,
    before: str,
    content: bytes,
    *,
    recheck: Callable[[], None] | None = None,
) -> None:
    def verify_intent() -> None:
        with store.transaction(write=False) as db:
            item = db.execute(
                "SELECT * FROM mutations WHERE id = ?", (intent_id,)
            ).fetchone()
            if (
                item is None
                or item["status"] != "PENDING"
                or item["before_sha256"] != before
                or item["after_sha256"] != sha256(content).hexdigest()
                or not _intent_valid(db, item, incident(db, item["incident_id"]))
            ):
                raise IncidentError("mutation intent changed before replacement")
        if recheck is not None:
            recheck()

    try:
        replace_adapter(
            store.workspace, intent_id, before, content, recheck=verify_intent
        )
    except (OSError, InputFileError, IncidentError) as exc:
        outcome = reconcile(store, intent_id, recovered=True)
        if outcome != "COMPLETED":
            raise IncidentError(
                f"mutation {outcome.lower()}. Inspect the audit history."
            ) from exc
    else:
        outcome = reconcile(store, intent_id, recovered=False)
    if outcome != "COMPLETED":
        raise IncidentError(f"mutation {outcome.lower()}. Inspect the audit history.")
