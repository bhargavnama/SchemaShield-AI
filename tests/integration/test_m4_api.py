from pathlib import Path
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from schemashield.api import create_app
from schemashield.api_security import AUTHENTICATE_PATH, OPERATOR_HEADER
from schemashield.policy import VerifiedCandidate
from schemashield.scenarios import PAYMENT_ID_RENAME
from schemashield.validation import ValidationResult

pytestmark = pytest.mark.anyio
BASE = "http://127.0.0.1:8000"
BODY = {"scenario_id": PAYMENT_ID_RENAME.id}


async def test_api_transitions_and_typed_evidence(
    m4_workspace: Path, mock_m4_validation, operator_credential, operator_login
) -> None:
    app = create_app(
        m4_workspace, runner=mock_m4_validation, operator_credential=operator_credential
    )
    async with AsyncClient(transport=ASGITransport(app), base_url=BASE) as client:
        await operator_login(client, operator_credential)
        assert (await client.get(f"/incidents/{uuid4()}")).status_code == 404
        assert (await client.get("/incidents/invalid")).status_code == 422
        assert (
            await client.post("/incidents", json={"scenario_id": "unknown"})
        ).status_code == 404
        assert (
            await client.post("/incidents", json={**BODY, "path": "../external"})
        ).status_code == 422
        response = await client.post("/incidents", json=BODY)
        assert response.status_code == 201
        record = response.json()
        path = f"/incidents/{record['id']}"
        assert (await client.post(f"{path}/validate")).status_code == 409
        for operation, state in [
            ("analyze", "ANALYZED"),
            ("propose", "PROPOSED"),
            ("validate", "AWAITING_APPROVAL"),
        ]:
            step = await client.post(
                f"{path}/{operation}", json={"expected_version": record["version"]}
            )
            assert step.status_code == 200, step.text
            record = step.json()
            assert record["state"] == state
        candidate = record["candidates"][-1]
        assert candidate["validation"]["passed"] is True
        assert "content" not in candidate
        assert record["impacts"][-1]["line"] == 18
        payload = {
            "expected_version": record["version"],
            "candidate_hash": candidate["candidate_sha256"],
        }
        assert (await client.post(f"{path}/apply", json=payload)).status_code == 409
        assert (
            await client.post(
                f"{path}/decision",
                json={**payload, "decision": "approve", "candidate_bytes": "injected"},
            )
        ).status_code == 422
        accepted = await client.post(
            f"{path}/decision", json={**payload, "decision": "approve"}
        )
        assert accepted.status_code == 200, accepted.text
        assert accepted.json()["approval"]["actor_label"] == "local-operator"
        assert (
            accepted.json()["approval"]["receipt_sha256"]
            == (candidate["validation"]["receipt_sha256"])
        )
        assert accepted.json()["state"] == "AWAITING_APPROVAL"
        assert (await client.post(f"{path}/apply", json=payload)).status_code == 409
        applied = await client.post(
            f"{path}/apply",
            json={**payload, "expected_version": accepted.json()["version"]},
        )
        assert applied.status_code == 200, applied.text
        assert applied.json()["state"] == "APPLIED"
        assert "original_snapshot" not in applied.json()["mutations"][0]
        restored = await client.post(
            f"{path}/rollback", json={"expected_version": applied.json()["version"]}
        )
        assert restored.status_code == 200
        assert restored.json()["state"] == "ROLLED_BACK"
        assert (await client.get("/incidents")).json()[0]["state"] == "ROLLED_BACK"
        assert (await client.get(f"{path}/events")).json()[-1][
            "event_type"
        ] == "ROLLED_BACK"


@pytest.mark.parametrize(
    "headers",
    [
        {"host": "external.invalid"},
        {"host": "localhost:65536"},
        {"host": "localhost:8000@external.invalid"},
        {"origin": "https://external.invalid"},
        {"origin": "http://localhost:8000"},
        {"origin": "null"},
        {"sec-fetch-site": "cross-site"},
    ],
)
async def test_disallows_cross_origin_bootstrap_and_mutations(
    m4_workspace: Path,
    headers: dict[str, str],
    operator_credential,
    operator_login,
) -> None:
    async with AsyncClient(
        transport=ASGITransport(
            create_app(m4_workspace, operator_credential=operator_credential)
        ),
        base_url=BASE,
    ) as client:
        await operator_login(client, operator_credential)
        assert (await client.get("/session", headers=headers)).status_code == 403
        guest = (await client.get("/session")).json()["csrf_token"]
        blocked_login = await client.post(
            AUTHENTICATE_PATH,
            headers={
                **headers,
                OPERATOR_HEADER: operator_credential,
                "X-CSRF-Token": guest,
            },
        )
        assert blocked_login.status_code == 403
        blocked = await client.post("/incidents", headers=headers, json=BODY)
        assert blocked.status_code == 403
        assert "access-control-allow-origin" not in blocked.headers
        assert (await client.get("/incidents")).json() == []


async def test_session_csrf_binding_and_local_peer(
    m4_workspace: Path, operator_credential, operator_login
) -> None:
    app = create_app(m4_workspace, operator_credential=operator_credential)
    async with AsyncClient(transport=ASGITransport(app), base_url=BASE) as client:
        assert (await client.post("/incidents", json=BODY)).status_code == 401
        await operator_login(client, operator_credential)
        first_token = client.headers["X-CSRF-Token"]
        await operator_login(client, operator_credential)
        assert (
            await client.post(
                "/incidents", json=BODY, headers={"X-CSRF-Token": first_token}
            )
        ).status_code == 403
        assert (await client.post("/incidents", data=BODY)).status_code == 422
        response = await client.post(
            "/incidents",
            json=BODY,
            headers={"origin": BASE, "sec-fetch-site": "same-origin"},
        )
        assert response.status_code == 201
    transport = ASGITransport(app, client=("192.0.2.1", 9000))
    async with AsyncClient(transport=transport, base_url=BASE) as remote:
        assert (await remote.get("/session")).status_code == 403
        assert (await remote.get("/incidents")).status_code == 403


class UnavailableDocker:
    def validate(
        self, workspace: Path, candidate: VerifiedCandidate
    ) -> ValidationResult:
        return ValidationResult("unavailable", candidate.proposal.candidate_sha256)


async def test_docker_unavailable_returns_503_and_persists_failure(
    m4_workspace: Path, operator_credential, operator_login
) -> None:
    app = create_app(
        m4_workspace,
        runner=UnavailableDocker(),
        operator_credential=operator_credential,
    )
    async with AsyncClient(transport=ASGITransport(app), base_url=BASE) as client:
        await operator_login(client, operator_credential)
        created = (await client.post("/incidents", json=BODY)).json()
        path = f"/incidents/{created['id']}"
        assert (await client.post(f"{path}/analyze")).status_code == 200
        assert (await client.post(f"{path}/propose")).status_code == 200
        assert (await client.post(f"{path}/validate")).status_code == 503
        evidence = (await client.get(path)).json()
        assert evidence["state"] == "FAILED"
        assert (
            evidence["candidates"][0]["validation"]["result"]["status"] == "unavailable"
        )
