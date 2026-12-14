from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from schemashield._validation_bundle import ADAPTER_PATH, CANONICAL_PAYMENT
from schemashield.api import create_app
from schemashield.repair import HINT_PATH
from schemashield.scenarios import PAYMENT_ID_RENAME

pytestmark = pytest.mark.anyio
BASE = "http://127.0.0.1:8000"


async def test_dashboard_and_fixed_assets_have_restrictive_headers(
    m4_workspace: Path,
    operator_credential,
    operator_login,
) -> None:
    async with AsyncClient(
        transport=ASGITransport(
            create_app(m4_workspace, operator_credential=operator_credential)
        ),
        base_url=BASE,
    ) as client:
        index = await client.get("/")
        assert index.status_code == 200
        assert index.headers["content-type"].startswith("text/html")
        assert index.headers["cache-control"] == "no-store"
        assert index.headers["x-content-type-options"] == "nosniff"
        csp = index.headers["content-security-policy"]
        assert "default-src 'none'" in csp and "frame-ancestors 'none'" in csp
        assert "unsafe-inline" not in csp and "unsafe-eval" not in csp
        assert "Self-Healing API Integration Agent" in index.text
        assert (
            '<script src="/dashboard/assets/dashboard.js" defer></script>' in index.text
        )
        assert "http://" not in index.text and "https://" not in index.text
        css = await client.get("/dashboard/assets/dashboard.css")
        script = await client.get("/dashboard/assets/dashboard.js")
        assert css.status_code == script.status_code == 200
        assert css.headers["content-type"].startswith("text/css")
        assert script.headers["content-type"].startswith("text/javascript")
        for sink in (
            "innerHTML",
            "outerHTML",
            "insertAdjacentHTML",
            "eval(",
            "localStorage",
        ):
            assert sink not in script.text
        assert (await client.get("/dashboard/assets/adapter.py")).status_code == 401
        await operator_login(client, operator_credential)
        assert (await client.get("/dashboard/assets/adapter.py")).status_code == 404
        assert (
            await client.get("/", headers={"Host": "other.invalid"})
        ).status_code == 403
        assert (
            await client.get("/", headers={"Origin": "http://other.invalid"})
        ).status_code == 403


