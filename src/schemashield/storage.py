"""Versioned SQLite records. Connections and transactions are operation-scoped."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from schemashield.incident_state import (
    TRANSITIONS,
    EvidenceLimit,
    IncidentError,
    State,
    UnknownIncident,
)
from schemashield.workspace import database_path

SCHEMA_VERSION = 1
MAX_RECORD_BYTES = 96 * 1024
MAX_DIAGNOSTIC_BYTES = 256 * 1024
MAX_DIFF_BYTES = 64 * 1024
_STATES = ", ".join(f"'{state.value}'" for state in State)
_SCHEMA = f"""
CREATE TABLE contract_versions (
    sha256 TEXT PRIMARY KEY CHECK(length(sha256) = 64),
    api_version TEXT NOT NULL,
    openapi_version TEXT NOT NULL
);
CREATE TABLE incidents (
    id TEXT PRIMARY KEY,
    scenario_id TEXT NOT NULL,
    old_sha256 TEXT NOT NULL REFERENCES contract_versions,
    target_sha256 TEXT NOT NULL REFERENCES contract_versions,
    state TEXT NOT NULL CHECK(state IN ({_STATES})),
    attempts INTEGER NOT NULL DEFAULT 0 CHECK(attempts BETWEEN 0 AND 2),
    version INTEGER NOT NULL DEFAULT 1 CHECK(version >= 1),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX one_applied_incident ON incidents(state) WHERE state = 'APPLIED';
CREATE TABLE changes (
    id TEXT PRIMARY KEY,
    incident_id TEXT NOT NULL REFERENCES incidents,
    change_key TEXT NOT NULL CHECK(length(change_key) = 64),
    ordinal INTEGER NOT NULL CHECK(ordinal >= 0),
    evidence_json TEXT NOT NULL,
    UNIQUE(incident_id, change_key),
    UNIQUE(incident_id, ordinal)
);
CREATE TABLE impacts (
    id TEXT PRIMARY KEY,
    change_id TEXT NOT NULL REFERENCES changes,
    ordinal INTEGER NOT NULL CHECK(ordinal >= 0),
    evidence_json TEXT NOT NULL
);
CREATE TABLE candidates (
    id TEXT PRIMARY KEY,
    incident_id TEXT NOT NULL REFERENCES incidents,
    attempt INTEGER NOT NULL CHECK(attempt BETWEEN 1 AND 2),
    relative_path TEXT NOT NULL CHECK(relative_path = 'demo/consumer/adapter.py'),
    source_sha256 TEXT NOT NULL CHECK(length(source_sha256) = 64),
    old_contract_sha256 TEXT NOT NULL REFERENCES contract_versions,
    target_contract_sha256 TEXT NOT NULL REFERENCES contract_versions,
    hint_sha256 TEXT NOT NULL CHECK(length(hint_sha256) = 64),
    candidate_sha256 TEXT NOT NULL CHECK(length(candidate_sha256) = 64),
    content BLOB NOT NULL
        CHECK(typeof(content) = 'blob' AND length(content) BETWEEN 1 AND 1048576),
    edit_json TEXT NOT NULL,
    diff TEXT NOT NULL,
    changed_lines INTEGER NOT NULL CHECK(changed_lines BETWEEN 1 AND 50),
    created_at TEXT NOT NULL,
    UNIQUE(incident_id, attempt),
    UNIQUE(incident_id, id),
    UNIQUE(incident_id, id, attempt)
);
CREATE TABLE attempts (
    id TEXT PRIMARY KEY,
    incident_id TEXT NOT NULL REFERENCES incidents,
    candidate_id TEXT NOT NULL UNIQUE,
    number INTEGER NOT NULL CHECK(number BETWEEN 1 AND 2),
    status TEXT NOT NULL
        CHECK(status IN ('RUNNING', 'PASSED', 'FAILED', 'INTERRUPTED')),
    started_at TEXT NOT NULL,
    finished_at TEXT,
    UNIQUE(incident_id, number),
    FOREIGN KEY(incident_id, candidate_id, number)
        REFERENCES candidates(incident_id,id,attempt)
);
CREATE TABLE validations (
    id TEXT PRIMARY KEY,
    candidate_id TEXT NOT NULL UNIQUE REFERENCES attempts(candidate_id),
    passed INTEGER NOT NULL CHECK(passed IN (0,1)),
    test_bundle_sha256 TEXT CHECK(
        test_bundle_sha256 IS NULL OR length(test_bundle_sha256) = 64
    ),
    receipt_sha256 TEXT NOT NULL CHECK(length(receipt_sha256) = 64),
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE approvals (
    id TEXT PRIMARY KEY,
    incident_id TEXT NOT NULL UNIQUE REFERENCES incidents,
    candidate_id TEXT NOT NULL REFERENCES validations(candidate_id),
    candidate_sha256 TEXT NOT NULL CHECK(length(candidate_sha256) = 64),
    receipt_sha256 TEXT NOT NULL CHECK(length(receipt_sha256) = 64),
    decision TEXT NOT NULL CHECK(decision IN ('approve','reject')),
    actor_label TEXT NOT NULL,
    incident_version INTEGER NOT NULL CHECK(incident_version > 1),
    created_at TEXT NOT NULL,
    FOREIGN KEY(incident_id,candidate_id) REFERENCES candidates(incident_id,id)
);
CREATE TABLE events (
    id TEXT PRIMARY KEY,
    incident_id TEXT NOT NULL REFERENCES incidents,
    sequence INTEGER NOT NULL CHECK(sequence >= 1),
    event_type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(incident_id, sequence)
);
CREATE TABLE mutations (
    id TEXT PRIMARY KEY,
    incident_id TEXT NOT NULL REFERENCES incidents,
    candidate_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('apply','rollback')),
    status TEXT NOT NULL CHECK(status IN ('PENDING','COMPLETED','ABORTED','CONFLICT')),
    original_snapshot BLOB NOT NULL
        CHECK(typeof(original_snapshot) = 'blob'
              AND length(original_snapshot) BETWEEN 1 AND 1048576),
    before_sha256 TEXT NOT NULL CHECK(length(before_sha256) = 64),
    after_sha256 TEXT NOT NULL CHECK(length(after_sha256) = 64),
    incident_version INTEGER NOT NULL CHECK(incident_version >= 1),
    created_at TEXT NOT NULL,
    finished_at TEXT,
    CHECK(before_sha256 <> after_sha256),
    FOREIGN KEY(incident_id,candidate_id) REFERENCES candidates(incident_id,id)
);
CREATE UNIQUE INDEX one_pending_mutation ON mutations(status) WHERE status = 'PENDING';
CREATE UNIQUE INDEX one_completed_mutation_kind ON mutations(incident_id,kind)
    WHERE status = 'COMPLETED';
"""


def uid() -> str:
    return str(uuid4())


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def json_text(data: object) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)


def bounded_json(data: object, limit: int = MAX_RECORD_BYTES) -> str:
    try:
        payload = json_text(data)
        if len(payload.encode()) <= limit:
            return payload
    except (TypeError, ValueError, RecursionError):
        raise EvidenceLimit("incident evidence is malformed") from None
    raise EvidenceLimit("incident evidence exceeds its byte limit")


class Store:
    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace
        with self.transaction() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                for sql in _SCHEMA.split(";"):
                    if sql.strip():
                        db.execute(sql)
                db.execute("PRAGMA user_version = 1")
            elif version != SCHEMA_VERSION:
                raise IncidentError(
                    f"unsupported incident database schema version {version}"
                )
            db.execute(
                "CREATE INDEX IF NOT EXISTS incident_listing "
                "ON incidents(created_at DESC,id DESC)"
            )
            db.execute(
                "CREATE INDEX IF NOT EXISTS mutation_listing "
                "ON mutations(incident_id,created_at DESC,id DESC)"
            )
            db.execute(
                "CREATE INDEX IF NOT EXISTS evidence_lookup "
                "ON events(incident_id,event_type,sequence)"
            )

    @contextmanager
    def transaction(self, *, write: bool = True) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(
            database_path(self.workspace), timeout=5, isolation_level=None
        )
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("PRAGMA synchronous = FULL")
            db.execute("PRAGMA fullfsync = ON")
            db.execute("PRAGMA trusted_schema = OFF")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()


def incident(db: sqlite3.Connection, incident_id: str) -> sqlite3.Row:
    row = db.execute("SELECT * FROM incidents WHERE id = ?", (incident_id,)).fetchone()
    if row is None:
        raise UnknownIncident("incident not found")
    return row


def event(
    db: sqlite3.Connection, incident_id: str, kind: str, **payload: object
) -> None:
    db.execute(
        """INSERT INTO events
           SELECT ?, ?, coalesce(max(sequence), 0) + 1, ?, ?, ?
           FROM events WHERE incident_id = ?""",
        (uid(), incident_id, kind, bounded_json(payload), utc_now(), incident_id),
    )


def transition(
    db: sqlite3.Connection,
    row: sqlite3.Row,
    target: State,
    kind: str,
    **payload: object,
) -> None:
    if target not in TRANSITIONS.get(State(row["state"]), set()):
        raise IncidentError(f"illegal transition from {row['state']} to {target}")
    changed = db.execute(
        """UPDATE incidents SET state = ?, version = version + 1, updated_at = ?
           WHERE id = ? AND state = ? AND version = ?""",
        (target.value, utc_now(), row["id"], row["state"], row["version"]),
    ).rowcount
    if changed != 1:
        raise IncidentError("incident version changed")
    event(
        db,
        row["id"],
        kind,
        previous_state=row["state"],
        state=target.value,
        version=row["version"] + 1,
        **payload,
    )
