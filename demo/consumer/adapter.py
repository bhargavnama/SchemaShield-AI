from typing import TypedDict

import httpx

PAYMENT_PATH = "/payments/demo-001"


class Payment(TypedDict):
    transaction_id: str
    amount: int


async def get_payment(client: httpx.AsyncClient) -> Payment:
    """Read a synthetic provider payment and return the canonical fields."""
    response = await client.get(PAYMENT_PATH)
    response.raise_for_status()
    payload = response.json()
    return {"transaction_id": payload["transaction_id"], "amount": payload["amount"]}
