"""The real M4 lifecycle uses separate authorized requests in a disposable workspace."""

import asyncio
import json
import os
import secrets
import socket
from collections.abc import Awaitable, Callable
from hashlib import sha256
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from schemashield import local_model
from schemashield._validation_bundle import ADAPTER_PATH, MODE_TEST_NAMES
from schemashield.api import create_app
from schemashield.repair import read_adapter
from schemashield.scenarios import PAYMENT_ID_RENAME

pytestmark = pytest.mark.skipif(
    os.environ.get("SCHEMASHIELD_REAL_DOCKER") != "1",
    reason="set SCHEMASHIELD_REAL_DOCKER=1 with the trusted local image built",
)
BASE = "http://127.0.0.1:8000"
SCENARIO = PAYMENT_ID_RENAME
PAYMENT = {"transaction_id": "demo-001", "amount": 100}


def check_source_evidence(evidence: dict, mode: str, live: bytes) -> dict:
    result = evidence["result"]
    assert evidence["passed"] is True, evidence
    assert (
        evidence["live_sha256"] == result["adapter_sha256"] == sha256(live).hexdigest()
    )
    assert result["mode"] == mode
    assert result["exit_code"] == 0 and result["cleanup_confirmed"] is True
    assert tuple(test["name"] for test in result["tests"]) == MODE_TEST_NAMES[mode]
    assert all(test["passed"] for test in result["tests"])
    assert "candidate_sha256" not in result
    assert result["isolation"]["network"] == "none"
    return {test["name"]: test["evidence"] for test in result["tests"]}


async def offline_baseline(
    workspace: Path, credential: str, login, monkeypatch
) -> dict:
    provider = local_model.OllamaRepairProvider()
    # Reserve a loopback port without listening, so this provider cannot infer.
    # Leave the user's Ollama daemon and models intact.
    with socket.socket() as reservation, socket.socket() as probe:
        reservation.bind(("127.0.0.1", 0))
        address = reservation.getsockname()
        probe.settimeout(1)
        assert probe.connect_ex(address) != 0
        monkeypatch.setattr(local_model, "ENDPOINT", f"http://127.0.0.1:{address[1]}")
        app = create_app(
            workspace,
            operator_credential=credential,
            provider=provider,
            dashboard_demo=True,
        )
        async with AsyncClient(transport=ASGITransport(app), base_url=BASE) as client:
            await login(client, credential)
            baseline = await post(client, "/demo/baseline", {})
        assert not provider.runs
    return baseline


async def post(
    client: AsyncClient, path: str, payload: dict, status: int = 200
) -> dict:
    response = await client.post(path, json=payload)
    assert response.status_code == status, (path, response.text)
    return response.json()


async def validated(client: AsyncClient) -> dict:
    record = await post(client, "/incidents", {"scenario_id": SCENARIO.id}, 201)
    states = ["DETECTED"]
    for step in ("analyze", "propose", "validate"):
        record = await post(
            client,
            f"/incidents/{record['id']}/{step}",
            {"expected_version": record["version"]},
        )
        states.append(record["state"])
    assert states == ["DETECTED", "ANALYZED", "PROPOSED", "AWAITING_APPROVAL"]
    assert record["approval"] is None
    assert len(record["changes"]) == 2
    assert record["impacts"][-1]["line"] == 18
    assert record["candidates"][0]["validation"]["passed"] is True
    assert record["candidates"][0]["validation"]["result"]["exit_code"] == 0
    return record


def candidate_request(record: dict) -> dict:
    return {
        "expected_version": record["version"],
        "candidate_hash": record["candidates"][-1]["candidate_sha256"],
    }


