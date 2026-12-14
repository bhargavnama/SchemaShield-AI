import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_demo_localizes_legacy_access_through_cli() -> None:
    process = subprocess.run(
        [
            sys.executable,
            "-c",
            "import runpy, sys; "
            "runpy.run_module('schemashield.cli', run_name='__main__'); "
            "assert 'demo.consumer.adapter' not in sys.modules",
            "analyze",
            "payment-id-rename",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=10,
        check=True,
    )
    report = json.loads(process.stdout)
    assert report["requires_review"] is True
    assert report["scenario_id"] == "payment-id-rename"
    assert report["old_contract"]["api_version"] == "1.0.0"
    assert report["new_contract"]["api_version"] == "2.0.0"
    added, removed = report["changes"]
    assert (added["kind"], added["field"]) == ("response_field_added", ["payment_id"])
    assert (removed["kind"], removed["classification"], removed["field"]) == (
        "response_field_removed",
        "breaking",
        ["transaction_id"],
    )
    assert (
        removed["old_pointer"]
        == "/components/schemas/PaymentV1/properties/transaction_id"
    )
    assert (removed["operation"], removed["status"], removed["media_type"]) == (
        ["GET", "/payments/demo-001"],
        "200",
        "application/json",
    )
    assert report["impacts"] == [
        {
            "change_id": added["id"],
            "status": "unknown",
            "relative_path": None,
            "line": None,
            "expression": None,
            "reason": "unsupported_impact_kind",
            "evidence": "This change requires consumer review",
        },
        {
            "change_id": removed["id"],
            "status": "observed",
            "relative_path": "demo/consumer/adapter.py",
            "line": 18,
            "expression": 'payload["transaction_id"]',
            "reason": "literal_dictionary_subscript",
            "evidence": (
                "Literal key read from GET /payments/demo-001 JSON with one declared "
                "response representation (200 application/json)"
            ),
        },
    ]
