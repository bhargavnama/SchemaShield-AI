"""Registry of bundled synthetic scenarios."""

from dataclasses import dataclass
from pathlib import PurePosixPath


@dataclass(frozen=True, slots=True)
class Scenario:
    id: str
    label: str
    old_contract: PurePosixPath
    new_contract: PurePosixPath


PAYMENT_ID_RENAME = Scenario(
    id="payment-id-rename",
    label="Provider renames transaction_id to payment_id",
    old_contract=PurePosixPath("demo/providers/contracts/v1.json"),
    new_contract=PurePosixPath("demo/providers/contracts/v2.json"),
)
SCENARIOS = (PAYMENT_ID_RENAME,)
