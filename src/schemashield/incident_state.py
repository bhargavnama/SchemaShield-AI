"""Incident transitions and public error categories."""

from enum import StrEnum


class State(StrEnum):
    DETECTED = "DETECTED"
    ANALYZED = "ANALYZED"
    PROPOSED = "PROPOSED"
    VALIDATING = "VALIDATING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    APPLIED = "APPLIED"
    ROLLED_BACK = "ROLLED_BACK"
    FAILED = "FAILED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    NO_ACTION = "NO_ACTION"
    REJECTED = "REJECTED"
    STALE = "STALE"


TRANSITIONS = {
    State.DETECTED: {State.ANALYZED},
    State.ANALYZED: {State.PROPOSED, State.NEEDS_REVIEW, State.NO_ACTION},
    State.PROPOSED: {State.VALIDATING, State.FAILED},
    State.VALIDATING: {State.PROPOSED, State.AWAITING_APPROVAL, State.FAILED},
    State.AWAITING_APPROVAL: {
        State.AWAITING_APPROVAL,
        State.REJECTED,
        State.STALE,
        State.APPLIED,
        State.NEEDS_REVIEW,
    },
    State.APPLIED: {State.ROLLED_BACK, State.NEEDS_REVIEW},
}


class IncidentError(RuntimeError):
    status_code = 409


class UnknownIncident(IncidentError):
    status_code = 404


class IsolationUnavailable(IncidentError):
    status_code = 503


class InvalidCursor(IncidentError):
    status_code = 422


class EvidenceLimit(IncidentError):
    status_code = 422
