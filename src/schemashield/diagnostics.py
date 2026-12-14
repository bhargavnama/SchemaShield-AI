"""Shared M2 diagnostics for the read-only analysis and repair commands."""

from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path

from demo.consumer.registry import OPERATION_ADAPTERS
from schemashield._validation_bundle import ADAPTER_PATH
from schemashield.comparison import Change, compare_contracts
from schemashield.contract_types import Contract
from schemashield.contracts import load_contract
from schemashield.impact import Impact, analyze_impacts, read_impact_source
from schemashield.scenarios import Scenario


@dataclass(frozen=True, slots=True)
class Diagnostic:
    old: Contract
    target: Contract
    changes: tuple[Change, ...]
    impacts: tuple[Impact, ...]
    source_sha256: str | None

    def report(self, scenario_id: str) -> dict[str, object]:
        return {
            "scenario_id": scenario_id,
            "old_contract": {
                "api_version": self.old.api_version,
                "sha256": self.old.sha256,
            },
            "new_contract": {
                "api_version": self.target.api_version,
                "sha256": self.target.sha256,
            },
            "changes": [asdict(change) for change in self.changes],
            "impacts": [asdict(impact) for impact in self.impacts],
            "requires_review": any(
                change.classification != "compatible" for change in self.changes
            ),
        }


def diagnose(workspace: Path, scenario: Scenario) -> Diagnostic:
    old = load_contract(Path(scenario.old_contract), workspace=workspace)
    target = load_contract(Path(scenario.new_contract), workspace=workspace)
    changes = compare_contracts(old, target)
    source = read_impact_source(workspace, ADAPTER_PATH)
    impacts = analyze_impacts(
        changes,
        workspace,
        OPERATION_ADAPTERS,
        contract=old,
        adapter_sources={ADAPTER_PATH: source},
    )
    return Diagnostic(
        old,
        target,
        changes,
        impacts,
        sha256(source).hexdigest() if isinstance(source, bytes) else None,
    )
