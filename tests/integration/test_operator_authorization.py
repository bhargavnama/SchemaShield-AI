import secrets
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient, Response

from schemashield._validation_bundle import ADAPTER_PATH
from schemashield.api import create_app
from schemashield.api_security import AUTHENTICATE_PATH, OPERATOR_HEADER
from schemashield.scenarios import PAYMENT_ID_RENAME

pytestmark = pytest.mark.anyio
BASE = "http://127.0.0.1:8000"
BODY = {"scenario_id": PAYMENT_ID_RENAME.id}
CSRF = "X-CSRF-Token"
GUEST_COOKIE = "schemashield_guest_8000"
OPERATOR_COOKIE = "schemashield_operator_8000"


async def bootstrap(client: AsyncClient) -> str:
    response = await client.get("/session")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    return response.json()["csrf_token"]


async def sign_in(client: AsyncClient, credential: str, csrf: str) -> Response:
    return await client.post(
        AUTHENTICATE_PATH, headers={OPERATOR_HEADER: credential, CSRF: csrf}
    )


async def test_public_bootstrap_cannot_access_evidence_or_start_work(
    m4_workspace: Path, operator_credential: str, mock_m4_validation
) -> None:
    app = create_app(
        m4_workspace,
        operator_credential=operator_credential,
        dashboard_demo=True,
        runner=mock_m4_validation,
    )
    async with AsyncClient(transport=ASGITransport(app), base_url=BASE) as client:
        assert (await client.get("/")).status_code == 200
        assert (await client.get("/health")).status_code == 200
        for headers in ({}, {CSRF: await bootstrap(client)}):
            for path in ("/incidents", "/dashboard/config"):
                response = await client.get(path, headers=headers)
                assert response.status_code == 401
                assert response.headers["cache-control"] == "no-store"
            assert (
                await client.post("/incidents", headers=headers, json=BODY)
            ).status_code == 401
            assert (
                await client.post("/demo/baseline", headers=headers, json={})
            ).status_code == 401
    assert mock_m4_validation.calls == 0
    assert not (m4_workspace / ".schemashield").exists()


@pytest.mark.parametrize("kind", ["well_formed", "non_ascii", "duplicate", "missing"])
async def test_invalid_credential_does_not_issue_operator_session(
    m4_workspace: Path, operator_credential: str, kind: str
) -> None:
    app = create_app(m4_workspace, operator_credential=operator_credential)
    async with AsyncClient(transport=ASGITransport(app), base_url=BASE) as client:
        headers = [(CSRF, await bootstrap(client))]
        if kind == "duplicate":
            headers.extend([(OPERATOR_HEADER, operator_credential)] * 2)
        elif kind == "non_ascii":
            headers = [
                (CSRF.encode(), headers[0][1].encode()),
                (OPERATOR_HEADER.encode(), b"\xff"),
            ]
        elif kind == "well_formed":
            headers.append((OPERATOR_HEADER, secrets.token_urlsafe(32)))
        denied = await client.post(AUTHENTICATE_PATH, headers=headers)
        assert denied.status_code == 401
        assert denied.json() == {"detail": "operator credential refused"}
        assert "set-cookie" not in denied.headers
        assert (await client.get("/incidents")).status_code == 401


async def test_bare_asgi_app_keeps_checkout_uninitialized(m4_workspace: Path) -> None:
    app = create_app(m4_workspace)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url=BASE) as client,
    ):
        response = await sign_in(
            client, secrets.token_urlsafe(32), await bootstrap(client)
        )
        assert response.status_code == 401
        assert (await client.get("/incidents")).status_code == 401
    assert not (m4_workspace / ".schemashield").exists()


async def test_sessions_resist_fixation_and_require_matching_proof(
    m4_workspace: Path, operator_credential, operator_login
) -> None:
    transport = ASGITransport(
        create_app(m4_workspace, operator_credential=operator_credential)
    )
    async with (
        AsyncClient(transport=transport, base_url=BASE) as first,
        AsyncClient(transport=transport, base_url=BASE) as second,
    ):
        chosen = "0" * 64 + "." + "1" * 64
        first.cookies.set(GUEST_COOKIE, chosen, domain="127.0.0.1")
        first.cookies.set(OPERATOR_COOKIE, chosen, domain="127.0.0.1")
        guest_token = await bootstrap(first)
        guest_cookie = first.cookies[GUEST_COOKIE]
        assert guest_cookie != chosen
        assert (
            await first.get("/incidents", headers={CSRF: guest_token})
        ).status_code == 401
        assert (await sign_in(first, operator_credential, "0" * 64)).status_code == 403

        elevated = await sign_in(first, operator_credential, guest_token)
        assert elevated.status_code == 200
        assert first.cookies[OPERATOR_COOKIE] != chosen
        assert (
            first.cookies[OPERATOR_COOKIE].split(".")[0] != guest_cookie.split(".")[0]
        )
        first_proof = elevated.json()["csrf_token"]
        assert first_proof != guest_token
        assert (await first.get("/incidents")).status_code == 403
        assert (
            await first.get("/incidents", headers={CSRF: first_proof})
        ).status_code == 200

        # Guest bootstrap cannot disclose the operator proof, even if a browser
        # shares the operator cookie with another port on the same host.
        second.cookies.set(
            OPERATOR_COOKIE, first.cookies[OPERATOR_COOKIE], domain="127.0.0.1"
        )
        second.cookies.set(GUEST_COOKIE, guest_cookie, domain="127.0.0.1")
        assert (
            await second.get("/incidents", headers={CSRF: guest_token})
        ).status_code == 403
        second_guest = await bootstrap(second)
        assert second_guest != first_proof
        assert (
            await second.get("/incidents", headers={CSRF: second_guest})
        ).status_code == 403

        await operator_login(second, operator_credential)
        assert second.cookies[OPERATOR_COOKIE] != first.cookies[OPERATOR_COOKIE]
        assert (
            await second.get("/incidents", headers={CSRF: first_proof})
        ).status_code == 403
        assert (await second.get("/incidents")).status_code == 200
        assert (
            await first.get("/incidents", headers={CSRF: first_proof})
        ).status_code == 200


