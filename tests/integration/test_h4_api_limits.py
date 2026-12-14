"""Bounded ASGI body reads and authorized complete paginated retrieval."""

from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from schemashield.api import create_app
from schemashield.api_limits import NEXT_CURSOR
from schemashield.incidents import Incidents
from schemashield.scenarios import PAYMENT_ID_RENAME
from schemashield.storage import event

pytestmark = pytest.mark.anyio
BODY = {"scenario_id": PAYMENT_ID_RENAME.id}


@pytest.mark.parametrize("kind", ["declared", "missing", "misleading", "streamed"])
async def test_oversized_body_rejected_before_parsing(
    m4_workspace, operator_credential, operator_login, kind
):
    app = create_app(m4_workspace, operator_credential=operator_credential)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://127.0.0.1"
    ) as client:
        await operator_login(client, operator_credential)
        headers = {"Content-Type": "application/json"}
        delivered = []

        async def stream():
            chunks = [b"x" * 1024] * 12 if kind == "streamed" else [b"x" * 4097]
            for chunk in chunks:
                delivered.append(len(chunk))
                yield chunk

        if kind == "declared":
            headers["Content-Length"] = "4097"
        elif kind == "misleading":
            headers["Content-Length"] = "2"
        result = await client.post("/incidents", content=stream(), headers=headers)
        assert result.status_code == 413
        assert result.json() == {
            "detail": "request body exceeds 4096 bytes",
            "code": "body_too_large",
        }
        assert (
            sum(delivered)
            == {"declared": 0, "missing": 4097, "misleading": 4097, "streamed": 5120}[
                kind
            ]
        )
        assert (await client.get("/incidents")).json() == []
        assert (await client.post("/incidents", json=BODY)).status_code == 201


async def test_pagination_order_and_complete_authorized_retrieval(
    m4_workspace, operator_credential, operator_login
):
    service = Incidents(m4_workspace)
    ids = [service.create(PAYMENT_ID_RENAME.id)["id"] for _ in range(27)]
    audit = f"/incidents/{ids[0]}/events"
    with service.store.transaction() as db:
        for number in range(51):
            event(db, ids[0], "TEST_EVENT", record=number)
    app = create_app(m4_workspace, operator_credential=operator_credential)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://127.0.0.1"
    ) as client:
        for route in ("/incidents", audit):
            assert (await client.get(route)).status_code == 401
        denied = await client.post("/incidents", content=b"x" * 5000)
        assert denied.status_code == 401
        await operator_login(client, operator_credential)

        first = await client.get("/incidents")
        original = first.json()
        assert len(original) == 25
        assert [row["id"] for row in original] == ids[::-1][:25]
        assert (await client.post("/incidents", json=BODY)).status_code == 201
        last = await client.get(
            "/incidents", params={"after": first.headers[NEXT_CURSOR]}
        )
        assert [row["id"] for row in last.json()] == ids[::-1][25:]
        assert NEXT_CURSOR not in last.headers

        for order in ("asc", "desc"):
            received = []
            query = {"limit": "25", "order": order}
            while True:
                page = await client.get(audit, params=query)
                assert page.status_code == 200
                assert len(page.json()) <= 25
                received.extend(item["sequence"] for item in page.json())
                if NEXT_CURSOR not in page.headers:
                    break
                query["after"] = page.headers[NEXT_CURSOR]
            assert received == sorted(range(1, 53), reverse=order == "desc")

        for route in (
            "/incidents?limit=101",
            "/incidents?limit=0",
            "/incidents?after=synthetic-sensitive-marker",
            f"/incidents?after={uuid4()}",
            f"{audit}?after=-1",
            f"{audit}?limit=26",
            f"{audit}?order=unknown",
        ):
            response = await client.get(route)
            assert response.status_code == 422
            assert "synthetic-sensitive-marker" not in response.text


async def test_exact_byte_limit_and_invalid_body_no_echo(
    m4_workspace, operator_credential, operator_login
):
    app = create_app(m4_workspace, operator_credential=operator_credential)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://127.0.0.1"
    ) as client:
        await operator_login(client, operator_credential)
        headers = {"Content-Type": "application/json"}
        rejected = await client.post(
            "/incidents", json={"scenario_id": "SYNTHETIC-SENSITIVE-MARKER"}
        )
        assert rejected.status_code == 422
        assert "SYNTHETIC-SENSITIVE-MARKER" not in rejected.text
        body = b'{"scenario_id":"payment-id-rename"}'
        exact = await client.post(
            "/incidents", content=body.ljust(4096), headers=headers
        )
        assert exact.status_code == 201, exact.text


async def test_repeated_mutation_history_has_bounded_preview_and_full_pages(
    m4_workspace, mock_m4_validation, operator_credential, operator_login
):
    service = Incidents(m4_workspace, runner=mock_m4_validation)
    identity = service.create(PAYMENT_ID_RENAME.id)["id"]
    service.analyze(identity)
    proposed = service.propose(identity)
    candidate = proposed["candidates"][0]
    ids = [str(uuid4()) for _ in range(28)]
    with service.store.transaction() as db:
        db.executemany(
            """INSERT INTO mutations (id, incident_id, candidate_id, kind, status,
                 original_snapshot, before_sha256, after_sha256,
                 incident_version, created_at, finished_at)
               VALUES (?, ?, ?, 'apply', 'ABORTED', ?, ?, ?, ?, ?, ?)""",
            [
                (
                    item,
                    identity,
                    candidate["id"],
                    b"snapshot",
                    "1" * 64,
                    "2" * 64,
                    proposed["version"],
                    proposed["created_at"],
                    proposed["updated_at"],
                )
                for item in ids
            ],
        )
    app = create_app(m4_workspace, operator_credential=operator_credential)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://127.0.0.1"
    ) as client:
        endpoint = f"/incidents/{identity}"
        assert (await client.get(f"{endpoint}/mutations")).status_code == 401
        await operator_login(client, operator_credential)
        detail = (await client.get(endpoint)).json()
        first = await client.get(f"{endpoint}/mutations")
        second = await client.get(
            f"{endpoint}/mutations", params={"after": first.headers[NEXT_CURSOR]}
        )
        actual = [row["id"] for response in (first, second) for row in response.json()]
        assert actual == sorted(ids, reverse=True)
        assert [row["id"] for row in detail["mutations"]] == actual[:25][::-1]
        assert NEXT_CURSOR not in second.headers
