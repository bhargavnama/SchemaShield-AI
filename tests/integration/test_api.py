import pytest
from httpx import ASGITransport, AsyncClient

from schemashield.api import app

pytestmark = pytest.mark.anyio


async def test_health_reports_ok() -> None:
    async with AsyncClient(
        transport=ASGITransport(app), base_url="http://127.0.0.1"
    ) as client:
        response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_scenario_registry_exposes_ids_and_labels() -> None:
    async with AsyncClient(
        transport=ASGITransport(app), base_url="http://127.0.0.1"
    ) as client:
        response = await client.get("/scenarios")

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": "payment-id-rename",
            "label": "Provider renames transaction_id to payment_id",
        }
    ]
