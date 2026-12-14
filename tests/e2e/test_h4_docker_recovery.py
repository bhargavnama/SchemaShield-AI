"""Real process interruption against disposable validation containers."""

import json
import os
import signal
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

import pytest

from schemashield.incidents import Incidents
from schemashield.scenarios import PAYMENT_ID_RENAME
from schemashield.validation import IMAGE, DockerRunner, _docker_binary, _docker_prefix

pytestmark = pytest.mark.skipif(
    os.environ.get("SCHEMASHIELD_REAL_DOCKER") != "1",
    reason="set SCHEMASHIELD_REAL_DOCKER=1 with the trusted local image built",
)

_CHILD = """
import json
import os
import signal
import sys
from pathlib import Path
from schemashield import validation
from schemashield.incidents import Incidents

workspace, incident, phase = sys.argv[1:]
real = validation._command

def interrupted(args, *rest, **options):
    action = args[5:7]
    if phase == "running" and action == ["container", "start"]:
        detached = [arg for arg in args if arg != "--attach"]
        result = real(detached, *rest, **options)
        inspect = [*args[:5], "container", "inspect", "--format", "{{.State.Status}}"]
        probe = real([*inspect, args[-1]], *rest)
        assert result.code == probe.code == 0 and probe.output.strip() == b"running"
        print(probe.output.decode().strip(), flush=True)
        os.kill(os.getpid(), signal.SIGKILL)
    result = real(args, *rest, **options)
    if phase == "created" and action == ["container", "create"]:
        assert result.code == 0, result.output
        print(result.output.decode().strip(), flush=True)
        os.kill(os.getpid(), signal.SIGKILL)
    if phase == "executed" and action == ["container", "start"]:
        assert result.code == 0, result.output
        print(json.loads(result.output)["mode"], flush=True)
        os.kill(os.getpid(), signal.SIGKILL)
    return result

validation._command = interrupted
Incidents(Path(workspace)).validate(incident)
"""


@pytest.fixture
def docker_cli(tmp_path):
    binary = _docker_binary()
    assert binary is not None
    config = tmp_path / "isolated-docker-cli"
    config.mkdir()

    def run(*arguments):
        return subprocess.check_output(
            [*_docker_prefix(binary, config), *arguments],
            text=True,
            env={"PATH": os.defpath, "HOME": str(config)},
            timeout=20,
        ).strip()

    return run


def _containers(docker_cli) -> set[str]:
    return set(
        docker_cli("container", "ls", "--all", "--no-trunc", "--quiet").splitlines()
    )


@pytest.fixture
def unrelated_container(docker_cli):
    identity = docker_cli(
        "container",
        "create",
        "--pull=never",
        "--name",
        f"schemashield-h4-decoy-{uuid4().hex}",
        "--label",
        "org.schemashield.validation=m3",
        IMAGE,
    )
    try:
        yield identity
    finally:
        assert docker_cli("container", "rm", identity) == identity


@pytest.mark.parametrize("phase", ["created", "running", "executed"])
def test_interrupted_docker_process_is_reconciled(
    m4_workspace: Path, phase: str, docker_cli, unrelated_container
) -> None:
    before = _containers(docker_cli)
    assert unrelated_container in before
    runner = DockerRunner()
    service = Incidents(m4_workspace)
    created = service.create(PAYMENT_ID_RENAME.id)
    incident_id = created["id"]
    service.analyze(incident_id)
    service.propose(incident_id)
    adapter = m4_workspace / "demo/consumer/adapter.py"
    original = adapter.read_bytes()
    path = m4_workspace / ".schemashield/validation-resource.json"
    try:
        child = subprocess.run(
            [sys.executable, "-c", _CHILD, str(m4_workspace), incident_id, phase],
            capture_output=True,
            text=True,
            timeout=75,
        )
        assert child.returncode == -signal.SIGKILL, child.stderr
        intent = json.loads(path.read_bytes())
        if phase == "created":
            assert intent["container_id"] is None
            container_id = child.stdout.strip()
            assert container_id not in before
            assert (
                docker_cli(
                    "container",
                    "inspect",
                    "--format",
                    "{{.State.Status}}",
                    container_id,
                )
                == "created"
            )
        else:
            assert child.stdout.strip() == (
                "running" if phase == "running" else "candidate"
            )
        restarted = Incidents(m4_workspace)
        state = restarted.detail(incident_id)
        interrupted = restarted.events(incident_id)[-1]
        assert state["state"] == "FAILED"
        assert state["repair_attempts"][0]["status"] == "INTERRUPTED"
        assert not state["approval"] and state["mutations"] == []
        assert state["candidates"][0]["validation"] is None
        assert interrupted["event_type"] == "VALIDATION_INTERRUPTED"
        recovery = interrupted["payload"]["resource_recovery"]
        assert recovery["status"] in {"removed", "absent"}
        assert recovery["attempt_id"] == intent["attempt_id"]
        print(f"phase={phase} child={child.returncode} recovery={recovery['status']}")
        assert not path.exists()
        assert adapter.read_bytes() == original
        assert asdict(runner.recover(m4_workspace)) == {
            "status": "idle",
            "attempt_id": None,
        }
        assert _containers(docker_cli) == before
    finally:
        assert runner.recover(m4_workspace).confirmed