async def lifecycle(
    workspace: Path,
    credential: str,
    login: Callable[[AsyncClient, str], Awaitable[None]],
    monkeypatch: pytest.MonkeyPatch,
) -> dict:
    original = read_adapter(workspace)
    baseline = await offline_baseline(workspace, credential, login, monkeypatch)
    checks = check_source_evidence(baseline, "baseline", original)
    assert checks["legacy_v1_canonical_output"] == {"payment": PAYMENT}
    assert checks["legacy_v2_missing_field"] == {
        "error": "KeyError",
        "args": ["transaction_id"],
    }
    app = create_app(workspace, operator_credential=credential)
    async with AsyncClient(transport=ASGITransport(app), base_url=BASE) as client:
        await login(client, credential)
        ready = await validated(client)
        path = f"/incidents/{ready['id']}"
        await post(client, f"{path}/apply", candidate_request(ready), 409)
        approval = await post(
            client,
            f"{path}/decision",
            {**candidate_request(ready), "decision": "approve"},
        )
        assert approval["state"] == "AWAITING_APPROVAL"
        assert read_adapter(workspace) == original
        applied = await post(client, f"{path}/apply", candidate_request(approval))
        assert applied["state"] == "APPLIED"
        actual = read_adapter(workspace)
        assert (
            sha256(actual).hexdigest() == candidate_request(approval)["candidate_hash"]
        )
        after = await post(
            client, f"{path}/verify", {"expected_version": applied["version"]}
        )
        checks = check_source_evidence(after, "applied", actual)
        assert checks["applied_v2_canonical_output"] == {"payment": PAYMENT}

        restored = await post(
            client, f"{path}/rollback", {"expected_version": applied["version"]}
        )
        assert restored["state"] == "ROLLED_BACK"
        restored_bytes = read_adapter(workspace)
        assert restored_bytes == original
        after_rollback = await post(
            client, f"{path}/verify", {"expected_version": restored["version"]}
        )
        checks = check_source_evidence(after_rollback, "restored", restored_bytes)
        assert checks["legacy_v1_canonical_output"] == {"payment": PAYMENT}
        assert checks["legacy_v2_missing_field"] == {
            "error": "KeyError",
            "args": ["transaction_id"],
        }
        audit = (await client.get(f"{path}/events")).json()

        declined = await validated(client)
        rejected_path = f"/incidents/{declined['id']}"
        rejected = await post(
            client,
            f"{rejected_path}/decision",
            {**candidate_request(declined), "decision": "reject"},
        )
        assert rejected["state"] == "REJECTED"
        rejection = await post(
            client, f"{rejected_path}/apply", candidate_request(rejected), 409
        )
        rejected_audit = (await client.get(f"{rejected_path}/events")).json()
        assert read_adapter(workspace) == original

        stale = await validated(client)
        stale_path = f"/incidents/{stale['id']}"
        stale_approval = await post(
            client,
            f"{stale_path}/decision",
            {**candidate_request(stale), "decision": "approve"},
        )
        external = original + b"\n# external edit in the temporary workspace\n"
        adapter = workspace / ADAPTER_PATH
        adapter.write_bytes(external)
        try:
            refusal = await post(
                client, f"{stale_path}/apply", candidate_request(stale_approval), 409
            )
            stale_state = (await client.get(stale_path)).json()
            stale_audit = (await client.get(f"{stale_path}/events")).json()
            assert stale_state["state"] == "STALE" and stale_state["mutations"] == []
            assert adapter.read_bytes() == external
        finally:
            adapter.write_bytes(original)

    fresh_credential = secrets.token_urlsafe(32)
    app = create_app(workspace, operator_credential=fresh_credential)
    async with AsyncClient(transport=ASGITransport(app), base_url=BASE) as restarted:
        assert (await restarted.get(path)).status_code == 401
        await login(restarted, fresh_credential)
        restarted_record = (await restarted.get(path)).json()
        assert restarted_record == restored
        assert (await restarted.get(f"{path}/events")).json() == audit
        assert [entry["sequence"] for entry in audit] == list(range(1, 13))
    return {
        "execution": "real Docker Desktop in temporary synthetic workspaces",
        "baseline_validation": baseline,
        "validated_incident": ready,
        "approved": approval["approval"],
        "applied": applied["mutations"][0],
        "applied_validation": after,
        "rollback": restored["mutations"][-1],
        "post_rollback_validation": after_rollback,
        "adapter_sha256": {
            "original": sha256(original).hexdigest(),
            "applied": sha256(actual).hexdigest(),
            "restored": sha256(restored_bytes).hexdigest(),
        },
        "restarted_state": restarted_record["state"],
        "audit_after_restart": audit,
        "rejection": {
            "state": rejected["state"],
            "apply_http_status": 409,
            "response": rejection,
            "audit": rejected_audit,
        },
        "stale_source": {
            "state": stale_state["state"],
            "apply_http_status": 409,
            "response": refusal,
            "audit": stale_audit,
            "external_sha256": sha256(external).hexdigest(),
        },
    }


def test_real_durable_lifecycle(
    m4_workspace: Path, operator_credential, operator_login, monkeypatch
) -> None:
    print(
        "M4_EVIDENCE="
        + json.dumps(
            asyncio.run(
                lifecycle(
                    m4_workspace, operator_credential, operator_login, monkeypatch
                )
            ),
            sort_keys=True,
        )
    )
