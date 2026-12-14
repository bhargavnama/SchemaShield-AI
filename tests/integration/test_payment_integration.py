from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from demo.consumer.adapter import PAYMENT_PATH, get_payment
from demo.consumer.registry import OPERATION_ADAPTERS
from demo.providers import v1, v2

REPO_ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.anyio


async def test_v1_returns_canonical_payment() -> None:
    async with AsyncClient(
        transport=ASGITransport(v1.app), base_url="http://testserver"
    ) as client:
        payment = await get_payment(client)

    assert payment == {"transaction_id": "demo-001", "amount": 100}


async def test_v2_breaks_legacy_adapter_on_transaction_id() -> None:
    async with AsyncClient(
        transport=ASGITransport(v2.app), base_url="http://testserver"
    ) as client:
        with pytest.raises(KeyError) as exc_info:
            await get_payment(client)

    assert exc_info.value.args == ("transaction_id",)


def test_operation_registry_points_to_adapter_for_both_versions() -> None:
    assert OPERATION_ADAPTERS == {("GET", PAYMENT_PATH): "demo/consumer/adapter.py"}
    for (method, path), adapter_path in OPERATION_ADAPTERS.items():
        assert (REPO_ROOT / adapter_path).is_file()
        assert method.lower() in v1.app.openapi()["paths"][path]
        assert method.lower() in v2.app.openapi()["paths"][path]