async def test_verifying_applied_bytes_uses_the_runner_and_persists_evidence(
    m4_workspace: Path,
    mock_m4_validation,
    operator_credential,
    operator_login,
    monkeypatch,
) -> None:
    original = (m4_workspace / ADAPTER_PATH).read_bytes()
    app = create_app(
        m4_workspace,
        runner=mock_m4_validation,
        dashboard_demo=True,
        operator_credential=operator_credential,
    )
    async with AsyncClient(transport=ASGITransport(app), base_url=BASE) as client:
        assert (await client.post("/demo/baseline")).status_code == 401
        await operator_login(client, operator_credential)
        config = (await client.get("/dashboard/config")).json()
        assert config == {
            "repair_provider": "Deterministic",
            "max_attempts": 2,
            "demo_workspace": True,
        }
        baseline = await client.post("/demo/baseline", json={})
        assert baseline.json()["passed"] is True
        assert baseline.json()["result"]["mode"] == "baseline"
        assert mock_m4_validation.calls == 0
        record = (
            await client.post("/incidents", json={"scenario_id": PAYMENT_ID_RENAME.id})
        ).json()
        path = f"/incidents/{record['id']}"
        assert (
            await client.post(f"{path}/verify", json={"expected_version": 1})
        ).status_code == 409
        for action in ("analyze", "propose", "validate"):
            response = await client.post(
                f"{path}/{action}", json={"expected_version": record["version"]}
            )
            assert response.status_code == 200, response.text
            record = response.json()
        digest = record["candidates"][-1]["candidate_sha256"]
        approved = (
            await client.post(
                f"{path}/decision",
                json={
                    "expected_version": record["version"],
                    "candidate_hash": digest,
                    "decision": "approve",
                },
            )
        ).json()
        assert approved["state"] == "AWAITING_APPROVAL"
        assert (m4_workspace / ADAPTER_PATH).read_bytes() == original
        applied = (
            await client.post(
                f"{path}/apply",
                json={
                    "expected_version": approved["version"],
                    "candidate_hash": digest,
                },
            )
        ).json()
        assert applied["state"] == "APPLIED"
        verify = await client.post(
            f"{path}/verify", json={"expected_version": applied["version"]}
        )
        assert verify.status_code == 200, verify.text
        assert verify.json()["live_sha256"] == digest
        assert verify.json()["passed"] is True
        assert verify.json()["result"]["mode"] == "applied"
        assert verify.json()["result"]["tests"][-1]["evidence"] == {
            "payment": CANONICAL_PAYMENT
        }
        assert (
            await client.post(
                f"{path}/verify", json={"expected_version": approved["version"]}
            )
        ).status_code == 409
        restored = (
            await client.post(
                f"{path}/rollback", json={"expected_version": applied["version"]}
            )
        ).json()

        def candidate_unavailable(*_args):
            raise AssertionError("restored verification invoked candidate execution")

        monkeypatch.setattr(mock_m4_validation, "validate", candidate_unavailable)
        (m4_workspace / HINT_PATH).unlink()
        check = await client.post(
            f"{path}/verify", json={"expected_version": restored["version"]}
        )
        assert check.status_code == 200
        assert check.json()["state"] == "ROLLED_BACK"
        assert check.json()["passed"] is True
        assert check.json()["result"]["mode"] == "restored"
        assert check.json()["result"]["tests"][2]["evidence"] == {
            "payment": CANONICAL_PAYMENT
        }
        assert (m4_workspace / ADAPTER_PATH).read_bytes() == original
        assert mock_m4_validation.calls == 1
        assert mock_m4_validation.source_checks == [
            ("baseline", original),
            (
                "applied",
                original.replace(
                    b'payload["transaction_id"]', b'payload["payment_id"]'
                ),
            ),
            ("restored", original),
        ]
    async with AsyncClient(
        transport=ASGITransport(
            create_app(m4_workspace, operator_credential=operator_credential)
        ),
        base_url=BASE,
    ) as client:
        await operator_login(client, operator_credential)
        events = (await client.get(f"{path}/events")).json()
        assert [event["sequence"] for event in events] == list(range(1, 13))
        assert [event["event_type"] for event in events].count(
            "INTEGRATION_VERIFIED"
        ) == 2


@pytest.mark.parametrize("provider_kind", ["ollama", "failing"])
async def test_baseline_is_independent_of_proposals_and_candidate_validation(
    m4_workspace,
    operator_credential,
    operator_login,
    mock_m4_validation,
    monkeypatch,
    provider_kind,
):
    from schemashield.local_model import OllamaRepairProvider

    class FailingProvider:
        calls = 0

        def propose(self, *_args):
            self.calls += 1
            raise AssertionError("baseline called the proposal provider")

    forbidden = FailingProvider()
    provider = forbidden if provider_kind == "failing" else OllamaRepairProvider()
    if provider_kind == "ollama":
        monkeypatch.setattr(provider, "propose", forbidden.propose)
    app = create_app(
        m4_workspace,
        runner=mock_m4_validation,
        provider=provider,
        dashboard_demo=True,
        operator_credential=operator_credential,
    )
    async with AsyncClient(transport=ASGITransport(app), base_url=BASE) as client:
        await operator_login(client, operator_credential)
        try:
            response = await client.post("/demo/baseline", json={})
        finally:
            assert forbidden.calls == 0
        assert response.status_code == 200, response.text
        evidence = response.json()
        assert evidence["passed"]
        assert evidence["result"]["mode"] == "baseline"
        assert evidence["result"]["tests"][-1]["evidence"] == {
            "error": "KeyError",
            "args": ["transaction_id"],
        }
        assert mock_m4_validation.calls == 0
