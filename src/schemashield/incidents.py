"""Durable incident workflow with an explicit approval and apply boundary."""

import json
import logging
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import asdict, replace
from hashlib import sha256
from pathlib import Path
from typing import Literal

from schemashield._validation_bundle import bundle_sha256
from schemashield.contracts import ContractError, load_contract
from schemashield.diagnostics import Diagnostic, diagnose
from schemashield.incident_evidence import (
    analysis_binding,
    approval_logged,
    candidate_for,
    candidate_view,
    proposal_from,
    require_analysis_binding,
    save_analysis,
    save_candidate,
    save_validation,
    validation_receipt,
)
from schemashield.incident_state import (
    EvidenceLimit,
    IncidentError,
    InvalidCursor,
    IsolationUnavailable,
    State,
    UnknownIncident,
)
from schemashield.mutation_journal import begin_mutation, execute_replacement, reconcile
from schemashield.policy import PolicyRejected, VerifiedCandidate, verify_candidate
from schemashield.proposal_evidence import (
    ProposalEvidence,
    candidate_provenance,
    invoke_provider,
    recorded_proposals,
)
from schemashield.repair import (
    DeterministicRepairProvider,
    RepairContext,
    RepairProvider,
    RepairRejected,
    prepare_repair,
    read_adapter,
    read_hint_bytes,
)
from schemashield.scenarios import SCENARIOS, Scenario
from schemashield.storage import (
    Store,
    bounded_json,
    event,
    incident,
    transition,
    uid,
    utc_now,
)
from schemashield.validation import (
    DockerRunner,
    ValidationResult,
    candidate_test_failed,
    passing_evidence,
)
from schemashield.workflow import MAX_ATTEMPTS, ValidationRunner
from schemashield.workspace import WorkspaceBusy, workspace_lock

_SCENARIOS = {scenario.id: scenario for scenario in SCENARIOS}
_LOG = logging.getLogger(__name__)
_MUTATION_VIEW = """
    id, candidate_id, kind, status, before_sha256, after_sha256,
    incident_version, created_at, finished_at
"""


def _require(row: sqlite3.Row, state: State, version: int | None = None) -> None:
    if version is not None and row["version"] != version:
        raise IncidentError("stale incident version")
    if row["state"] != state:
        raise IncidentError(
            f"operation requires {state}, current state is {row['state']}"
        )


