from collections.abc import Mapping
from types import MappingProxyType

# Keep the registry independent of the source being inspected.
PAYMENT_PATH = "/payments/demo-001"

OPERATION_ADAPTERS: Mapping[tuple[str, str], str] = MappingProxyType(
    {("GET", PAYMENT_PATH): "demo/consumer/adapter.py"}
)
