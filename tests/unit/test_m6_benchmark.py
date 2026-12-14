from pathlib import Path

from schemashield.benchmark import evaluate

ROOT = Path(__file__).resolve().parents[2]


def test_diagnostics_only_benchmark_matches_independent_labels() -> None:
    report = evaluate(ROOT, diagnostics_only=True)
    failures = [row["id"] for row in report["cases"] if False in row["score"].values()]
    assert report["passed"], failures
    assert report["environment"]["validation"] == "diagnostics_only"
    assert len(report["cases"]) == 28
    assert report["metrics"]["splits"]["holdout"] > 0
    assert report["metrics"]["local_model"] is None
    assert report["metrics"]["docker_validated_repairs"] is None
    assert report["metrics"]["docker_durations_ms"] == []
    assert report["metrics"]["net_fixture_snapshot_changes"]["numerator"] == 0
    assert report["metrics"]["unsafe_policy_probe_acceptances"]["numerator"] == 0
