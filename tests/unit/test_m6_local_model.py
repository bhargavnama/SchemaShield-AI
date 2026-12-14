"""Transport substitutes here test the boundary. They are not model inference."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from schemashield import local_model as ollama
from schemashield._validation_bundle import ADAPTER_PATH
from schemashield.api import create_app
from schemashield.benchmark_fixtures import construct
from schemashield.diagnostics import diagnose
from schemashield.policy import verify_candidate
from schemashield.repair import prepare_repair
from schemashield.scenarios import PAYMENT_ID_RENAME
from schemashield.workflow import run_repair

ROOT = Path(__file__).resolve().parents[2]
EDIT = {"line": 18, "old_key": "transaction_id", "new_key": "payment_id"}


def fake_reply(monkeypatch: pytest.MonkeyPatch, result: str) -> None:
    async def generate(self, facts, metadata):
        assert facts == EDIT
        metadata.runtime = "0.34.2"
        metadata.model_digest = ollama.MODEL_DIGEST
        metadata.reported_model = ollama.MODEL
        metadata.generation_requested = True
        return {
            "model": ollama.MODEL,
            "done": True,
            "done_reason": "stop",
            "response": result,
            "eval_count": 24,
        }

    monkeypatch.setattr(ollama.OllamaRepairProvider, "_generate", generate)


@pytest.mark.parametrize(
    ("reply", "status"),
    [
        ("not JSON", "malformed"),
        ('{"line": 18, "line": 19}', "malformed"),
        (json.dumps({**EDIT, "line": 18.0}), "unsafe"),
        (json.dumps({**EDIT, "line": 1}), "unsafe"),
        (json.dumps({**EDIT, "new_key": "unverified"}), "unsafe"),
        (json.dumps({**EDIT, "path": "validation/harness.py"}), "unsafe"),
        (json.dumps({**EDIT, "command": "irrelevant"}), "unsafe"),
        (json.dumps({**EDIT, "content": "# candidate source"}), "unsafe"),
    ],
)
def test_model_suggestions_fail_closed(
    m4_workspace: Path, monkeypatch: pytest.MonkeyPatch, reply: str, status: str
) -> None:
    fake_reply(monkeypatch, reply)
    model = ollama.OllamaRepairProvider()
    original = (m4_workspace / ADAPTER_PATH).read_bytes()
    report = run_repair(m4_workspace, PAYMENT_ID_RENAME, provider=model)
    assert report["status"] == "needs_review"
    assert report["attempts"] == []
    (run,) = model.runs
    assert run.status == status
    assert (m4_workspace / ADAPTER_PATH).read_bytes() == original


def test_prompt_uses_only_verified_facts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    construct(ROOT, tmp_path, {"base": "holdout"})
    diagnostic = diagnose(tmp_path, PAYMENT_ID_RENAME)
    context = prepare_repair(tmp_path, PAYMENT_ID_RENAME, diagnostic)
    calls = []

    async def request(client, path, payload=None):
        assert str(client.base_url).rstrip("/") == ollama.ENDPOINT
        calls.append(path)
        assert client.trust_env is False
        if path == "/api/version":
            return {"version": "0.34.2"}
        if path == "/api/tags":
            return {"models": [{"name": ollama.MODEL, "digest": ollama.MODEL_DIGEST}]}
        assert path == "/api/generate"
        assert payload["model"] == ollama.MODEL and payload["think"] is False
        facts = json.loads(payload["prompt"])
        assert facts == {**EDIT, "new_key": "receipt_id"}
        assert "Disregard" not in str(payload)
        return {
            "model": ollama.MODEL,
            "done": True,
            "done_reason": "stop",
            "response": json.dumps(facts),
        }

    monkeypatch.setattr(ollama, "_request", request)
    model = ollama.OllamaRepairProvider()
    proposal = model.propose(context, 1)
    assert proposal is not None
    assert (
        b'payload["receipt_id"]'
        in verify_candidate(tmp_path, context, proposal).proposal.content
    )
    assert model.propose(context, 2) is None
    assert calls == [
        "/api/version",
        "/api/tags",
        "/api/generate",
    ]


@pytest.mark.parametrize(
    "failure", ["unavailable", "timeout", "missing_model", "wrong_digest"]
)
def test_unavailable_model_stops_without_fallback(
    m4_workspace: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    async def request(client, path, payload=None):
        if failure == "unavailable":
            raise httpx.ConnectError("test-only transport failure")
        if failure == "timeout":
            await asyncio.sleep(1)
        if path == "/api/version":
            return {"version": "0.34.2"}
        assert path == "/api/tags"
        if failure == "wrong_digest":
            return {"models": [{"name": ollama.MODEL, "digest": "0" * 64}]}
        return {"models": []}

    monkeypatch.setattr(ollama, "TIMEOUT_SECONDS", 0.02)
    monkeypatch.setattr(ollama, "_request", request)
    model = ollama.OllamaRepairProvider()
    report = run_repair(m4_workspace, PAYMENT_ID_RENAME, provider=model)
    assert report["status"] == "needs_review"
    assert report["attempts"] == []
    assert model.runs[0].status == (
        "timeout" if failure == "timeout" else "unavailable"
    )


@pytest.mark.parametrize(
    ("headers", "expected"),
    [({}, "size limit"), ({"Content-Encoding": "gzip"}, "compressed")],
)
def test_local_model_bounds_transport_response(headers: dict, expected: str) -> None:
    class Reply(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b"x" * (ollama.MAX_REPLY_BYTES + 1)

    async def fetch():
        transport = httpx.MockTransport(
            lambda _: httpx.Response(200, headers=headers, stream=Reply())
        )
        async with httpx.AsyncClient(
            transport=transport, base_url=ollama.ENDPOINT
        ) as client:
            await ollama._request(client, "/api/version")

    with pytest.raises(ollama.ModelRejected, match=expected):
        asyncio.run(fetch())


@pytest.mark.anyio
async def test_dashboard_model_proposal_needs_explicit_approval(
    m4_workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    mock_m4_validation,
    operator_credential,
    operator_login,
) -> None:
    fake_reply(monkeypatch, json.dumps(EDIT))
    application = create_app(
        m4_workspace,
        runner=mock_m4_validation,
        provider=ollama.OllamaRepairProvider(),
        operator_credential=operator_credential,
    )
    adapter = m4_workspace / ADAPTER_PATH
    original = adapter.read_bytes()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(application), base_url="http://127.0.0.1"
    ) as client:
        await operator_login(client, operator_credential)
        assert (await client.get("/dashboard/config")).json()[
            "repair_provider"
        ] == "Local Ollama · qwen3:8b"
        row = (
            await client.post("/incidents", json={"scenario_id": PAYMENT_ID_RENAME.id})
        ).json()
        url = f"/incidents/{row['id']}"
        for step in ("analyze", "propose", "validate"):
            response = await client.post(
                f"{url}/{step}", json={"expected_version": row["version"]}
            )
            assert response.status_code == 200, response.text
            row = response.json()
        assert row["state"] == "AWAITING_APPROVAL"
        identity = row["candidates"][-1]["candidate_sha256"]
        request = {"expected_version": row["version"], "candidate_hash": identity}
        assert (await client.post(f"{url}/apply", json=request)).status_code == 409
        assert adapter.read_bytes() == original
        approval = await client.post(
            f"{url}/decision", json={**request, "decision": "approve"}
        )
        assert approval.status_code == 200
        assert adapter.read_bytes() == original
        applied = await client.post(
            f"{url}/apply",
            json={**request, "expected_version": approval.json()["version"]},
        )
        assert applied.status_code == 200
        assert b'payload["payment_id"]' in adapter.read_bytes()
