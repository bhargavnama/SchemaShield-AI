"""Typed local incident requests and evidence responses."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from schemashield.comparison import Change
from schemashield.impact import Impact
from schemashield.incident_state import State
from schemashield.proposal_evidence import ProposalEvidence
from schemashield.repair import LiteralEdit
from schemashield.validation import ValidationResult

Hash = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class CreateIncident(Input):
    scenario_id: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9-]+$")


class Version(Input):
    expected_version: int = Field(ge=1, le=2**63 - 1)


class CandidateVersion(Version):
    candidate_hash: Hash


class Decision(CandidateVersion):
    decision: Literal["approve", "reject"]


class Session(BaseModel):
    csrf_token: str


class ContractVersion(BaseModel):
    sha256: Hash
    api_version: str
    openapi_version: str


class IncidentSummary(BaseModel):
    id: UUID
    scenario_id: str
    old_sha256: Hash
    target_sha256: Hash
    state: State
    attempts: int
    version: int
    created_at: datetime
    updated_at: datetime


class Validation(BaseModel):
    id: UUID
    candidate_id: UUID
    passed: bool
    test_bundle_sha256: Hash | None
    receipt_sha256: Hash
    result: ValidationResult
    created_at: datetime


class Candidate(BaseModel):
    id: UUID
    incident_id: UUID
    attempt: int
    relative_path: Literal["demo/consumer/adapter.py"]
    source_sha256: Hash
    old_contract_sha256: Hash
    target_contract_sha256: Hash
    hint_sha256: Hash
    candidate_sha256: Hash
    edit: LiteralEdit
    diff: str
    changed_lines: int
    created_at: datetime
    validation: Validation | None
    provenance: ProposalEvidence | None


class Attempt(BaseModel):
    id: UUID
    candidate_id: UUID
    number: int
    status: Literal["RUNNING", "PASSED", "FAILED", "INTERRUPTED"]
    started_at: datetime
    finished_at: datetime | None


class Approval(BaseModel):
    id: UUID
    candidate_id: UUID
    candidate_sha256: Hash
    receipt_sha256: Hash
    decision: Literal["approve", "reject"]
    actor_label: str
    incident_version: int
    created_at: datetime


class Mutation(BaseModel):
    id: UUID
    candidate_id: UUID
    kind: Literal["apply", "rollback"]
    status: Literal["PENDING", "COMPLETED", "ABORTED", "CONFLICT"]
    before_sha256: Hash
    after_sha256: Hash
    incident_version: int
    created_at: datetime
    finished_at: datetime | None


class IncidentDetail(IncidentSummary):
    completed_stages: list[str]
    old_contract: ContractVersion
    target_contract: ContractVersion
    changes: list[Change]
    impacts: list[Impact]
    candidates: list[Candidate]
    proposal_provenance: list[ProposalEvidence]
    repair_attempts: list[Attempt]
    approval: Approval | None
    mutations: list[Mutation]


class AuditEvent(BaseModel):
    id: UUID
    incident_id: UUID
    sequence: int
    event_type: str
    payload: dict[str, JsonValue]
    created_at: datetime
