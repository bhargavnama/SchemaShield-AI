from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict

app = FastAPI(
    title="Synthetic Payments Provider", version="1.0.0", docs_url=None, redoc_url=None
)
app.openapi_version = "3.0.3"


class PaymentV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transaction_id: str
    amount: int


@app.get("/payments/demo-001", operation_id="get_demo_payment")
def get_demo_payment() -> PaymentV1:
    return PaymentV1(transaction_id="demo-001", amount=100)
