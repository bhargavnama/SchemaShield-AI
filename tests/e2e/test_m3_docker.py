"""Real Docker tests, enabled explicitly with SCHEMASHIELD_REAL_DOCKER=1."""

import os
import shutil
from hashlib import sha256
from pathlib import Path

import pytest

from schemashield._validation_bundle import ADAPTER_PATH, BUNDLE_FILES, TEST_NAMES
from schemashield.repair import HINT_PATH
from schemashield.scenarios import PAYMENT_ID_RENAME
from schemashield.workflow import run_repair

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(
    os.environ.get("SCHEMASHIELD_REAL_DOCKER") != "1",
    reason="set SCHEMASHIELD_REAL_DOCKER=1 with the trusted local image built",
)


def test_candidate_v2_runs_in_real_isolated_container(m4_workspace: Path) -> None:
    adapter = m4_workspace / ADAPTER_PATH
    original = adapter.read_bytes()
    report = run_repair(m4_workspace, PAYMENT_ID_RENAME)
    assert report["status"] == "ready_for_human_review", report
    (attempt,) = report["attempts"]
    validation = attempt["validation"]
    assert validation["exit_code"] == 0
    assert validation["cleanup_confirmed"] is True
    assert validation["duration_ms"] <= 60000
    assert validation["candidate_sha256"] == attempt["candidate"]["candidate_sha256"]
    assert tuple(case["name"] for case in validation["tests"]) == TEST_NAMES
    assert all(case["passed"] for case in validation["tests"])
    assert validation["tests"][-2]["evidence"] == {
        "error": "KeyError",
        "args": ["transaction_id"],
    }
    assert validation["tests"][-1]["evidence"] == {
        "payment": {"transaction_id": "demo-001", "amount": 100}
    }
    isolation = validation["isolation"]
    assert (isolation["network"], isolation["user"], isolation["read_only_root"]) == (
        "none",
        "65532:65532",
        True,
    )
    assert isolation["privileged"] is False
    assert isolation["auto_remove"] is True
    assert isolation["dropped_capabilities"] == ["ALL"]
    assert isolation["security_options"] == ["no-new-privileges"]
    assert isolation["nano_cpus"] == 1_000_000_000
    assert isolation["memory_bytes"] == 268435456
    assert isolation["pids_limit"] == 64
    assert isolation["candidate_mount"]["read_only"] is True
    assert isolation["runtime"]["no_new_privileges"] is True
    assert isolation["runtime"]["seccomp_mode"] == 2
    assert isolation["runtime"]["active_network_interfaces"] == ["lo"]
    assert set(isolation["runtime"]["routed_network_interfaces"]) <= {"lo"}
    assert report["live_adapter_unchanged"] is True
    assert report["final_live_adapter_sha256"] == sha256(original).hexdigest()
    assert adapter.read_bytes() == original


def test_real_container_rejects_stale_test_bundle_before_adapter_checks(
    tmp_path: Path,
) -> None:
    for relative in (*BUNDLE_FILES, HINT_PATH):
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / relative, target)
    harness = tmp_path / "validation/harness.py"
    harness.write_bytes(harness.read_bytes() + b"\n# different workspace test bundle\n")

    report = run_repair(tmp_path, PAYMENT_ID_RENAME)
    assert report["status"] == "integrity_error", report
    (attempt,) = report["attempts"]
    validation = attempt["validation"]
    assert validation["exit_code"] == 21
    assert "test bundle hash mismatch" in validation["detail"]
    assert validation["log"] == ""
    assert validation["tests"] == ()
    assert validation["cleanup_confirmed"] is True
    assert report["live_adapter_unchanged"] is True
