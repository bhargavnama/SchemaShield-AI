"""Incident provenance tests with controlled Ollama transport responses."""

import json
from pathlib import Path

import httpx
import pytest

from schemashield import local_model
from schemashield.incident_state import IncidentError
from schemashield.incidents import Incidents
from schemashield.repair import HINT_PATH
from schemashield.scenarios import PAYMENT_ID_RENAME
from schemashield.storage import json_text

SECRET = "operator-secret-never-persist"


def analyze(service: Incidents) -> dict:
    row = service.create(PAYMENT_ID_RENAME.id)
    return service.analyze(row["id"])


@pytest.mark.parametrize(
    ("scenario", "outcome", "reason", "inference"),
    [
        ("success", "proposed", None, "proposed"),
        ("timeout", "provider_failed", "timeout", "timeout"),
        ("missing", "provider_failed", "model_missing", "unavailable"),
        ("invalid", "provider_failed", "malformed", "malformed"),
        ("reject", "provider_failed", "unsafe", "unsafe"),
        ("decline", "abstained", "ineligible", None),
    ],
)
def test_persisted_model_attempt(
    m4_workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    scenario: str,
    outcome: str,
    reason: str | None,
    inference: str | None,
) -> None:
    calls = []

    async def request(client, path, payload=None):
        calls.append(path)
        if path == "/api/version":
            return {"version": "0.34.2", "credential": SECRET}
        if path == "/api/tags":
            return {
                "models": []
                if scenario == "missing"
                else [{"name": local_model.MODEL, "digest": local_model.MODEL_DIGEST}]
            }
        assert path == "/api/generate"
        if scenario == "timeout":
            raise httpx.ReadTimeout(SECRET)
        facts = json.loads(payload["prompt"])
        if scenario == "reject":
            facts["new_key"] = SECRET
        return {
            "model": local_model.MODEL,
            "done": True,
            "done_reason": "stop",
            "eval_count": 24,
            "prompt_eval_count": 77,
            "thinking": SECRET,
            "response": SECRET if scenario == "invalid" else json.dumps(facts),
        }

    if scenario == "decline":
        (m4_workspace / HINT_PATH).unlink()
    monkeypatch.setattr(local_model, "_request", request)
    service = Incidents(m4_workspace, provider=local_model.OllamaRepairProvider())
    identity = analyze(service)["id"]
    row = service.propose(identity)
    (proof,) = row["proposal_provenance"]
    assert (proof["incident_id"], proof["attempt"]) == (identity, 1)
    assert (proof["outcome"], proof["reason"], proof["inference_outcome"]) == (
        outcome,
        reason,
        inference,
    )
    if scenario == "decline":
        assert not calls
        assert proof["provider"] == "not_invoked"
        assert proof["configured_model"] is proof["duration_ms"] is None
    else:
        assert proof["provider"] == "ollama"
        assert proof["configured_model"] == local_model.MODEL
        assert proof["runtime"] == "0.34.2"
        assert proof["duration_ms"] >= 0
        if scenario != "missing":
            assert proof["reported_model"] == local_model.MODEL
            assert proof["model_digest"] == local_model.MODEL_DIGEST
    if scenario == "success":
        (candidate,) = row["candidates"]
        assert candidate["provenance"] == proof
        assert proof["candidate_id"] == candidate["id"]
        assert proof["candidate_sha256"] == candidate["candidate_sha256"]
        assert proof["generated_tokens"] == 24 and proof["prompt_tokens"] == 77
    else:
        assert not row["candidates"]
        assert proof["candidate_id"] is proof["candidate_sha256"] is None
    events = service.events(identity)
    assert events[-1]["payload"]["proposal_provenance"] == proof
    assert SECRET not in json.dumps([events, row])
    restarted = Incidents(m4_workspace)
    assert restarted.detail(identity) == row
    assert restarted.events(identity) == events


@pytest.mark.parametrize("tamper", ["historical", "candidate", "incident"])
def test_candidate_provenance_binding_and_historical_compatibility(
    m4_workspace: Path, mock_m4_validation, tamper: str
) -> None:
    service = Incidents(m4_workspace, runner=mock_m4_validation)
    identity = analyze(service)["id"]
    row = service.propose(identity)
    assert row["candidates"][0]["provenance"]["provider"] == "deterministic"
    with service.store.transaction() as db:
        record = db.execute(
            "SELECT id, payload_json FROM events WHERE event_type = 'PROPOSED'"
        ).fetchone()
        payload = json.loads(record["payload_json"])
        if tamper == "historical":
            del payload["proposal_provenance"]
        elif tamper == "candidate":
            payload["candidate_sha256"] = "0" * 64
            payload["proposal_provenance"]["candidate_sha256"] = "0" * 64
        else:
            payload["proposal_provenance"]["incident_id"] = "0" * 36
        db.execute(
            "UPDATE events SET payload_json = ? WHERE id = ?",
            (json_text(payload), record["id"]),
        )
    restarted = Incidents(
        m4_workspace,
        runner=mock_m4_validation,
        provider=local_model.OllamaRepairProvider(),
    )
    if tamper == "historical":
        historical = restarted.detail(identity)
        assert historical["candidates"][0]["provenance"] is None
        assert historical["proposal_provenance"] == []
        assert restarted.validate(identity)["state"] == "AWAITING_APPROVAL"
        assert restarted.events(identity)[2]["payload"] == payload
    else:
        with pytest.raises(IncidentError, match="proposal provenance"):
            restarted.validate(identity)