async def test_guest_cannot_approve_apply_rollback_verify_or_read_incident(
    m4_workspace: Path, operator_credential, operator_login, mock_m4_validation
) -> None:
    transport = ASGITransport(
        create_app(
            m4_workspace,
            operator_credential=operator_credential,
            runner=mock_m4_validation,
        )
    )
    adapter = m4_workspace / ADAPTER_PATH
    original = adapter.read_bytes()
    async with (
        AsyncClient(transport=transport, base_url=BASE) as operator,
        AsyncClient(transport=transport, base_url=BASE) as guest,
    ):
        await operator_login(operator, operator_credential)
        guest.headers[CSRF] = await bootstrap(guest)
        record = (await operator.post("/incidents", json=BODY)).json()
        path = f"/incidents/{record['id']}"
        for action in ("analyze", "propose", "validate"):
            version = {"expected_version": record["version"]}
            assert (
                await guest.post(f"{path}/{action}", json=version)
            ).status_code == 401
            record = (await operator.post(f"{path}/{action}", json=version)).json()
        candidate = record["candidates"][-1]
        request = {
            "expected_version": record["version"],
            "candidate_hash": candidate["candidate_sha256"],
        }
        for decision in ("approve", "reject"):
            assert (
                await guest.post(
                    f"{path}/decision", json={**request, "decision": decision}
                )
            ).status_code == 401
        assert (await guest.post(f"{path}/apply", json=request)).status_code == 401
        assert (await operator.post(f"{path}/apply", json=request)).status_code == 409
        assert (await operator.get(path)).json()["approval"] is None
        for endpoint in ("/incidents", path, f"{path}/events"):
            assert (await guest.get(endpoint)).status_code == 401

        approved = (
            await operator.post(
                f"{path}/decision", json={**request, "decision": "approve"}
            )
        ).json()
        assert (
            approved["approval"]["receipt_sha256"]
            == candidate["validation"]["receipt_sha256"]
        )
        assert approved["state"] == "AWAITING_APPROVAL"
        assert adapter.read_bytes() == original
        request["expected_version"] = approved["version"]
        assert (await guest.post(f"{path}/apply", json=request)).status_code == 401
        applied = (await operator.post(f"{path}/apply", json=request)).json()
        assert applied["state"] == "APPLIED"
        applied_bytes = adapter.read_bytes()
        assert applied_bytes != original
        version = {"expected_version": applied["version"]}
        for action in ("rollback", "verify"):
            assert (
                await guest.post(f"{path}/{action}", json=version)
            ).status_code == 401
        assert (await operator.get(path)).json()["state"] == "APPLIED"
        assert adapter.read_bytes() == applied_bytes
        assert mock_m4_validation.calls == 1
        assert (await operator.post(f"{path}/rollback", json=version)).json()[
            "state"
        ] == "ROLLED_BACK"
        assert adapter.read_bytes() == original


async def test_restart_invalidates_credentials_and_sessions_preserves_evidence(
    m4_workspace: Path, operator_credential, operator_login, caplog
) -> None:
    caplog.set_level("INFO")
    transport = ASGITransport(
        create_app(m4_workspace, operator_credential=operator_credential)
    )
    async with AsyncClient(transport=transport, base_url=BASE) as client:
        await operator_login(client, operator_credential)
        old_proof = client.headers[CSRF]
        old_cookie = client.cookies[OPERATOR_COOKIE]
        response = await client.post("/incidents", json=BODY)
        record = response.json()
        path = f"/incidents/{record['id']}"
        audit = (await client.get(f"{path}/events")).json()

    fresh = secrets.token_urlsafe(32)
    transport = ASGITransport(create_app(m4_workspace, operator_credential=fresh))
    async with AsyncClient(transport=transport, base_url=BASE) as restarted:
        restarted.cookies.set(OPERATOR_COOKIE, old_cookie, domain="127.0.0.1")
        assert (await restarted.get(path, headers={CSRF: old_proof})).status_code == 401
        denied = await sign_in(
            restarted, operator_credential, await bootstrap(restarted)
        )
        assert denied.status_code == 401
        assert "set-cookie" not in denied.headers
        await operator_login(restarted, fresh)
        assert (await restarted.get(path)).json() == record
        assert (await restarted.get(f"{path}/events")).json() == audit

    runtime = m4_workspace / ".schemashield"
    assert "GET http://127.0.0.1:8000/session" in caplog.text
    for secret in (operator_credential, fresh, old_proof, old_cookie):
        assert secret not in caplog.text
        assert secret not in response.text
        assert secret not in denied.text
        assert all(
            secret.encode() not in file.read_bytes() for file in runtime.iterdir()
        )