class Incidents:
    def __init__(
        self,
        workspace: Path,
        *,
        runner: ValidationRunner | None = None,
        provider: RepairProvider | None = None,
    ) -> None:
        self.workspace = workspace
        self.runner = runner if runner is not None else DockerRunner()
        self.provider = (
            provider if provider is not None else DeterministicRepairProvider()
        )
        self.store = Store(workspace)
        with suppress(WorkspaceBusy), workspace_lock(workspace):
            self._recover()

    def _recover(self) -> None:
        cleanup = (
            self.runner.recover(self.workspace)
            if isinstance(self.runner, DockerRunner)
            else None
        )
        with self.store.transaction() as db:
            for row in db.execute(
                "SELECT * FROM incidents WHERE state = 'VALIDATING'"
            ).fetchall():
                db.execute(
                    """UPDATE attempts SET status = 'INTERRUPTED', finished_at = ?
                       WHERE incident_id = ? AND status = 'RUNNING'""",
                    (utc_now(), row["id"]),
                )
                transition(
                    db,
                    row,
                    State.FAILED,
                    "VALIDATION_INTERRUPTED",
                    attempt=row["attempts"],
                    reason="validation interrupted. Start a new incident.",
                    **(
                        {"resource_recovery": asdict(cleanup)}
                        if cleanup is not None
                        else {}
                    ),
                )
            pending = db.execute(
                "SELECT id FROM mutations WHERE status = 'PENDING'"
            ).fetchall()
        for item in pending:
            reconcile(self.store, item["id"], recovered=True)

    @contextmanager
    def _command(self) -> Iterator[None]:
        with workspace_lock(self.workspace):
            self._recover()
            yield

    def create(self, scenario_id: str) -> dict:
        scenario = _SCENARIOS.get(scenario_id)
        if scenario is None:
            raise UnknownIncident("scenario not found")
        with self._command():
            try:
                old, target = (
                    load_contract(Path(path), workspace=self.workspace)
                    for path in (scenario.old_contract, scenario.new_contract)
                )
            except ContractError as exc:
                raise IncidentError(
                    "registered contracts cannot be read safely"
                ) from exc
            identity, now = uid(), utc_now()
            with self.store.transaction() as db:
                for contract in (old, target):
                    if len(contract.api_version.encode()) > 256:
                        raise EvidenceLimit("contract version exceeds its byte limit")
                    db.execute(
                        "INSERT OR IGNORE INTO contract_versions VALUES (?, ?, ?)",
                        (
                            contract.sha256,
                            contract.api_version,
                            contract.openapi_version,
                        ),
                    )
                db.execute(
                    """INSERT INTO incidents
                       (id, scenario_id, old_sha256, target_sha256,
                        state, created_at, updated_at)
                       VALUES (?, ?, ?, ?, 'DETECTED', ?, ?)""",
                    (identity, scenario_id, old.sha256, target.sha256, now, now),
                )
                event(
                    db,
                    identity,
                    "DETECTED",
                    state=State.DETECTED,
                    version=1,
                    old_sha256=old.sha256,
                    target_sha256=target.sha256,
                )
        _LOG.info("incident %s created", identity)
        return self.detail(identity)

    def list_incidents(
        self, *, limit: int = 25, after: str | None = None
    ) -> list[dict]:
        with self.store.transaction(write=False) as db:
            cursor = db.execute(
                "SELECT created_at,id FROM incidents WHERE id = ?", (after,)
            ).fetchone()
            if after is not None and cursor is None:
                raise InvalidCursor("incident cursor does not identify a record")
            where = "WHERE (created_at,id) < (?,?)" if cursor else ""
            return [
                dict(row)
                for row in db.execute(
                    f"SELECT * FROM incidents {where} "
                    "ORDER BY created_at DESC,id DESC LIMIT ?",
                    (*cursor, limit) if cursor else (limit,),
                )
            ]

    def detail(self, incident_id: str) -> dict:
        with self.store.transaction(write=False) as db:
            row = incident(db, incident_id)
            result = dict(row)
            result["completed_stages"] = [
                item["event_type"]
                for item in db.execute(
                    """SELECT event_type FROM events
                       WHERE incident_id = ? AND event_type IN (
                         'DETECTED', 'ANALYZED', 'PROPOSED', 'VALIDATED',
                         'APPROVED', 'APPLIED', 'ROLLED_BACK'
                       )
                       GROUP BY event_type ORDER BY min(sequence)""",
                    (incident_id,),
                )
            ]
            for key, digest in (
                ("old_contract", row["old_sha256"]),
                ("target_contract", row["target_sha256"]),
            ):
                result[key] = dict(
                    db.execute(
                        "SELECT * FROM contract_versions WHERE sha256 = ?", (digest,)
                    ).fetchone()
                )
            result["changes"] = [
                json.loads(item[0])
                for item in db.execute(
                    """SELECT evidence_json FROM changes
                       WHERE incident_id = ? ORDER BY ordinal""",
                    (incident_id,),
                )
            ]
            result["impacts"] = [
                json.loads(item[0])
                for item in db.execute(
                    """SELECT i.evidence_json FROM impacts i
                       JOIN changes c ON c.id = i.change_id
                       WHERE c.incident_id = ? ORDER BY i.ordinal""",
                    (incident_id,),
                )
            ]
            records = recorded_proposals(db, incident_id)
            result["proposal_provenance"] = [
                evidence.model_dump() for evidence in records.values()
            ]
            result["candidates"] = []
            for item in db.execute(
                "SELECT * FROM candidates WHERE incident_id = ? ORDER BY attempt",
                (incident_id,),
            ):
                evidence = candidate_provenance(records.get(item["attempt"]), item)
                result["candidates"].append(
                    {
                        **candidate_view(db, item),
                        "provenance": evidence.model_dump() if evidence else None,
                    }
                )
            result["repair_attempts"] = [
                dict(item)
                for item in db.execute(
                    "SELECT * FROM attempts WHERE incident_id = ? ORDER BY number",
                    (incident_id,),
                )
            ]
            decision = db.execute(
                "SELECT * FROM approvals WHERE incident_id = ?", (incident_id,)
            ).fetchone()
            result["approval"] = dict(decision) if decision is not None else None
            completed = db.execute(
                f"SELECT {_MUTATION_VIEW} FROM mutations "
                "WHERE incident_id = ? AND status = 'COMPLETED'",
                (incident_id,),
            )
            recent = db.execute(
                f"SELECT {_MUTATION_VIEW} FROM mutations "
                "WHERE incident_id = ? AND status <> 'COMPLETED' "
                "ORDER BY created_at DESC,id DESC LIMIT 25",
                (incident_id,),
            )
            result["mutations"] = sorted(
                (dict(item) for item in (*completed, *recent)),
                key=lambda item: (item["created_at"], item["id"]),
            )
            return result

    def mutations(
        self, incident_id: str, *, limit: int, after: str | None = None
    ) -> list[dict]:
        with self.store.transaction(write=False) as db:
            incident(db, incident_id)
            cursor = db.execute(
                "SELECT created_at,id FROM mutations WHERE incident_id = ? AND id = ?",
                (incident_id, after),
            ).fetchone()
            if after is not None and cursor is None:
                raise InvalidCursor("mutation cursor does not identify a record")
            where = "AND (created_at,id) < (?,?)" if cursor else ""
            return [
                dict(row)
                for row in db.execute(
                    f"SELECT {_MUTATION_VIEW} FROM mutations WHERE incident_id = ? "
                    f"{where} ORDER BY created_at DESC,id DESC LIMIT ?",
                    (incident_id, *cursor, limit) if cursor else (incident_id, limit),
                )
            ]

    def events(
        self,
        incident_id: str,
        *,
        limit: int = 20,
        after: int | None = None,
        newest_first: bool = False,
    ) -> list[dict]:
        with self.store.transaction(write=False) as db:
            incident(db, incident_id)
            output = []
            order, comparison = ("DESC", "<") if newest_first else ("ASC", ">")
            where = f"AND sequence {comparison} ?" if after is not None else ""
            for item in db.execute(
                f"SELECT * FROM events WHERE incident_id = ? {where} "
                f"ORDER BY sequence {order} LIMIT ?",
                (incident_id, after, limit)
                if after is not None
                else (incident_id, limit),
            ):
                data = dict(item)
                data["payload"] = json.loads(data.pop("payload_json"))
                output.append(data)
            return output

    def _diagnostic(self, row: sqlite3.Row) -> tuple[Scenario, Diagnostic]:
        scenario = _SCENARIOS[row["scenario_id"]]
        try:
            result = diagnose(self.workspace, scenario)
        except ContractError as exc:
            raise IncidentError("registered contracts cannot be read safely") from exc
        if (result.old.sha256, result.target.sha256) != (
            row["old_sha256"],
            row["target_sha256"],
        ):
            raise IncidentError(
                "incident contract hashes are stale; reanalyze in a new incident"
            )
        return scenario, result

    def _hint_hash(self) -> str | None:
        try:
            return sha256(read_hint_bytes(self.workspace)).hexdigest()
        except (OSError, ValueError):
            return None

    def _checked_analysis(
        self, db: sqlite3.Connection, row: sqlite3.Row
    ) -> tuple[Scenario, Diagnostic, str | None]:
        scenario, diagnostic = self._diagnostic(row)
        hint_hash = self._hint_hash()
        require_analysis_binding(db, row["id"], analysis_binding(diagnostic, hint_hash))
        return scenario, diagnostic, hint_hash

    def _prepare(
        self, scenario: Scenario, diagnostic: Diagnostic, hint_hash: str | None
    ) -> RepairContext:
        context = prepare_repair(self.workspace, scenario, diagnostic)
        if context.hint_sha256 != hint_hash:
            raise IncidentError("migration hint changed; reanalyze in a new incident")
        return context

    def analyze(self, incident_id: str, version: int | None = None) -> dict:
        with self._command(), self.store.transaction() as db:
            row = incident(db, incident_id)
            _require(row, State.DETECTED, version)
            _, diagnostic = self._diagnostic(row)
            binding = analysis_binding(diagnostic, self._hint_hash())
            save_analysis(db, incident_id, diagnostic)
            transition(
                db,
                row,
                State.ANALYZED,
                "ANALYZED",
                changes=len(diagnostic.changes),
                impacts=len(diagnostic.impacts),
                **binding,
            )
        return self.detail(incident_id)

    def _plan(
        self,
        db: sqlite3.Connection,
        incident_id: str,
        scenario: Scenario,
        diagnostic: Diagnostic,
        hint_hash: str | None,
        number: int,
    ) -> ProposalEvidence:
        try:
            context = self._prepare(scenario, diagnostic, hint_hash)
        except RepairRejected:
            return ProposalEvidence(
                schema_version=1,
                incident_id=incident_id,
                attempt=number,
                provider="not_invoked",
                outcome="abstained",
                reason="ineligible",
            )
        proposal, evidence = invoke_provider(
            self.provider, context, incident_id, number
        )
        if proposal is None:
            return evidence
        try:
            candidate = verify_candidate(self.workspace, context, proposal)
        except PolicyRejected:
            return evidence.model_copy(
                update={
                    "outcome": "policy_rejected",
                    "reason": "policy_rejected",
                }
            )
        return evidence.model_copy(
            update={
                "candidate_id": save_candidate(
                    db, incident_id, number, candidate, context.hint_sha256
                ),
                "candidate_sha256": candidate.proposal.candidate_sha256,
            }
        )

    def propose(self, incident_id: str, version: int | None = None) -> dict:
        with self._command(), self.store.transaction() as db:
            row = incident(db, incident_id)
            _require(row, State.ANALYZED, version)
            scenario, diagnostic, hint_hash = self._checked_analysis(db, row)
            if all(
                change.classification == "compatible" for change in diagnostic.changes
            ):
                evidence = ProposalEvidence(
                    schema_version=1,
                    incident_id=incident_id,
                    attempt=1,
                    provider="not_invoked",
                    outcome="abstained",
                    reason="no_action",
                )
                transition(
                    db,
                    row,
                    State.NO_ACTION,
                    "NO_ACTION",
                    proposal_provenance=evidence.model_dump(),
                )
            else:
                evidence = self._plan(
                    db, incident_id, scenario, diagnostic, hint_hash, 1
                )
                if evidence.candidate_id is None:
                    transition(
                        db,
                        row,
                        State.NEEDS_REVIEW,
                        "NEEDS_REVIEW",
                        reason=evidence.reason,
                        proposal_provenance=evidence.model_dump(),
                    )
                else:
                    transition(
                        db,
                        row,
                        State.PROPOSED,
                        "PROPOSED",
                        candidate_id=evidence.candidate_id,
                        candidate_sha256=evidence.candidate_sha256,
                        attempt=1,
                        proposal_provenance=evidence.model_dump(),
                    )
        return self.detail(incident_id)

    def _policy(
        self, db: sqlite3.Connection, row: sqlite3.Row, candidate: sqlite3.Row
    ) -> VerifiedCandidate:
        candidate_provenance(
            recorded_proposals(db, row["id"], for_transition=True).get(
                candidate["attempt"]
            ),
            candidate,
        )
        scenario, diagnostic, hint_hash = self._checked_analysis(db, row)
        try:
            context = self._prepare(scenario, diagnostic, hint_hash)
            verified = verify_candidate(
                self.workspace, context, proposal_from(candidate)
            )
        except (RepairRejected, PolicyRejected) as exc:
            raise IncidentError(str(exc)) from exc
        if (context.hint_sha256, verified.diff, verified.changed_lines) != (
            candidate["hint_sha256"],
            candidate["diff"],
            candidate["changed_lines"],
        ):
            raise IncidentError(
                "candidate diff, line budget, or migration hint changed"
            )
        return verified

    def validate(self, incident_id: str, version: int | None = None) -> dict:
        with self._command():
            with self.store.transaction() as db:
                row = incident(db, incident_id)
                _require(row, State.PROPOSED, version)
                number = row["attempts"] + 1
                if number > MAX_ATTEMPTS:
                    raise IncidentError("validation attempt limit reached")
                candidate = candidate_for(db, row, number)
                try:
                    verified = self._policy(db, row, candidate)
                    bundle = bundle_sha256(self.workspace)
                except (IncidentError, OSError, ValueError) as exc:
                    refused = (
                        str(exc)
                        if isinstance(exc, IncidentError)
                        else "trusted validation inputs cannot be read safely"
                    )
                    transition(
                        db, row, State.FAILED, "VALIDATION_REFUSED", reason=refused
                    )
                else:
                    refused = None
                    db.execute(
                        "UPDATE incidents SET attempts = ? WHERE id = ?",
                        (number, incident_id),
                    )
                    db.execute(
                        "INSERT INTO attempts VALUES (?, ?, ?, ?, 'RUNNING', ?, NULL)",
                        (uid(), incident_id, candidate["id"], number, utc_now()),
                    )
                    transition(
                        db,
                        row,
                        State.VALIDATING,
                        "VALIDATING",
                        attempt=number,
                        candidate_id=candidate["id"],
                        test_bundle_sha256=bundle,
                    )
            if refused is not None:
                raise IncidentError(refused)
            try:
                result = self.runner.validate(self.workspace, verified)
            except Exception:
                result = ValidationResult(
                    "unavailable",
                    candidate["candidate_sha256"],
                    detail="validation runner failed",
                )
            self._finish_validation(incident_id, candidate, number, bundle, result)
            if result.status in {"unavailable", "isolation_error", "cleanup_failed"}:
                raise IsolationUnavailable(
                    "isolated validation unavailable. Inspect the incident."
                )
        return self.detail(incident_id)

    def _finish_validation(
        self,
        incident_id: str,
        candidate: sqlite3.Row,
        number: int,
        bundle: str,
        result: ValidationResult,
    ) -> None:
        with self.store.transaction() as db:
            row = incident(db, incident_id)
            _require(row, State.VALIDATING)
            identity = candidate["candidate_sha256"]
            result = replace(
                result, incident_id=incident_id, candidate_id=candidate["id"]
            )
            try:
                bounded_json(asdict(result))
            except EvidenceLimit as exc:
                result = ValidationResult(
                    "integrity_error",
                    identity,
                    receipt_schema_version=2,
                    incident_id=incident_id,
                    candidate_id=candidate["id"],
                    detail=str(exc),
                )
            passed = result.fixture == "primary" and passing_evidence(
                result, identity, bundle
            )
            test_failure = result.fixture == "primary" and candidate_test_failed(
                result, identity, bundle
            )
            if result.status in {"passed", "tests_failed"} and not (
                passed or test_failure
            ):
                result = replace(
                    result,
                    status="integrity_error",
                    log="",
                    tests=(),
                    isolation=None,
                    detail="validation receipt did not confirm the required evidence",
                )
            digest = save_validation(db, candidate["id"], result, passed=passed)
            db.execute(
                "UPDATE attempts SET status = ?, finished_at = ? "
                "WHERE candidate_id = ?",
                ("PASSED" if passed else "FAILED", utc_now(), candidate["id"]),
            )
            facts = {
                "candidate_id": candidate["id"],
                "candidate_sha256": identity,
                "receipt_sha256": digest,
                "receipt_schema_version": result.receipt_schema_version,
                "image_id": result.image_id,
                "image_platform": result.image_platform,
                "fixture": result.fixture,
                "resource_attempt_id": result.resource_attempt_id,
                "attempt": number,
                "result": result.status,
            }
            if passed:
                transition(db, row, State.AWAITING_APPROVAL, "VALIDATED", **facts)
                return
            if number < MAX_ATTEMPTS and test_failure:
                try:
                    scenario, diagnostic, hint_hash = self._checked_analysis(db, row)
                    evidence = self._plan(
                        db, incident_id, scenario, diagnostic, hint_hash, number + 1
                    )
                except IncidentError:
                    evidence = ProposalEvidence(
                        schema_version=1,
                        incident_id=incident_id,
                        attempt=number + 1,
                        provider="not_invoked",
                        outcome="abstained",
                        reason="ineligible",
                    )
                facts["proposal_provenance"] = evidence.model_dump()
                if evidence.candidate_id is not None:
                    transition(
                        db,
                        row,
                        State.PROPOSED,
                        "RETRY_PROPOSED",
                        next_candidate_id=evidence.candidate_id,
                        next_candidate_sha256=evidence.candidate_sha256,
                        **facts,
                    )
                    return
                facts["reason"] = evidence.reason
            transition(db, row, State.FAILED, "VALIDATION_FAILED", **facts)

    def decide(
        self,
        incident_id: str,
        version: int,
        candidate_hash: str,
        decision: Literal["approve", "reject"],
    ) -> dict:
        if decision not in {"approve", "reject"}:
            raise IncidentError("unsupported approval decision")
        with self._command(), self.store.transaction() as db:
            row = incident(db, incident_id)
            _require(row, State.AWAITING_APPROVAL, version)
            candidate = candidate_for(db, row, row["attempts"])
            if candidate["candidate_sha256"] != candidate_hash:
                raise IncidentError("candidate hash mismatch")
            if db.execute(
                "SELECT 1 FROM approvals WHERE incident_id = ?", (incident_id,)
            ).fetchone():
                raise IncidentError("candidate already has an explicit decision")
            self._policy(db, row, candidate)
            proof = validation_receipt(db, self.workspace, candidate)
            approval_id = uid()
            db.execute(
                "INSERT INTO approvals VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    approval_id,
                    incident_id,
                    candidate["id"],
                    candidate_hash,
                    proof["receipt_sha256"],
                    decision,
                    "local-operator",
                    row["version"] + 1,
                    utc_now(),
                ),
            )
            approve = decision == "approve"
            transition(
                db,
                row,
                State.AWAITING_APPROVAL if approve else State.REJECTED,
                "APPROVED" if approve else "REJECTED",
                approval_id=approval_id,
                candidate_sha256=candidate_hash,
                receipt_sha256=proof["receipt_sha256"],
                actor_label="local-operator",
            )
        return self.detail(incident_id)

    def _approval(
        self,
        db: sqlite3.Connection,
        row: sqlite3.Row,
        version: int,
        candidate_hash: str,
    ) -> tuple[sqlite3.Row, sqlite3.Row]:
        _require(row, State.AWAITING_APPROVAL, version)
        candidate = candidate_for(db, row, row["attempts"])
        approval = db.execute(
            "SELECT * FROM approvals WHERE incident_id = ?", (row["id"],)
        ).fetchone()
        if (
            approval is None
            or approval["decision"] != "approve"
            or approval["incident_version"] != version
            or approval["candidate_id"] != candidate["id"]
            or candidate_hash != approval["candidate_sha256"]
            or candidate_hash != candidate["candidate_sha256"]
        ):
            raise IncidentError("matching explicit candidate approval is required")
        if not approval_logged(db, approval):
            raise IncidentError(
                "explicit approval audit evidence is missing or invalid"
            )
        return candidate, approval

    def _validate_approval(
        self,
        db: sqlite3.Connection,
        row: sqlite3.Row,
        candidate: sqlite3.Row,
        approval: sqlite3.Row,
    ) -> VerifiedCandidate:
        verified = self._policy(db, row, candidate)
        proof = validation_receipt(db, self.workspace, candidate)
        if approval["receipt_sha256"] != proof["receipt_sha256"]:
            raise IncidentError("approved validation receipt changed")
        return verified

    def apply(self, incident_id: str, version: int, candidate_hash: str) -> dict:
        with self._command():
            with self.store.transaction() as db:
                row = incident(db, incident_id)
                candidate, approval = self._approval(db, row, version, candidate_hash)
                if db.execute(
                    "SELECT 1 FROM incidents WHERE state = 'APPLIED'"
                ).fetchone():
                    raise IncidentError("an incident already owns the applied adapter")
                try:
                    verified = self._validate_approval(db, row, candidate, approval)
                    original = read_adapter(self.workspace)
                    before = sha256(original).hexdigest()
                    if before != candidate["source_sha256"]:
                        raise IncidentError("source changed before applying")
                except (IncidentError, OSError, ValueError) as exc:
                    refused = (
                        str(exc)
                        if isinstance(exc, IncidentError)
                        else "trusted application inputs cannot be read safely"
                    )
                    transition(db, row, State.STALE, "APPLY_REFUSED", reason=refused)
                else:
                    refused = None
                    intent = begin_mutation(
                        db,
                        row,
                        candidate["id"],
                        "apply",
                        original,
                        before,
                        candidate_hash,
                    )
            if refused is not None:
                raise IncidentError(refused)

            def recheck() -> None:
                with self.store.transaction(write=False) as db:
                    current = incident(db, incident_id)
                    candidate_now, approval_now = self._approval(
                        db, current, version, candidate_hash
                    )
                    self._validate_approval(db, current, candidate_now, approval_now)

            execute_replacement(
                self.store,
                intent,
                before,
                verified.proposal.content,
                recheck=recheck,
            )
        _LOG.info("incident %s applied candidate %s", incident_id, candidate_hash)
        return self.detail(incident_id)

    def rollback(self, incident_id: str, version: int) -> dict:
        with self._command():
            with self.store.transaction() as db:
                row = incident(db, incident_id)
                _require(row, State.APPLIED, version)
                candidate = candidate_for(db, row, row["attempts"])
                applied = db.execute(
                    """SELECT * FROM mutations WHERE incident_id = ?
                       AND candidate_id = ? AND kind = 'apply'
                       AND status = 'COMPLETED'""",
                    (incident_id, candidate["id"]),
                ).fetchone()
                current = None
                with suppress(OSError, ValueError):
                    current = sha256(read_adapter(self.workspace)).hexdigest()
                if (
                    applied is None
                    or current != applied["after_sha256"]
                    or current != candidate["candidate_sha256"]
                    or sha256(applied["original_snapshot"]).hexdigest()
                    != applied["before_sha256"]
                    or applied["before_sha256"] != candidate["source_sha256"]
                ):
                    refused = True
                    event(
                        db,
                        incident_id,
                        "ROLLBACK_REFUSED",
                        reason="applied file or snapshot changed",
                    )
                else:
                    refused = False
                    original = applied["original_snapshot"]
                    intent = begin_mutation(
                        db,
                        row,
                        candidate["id"],
                        "rollback",
                        original,
                        applied["after_sha256"],
                        applied["before_sha256"],
                    )
            if refused:
                raise IncidentError(
                    "rollback conflicts with the current file or snapshot"
                )
            execute_replacement(
                self.store, intent, candidate["candidate_sha256"], original
            )
        _LOG.info("incident %s rolled back", incident_id)
        return self.detail(incident_id)
