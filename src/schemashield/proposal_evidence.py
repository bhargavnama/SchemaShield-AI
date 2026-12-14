"""Bounded proposal provenance stored with the incident's outcome event."""

import json
import sqlite3
from time import perf_counter
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from schemashield._evidence_json import load_evidence
from schemashield.incident_state import IncidentError
from schemashield.local_model import (
    MODEL,
    InferenceOutcome,
    ModelRun,
    OllamaRepairProvider,
)
from schemashield.repair import (
    DeterministicRepairProvider,
    Proposal,
    RepairContext,
    RepairProvider,
)

Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Identity = Annotated[str, Field(pattern=r"^[0-9a-f-]{36}$")]
Reason = Literal[
    "no_action",
    "ineligible",
    "provider_declined",
    "provider_rejected",
    "inference_binding_failed",
    "policy_rejected",
    "runtime_unavailable",
    "model_missing",
    "manifest_mismatch",
    "timeout",
    "malformed",
    "response_model_mismatch",
    "unsafe",
    "unavailable",
]
_MODEL_REASONS = {
    "runtime_unavailable",
    "model_missing",
    "manifest_mismatch",
    "timeout",
    "malformed",
    "response_model_mismatch",
    "unsafe",
    "unavailable",
}


class ProposalEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    schema_version: Literal[1]
    incident_id: Identity
    attempt: int = Field(ge=1, le=2)
    provider: Literal["deterministic", "ollama", "other", "not_invoked"]
    outcome: Literal["proposed", "abstained", "provider_failed", "policy_rejected"]
    reason: Reason | None = None
    duration_ms: int | None = Field(default=None, ge=0, le=2**31 - 1)
    configured_model: Literal[MODEL] | None = None
    reported_model: Literal[MODEL] | None = None
    response_model: Literal[MODEL] | None = None
    model_digest: Digest | None = None
    runtime: str | None = Field(
        default=None,
        max_length=32,
        pattern=r"^[0-9]+[.][0-9]+[.][0-9]+(?:[-+.][a-zA-Z0-9.-]+)?$",
    )
    inference_outcome: InferenceOutcome | None = None
    generation_requested: bool = False
    generated_tokens: int | None = Field(default=None, ge=0, le=96)
    prompt_tokens: int | None = Field(default=None, ge=0, le=2048)
    candidate_id: Identity | None = None
    candidate_sha256: Digest | None = None


def invoke_provider(
    provider: RepairProvider,
    context: RepairContext,
    incident_id: str,
    attempt: int,
) -> tuple[Proposal | None, ProposalEvidence]:
    runs: list[ModelRun] = []
    start = perf_counter()
    reason = None
    proposal = None
    if isinstance(provider, OllamaRepairProvider):
        identity = "ollama"
    elif type(provider) is DeterministicRepairProvider:
        identity = "deterministic"
    else:
        identity = "other"
    try:
        if isinstance(provider, OllamaRepairProvider):
            proposal = provider.propose(context, attempt, record=runs.append)
        else:
            proposal = provider.propose(context, attempt)
    except Exception:
        reason = "provider_rejected"
    run = runs[0] if runs else None
    if run and run.reason in _MODEL_REASONS:
        reason = run.reason
    if (
        identity == "ollama"
        and proposal is not None
        and (
            run is None
            or run.status != "proposed"
            or run.attempt != attempt
            or run.candidate_sha256 != proposal.candidate_sha256
        )
    ):
        proposal = None
        reason = "inference_binding_failed"
    return proposal, ProposalEvidence(
        schema_version=1,
        incident_id=incident_id,
        attempt=attempt,
        provider=identity,
        outcome="proposed"
        if proposal is not None
        else "provider_failed"
        if reason
        else "abstained",
        reason=reason or ("provider_declined" if proposal is None else None),
        duration_ms=run.duration_ms if run else round((perf_counter() - start) * 1000),
        configured_model=MODEL if identity == "ollama" else None,
        reported_model=run.reported_model if run else None,
        response_model=run.response_model if run else None,
        model_digest=run.model_digest if run else None,
        runtime=run.runtime if run else None,
        inference_outcome=run.status if run else None,
        generation_requested=run.generation_requested if run else False,
        generated_tokens=run.generated_tokens if run else None,
        prompt_tokens=run.prompt_tokens if run else None,
    )


def recorded_proposals(
    db: sqlite3.Connection, incident_id: str, *, for_transition: bool = False
) -> dict[int, ProposalEvidence]:
    records = {}
    decode = load_evidence if for_transition else json.loads
    for row in db.execute(
        """SELECT event_type, payload_json FROM events WHERE incident_id = ?
           AND event_type IN ('PROPOSED', 'NO_ACTION', 'NEEDS_REVIEW',
                              'RETRY_PROPOSED', 'VALIDATION_FAILED')
           ORDER BY sequence""",
        (incident_id,),
    ):
        try:
            payload = decode(row["payload_json"])
            if not isinstance(payload, dict):
                raise ValueError("expected an audit object")
            if "proposal_provenance" not in payload:
                continue  # Historical audit events lack provider evidence.
            record = ProposalEvidence.model_validate(payload["proposal_provenance"])
        except (ValueError, RecursionError) as exc:
            raise IncidentError("invalid proposal provenance") from exc
        kind = row["event_type"]
        retry = kind in {"RETRY_PROPOSED", "VALIDATION_FAILED"}
        attempt = 2 if retry else 1
        prefix = "next_" if retry else ""
        proposed = kind in {"PROPOSED", "RETRY_PROPOSED"}
        if (
            record.incident_id != incident_id
            or record.attempt != attempt
            or attempt in records
            or (record.outcome == "proposed") != proposed
            or (retry and payload.get("attempt") != 1)
            or (record.candidate_id, record.candidate_sha256)
            != (
                (
                    payload.get(prefix + "candidate_id"),
                    payload.get(prefix + "candidate_sha256"),
                )
                if proposed
                else (None, None)
            )
        ):
            raise IncidentError("proposal provenance does not match its audit event")
        records[attempt] = record
    return records


def candidate_provenance(
    record: ProposalEvidence | None, candidate: sqlite3.Row
) -> ProposalEvidence | None:
    if record is not None and (
        record.incident_id,
        record.attempt,
        record.candidate_id,
        record.candidate_sha256,
        record.outcome,
    ) != (
        candidate["incident_id"],
        candidate["attempt"],
        candidate["id"],
        candidate["candidate_sha256"],
        "proposed",
    ):
        raise IncidentError("proposal provenance does not match the candidate")
    return record
