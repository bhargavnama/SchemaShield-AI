import json
from pathlib import Path, PurePosixPath
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from openapi_schema_validator import OAS30Validator
from openapi_spec_validator import OpenAPIV30SpecValidator

from demo.consumer.adapter import PAYMENT_PATH
from demo.providers import v1, v2
from schemashield.scenarios import PAYMENT_ID_RENAME

REPO_ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.anyio


@pytest.fixture(
    params=[
        (v1.app, PAYMENT_ID_RENAME.old_contract, "transaction_id"),
        (v2.app, PAYMENT_ID_RENAME.new_contract, "payment_id"),
    ],
    ids=["v1", "v2"],
)
def provider(request: pytest.FixtureRequest) -> tuple[FastAPI, dict[str, Any], str]:
    app: FastAPI
    contract_path: PurePosixPath
    id_field: str
    app, contract_path, id_field = request.param
    contract = json.loads((REPO_ROOT / contract_path).read_text(encoding="utf-8"))
    return app, contract, id_field


async def test_served_openapi_matches_valid_snapshot(
    provider: tuple[FastAPI, dict[str, Any], str],
) -> None:
    app, contract, _ = provider
    async with AsyncClient(
        transport=ASGITransport(app), base_url="http://testserver"
    ) as client:
        response = await client.get("/openapi.json")

    assert response.status_code == 200
    assert response.json() == contract
    assert contract["openapi"] == "3.0.3"
    OpenAPIV30SpecValidator(contract).validate()


async def test_provider_payment_matches_its_contract(
    provider: tuple[FastAPI, dict[str, Any], str],
) -> None:
    app, contract, id_field = provider
    async with AsyncClient(
        transport=ASGITransport(app), base_url="http://testserver"
    ) as client:
        response = await client.get(PAYMENT_PATH)

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    payment = response.json()
    assert payment == {id_field: "demo-001", "amount": 100}

    operation = contract["paths"][PAYMENT_PATH]["get"]
    schema = operation["responses"]["200"]["content"]["application/json"]["schema"]
    OAS30Validator(contract).evolve(schema=schema).validate(payment)
