from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict

app = FastAPI(
    title="Synthetic Payments Provider", version="2.0.0", docs_url=None, redoc_url=None
)
app.openapi_version = "3.0.3"


class PaymentV2(BaseModel):
    model_config = ConfigDict(extra="forbid")

    payment_id: str
    amount: int


@app.get("/payments/demo-001", operation_id="get_demo_payment")
def get_demo_payment() -> PaymentV2:
    return PaymentV2(payment_id="demo-001", amount=100)
