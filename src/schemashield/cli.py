"""Run read-only diagnostics and isolated repair validation."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from schemashield.benchmark import evaluate
from schemashield.benchmark_fixtures import prepare_holdout
from schemashield.contracts import ContractError
from schemashield.diagnostics import diagnose
from schemashield.local_model import MODEL, OPTIONS, OllamaRepairProvider
from schemashield.scenarios import SCENARIOS, Scenario
from schemashield.validation import DockerRunner
from schemashield.workflow import run_repair


def analyze_scenario(workspace: Path, scenario: Scenario) -> dict[str, object]:
    return diagnose(workspace, scenario).report(scenario.id)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    analyze = commands.add_parser(
        "analyze", help="compare contracts and inspect the adapter"
    )
    repair = commands.add_parser(
        "repair", help="plan and validate a candidate inside Docker"
    )
    benchmark = commands.add_parser(
        "benchmark", help="evaluate the labeled fixture corpus"
    )
    benchmark.add_argument(
        "--ollama", action="store_true", help="compare using a cached local model"
    )
    benchmark.add_argument(
        "--diagnostics-only",
        action="store_true",
        help="score analysis and policy without Docker",
    )
    commands.add_parser(
        "prepare-benchmark-holdout",
        help="prepare the trusted alternate Docker build context",
    )
    recover = commands.add_parser(
        "recover-validation", help="reconcile interrupted Docker validation resources"
    )
    recover.add_argument("--workspace", type=Path, default=Path.cwd())
    scenarios = {scenario.id: scenario for scenario in SCENARIOS}
    analyze.add_argument("scenario", choices=scenarios)
    repair.add_argument("scenario", choices=scenarios)
    repair.add_argument(
        "--provider", choices=("deterministic", "ollama"), default="deterministic"
    )
    args = parser.parse_args()
    workspace = Path.cwd()
    if args.command == "recover-validation":
        result = DockerRunner().recover(args.workspace)
        print(json.dumps(asdict(result), sort_keys=True))
        if not result.confirmed:
            raise SystemExit(1)
        return
    if args.command == "prepare-benchmark-holdout":
        print(prepare_holdout(workspace))
        return
    if args.command == "benchmark":
        if args.ollama and args.diagnostics_only:
            parser.error("the model comparison requires Docker validation")
        report = evaluate(
            workspace, diagnostics_only=args.diagnostics_only, local_model=args.ollama
        )
        print(json.dumps(report, indent=2, sort_keys=True))
        if report["exit_code"]:
            raise SystemExit(report["exit_code"])
        return
    try:
        scenario = scenarios[args.scenario]
        if args.command == "analyze":
            report = analyze_scenario(workspace, scenario)
        else:
            model = OllamaRepairProvider() if args.provider == "ollama" else None
            report = run_repair(workspace, scenario, provider=model)
            if model is not None:
                report["model"] = {
                    "model": MODEL,
                    "options": OPTIONS,
                    "inference": [asdict(run) for run in model.runs],
                }
    except ContractError as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, sort_keys=True))
    if args.command == "repair" and report["status"] != "ready_for_human_review":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
