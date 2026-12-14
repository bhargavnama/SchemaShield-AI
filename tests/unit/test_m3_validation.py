"""Docker runner unit tests. Mock Docker responses are never execution evidence."""

import json
import os
import sys
import time
from pathlib import Path

import pytest

from schemashield import validation as docker
from schemashield._validation_bundle import CANONICAL_PAYMENT
from schemashield.diagnostics import diagnose
from schemashield.policy import VerifiedCandidate, verify_candidate
from schemashield.repair import DeterministicRepairProvider, prepare_repair
from schemashield.scenarios import PAYMENT_ID_RENAME

ROOT = Path(__file__).resolve().parents[2]
CONTAINER_ID = "f" * 64
IMAGE_ID = "sha256:" + "a" * 64
IDENTITY = {"CANDIDATE": "c" * 64, "BUNDLE": "b" * 64}


@pytest.fixture
def candidate() -> VerifiedCandidate:
    scenario = PAYMENT_ID_RENAME
    context = prepare_repair(ROOT, scenario, diagnose(ROOT, scenario))
    proposed = DeterministicRepairProvider().propose(context, 1)
    assert proposed is not None
    return verify_candidate(ROOT, context, proposed)


def test_subprocess_output_is_drained_and_bounded() -> None:
    completed = docker._command(
        [sys.executable, "-c", "print('x' * 80000)"],
        time.monotonic() + 5,
        {},
    )
    assert completed.code == 0
    assert completed.truncated is True
    assert len(completed.output) == 65536


def test_subprocess_timeout_terminates_client() -> None:
    started = time.monotonic()
    completed = docker._command(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        started + 0.1,
        {},
    )
    assert completed.timed_out
    assert completed.code is None
    assert time.monotonic() - started < 3


def test_no_docker_never_attempts_a_subprocess(
    monkeypatch: pytest.MonkeyPatch, candidate: VerifiedCandidate, m4_workspace: Path
) -> None:
    monkeypatch.setattr(docker, "_docker_binary", lambda: None)
    monkeypatch.setattr(
        docker, "_command", lambda *_: pytest.fail("unexpected subprocess")
    )
    result = docker.DockerRunner().validate(m4_workspace, candidate)
    assert result.status == "unavailable"
    assert "CLI is missing" in result.detail


def test_inaccessible_daemon_never_creates_a_container(
    monkeypatch: pytest.MonkeyPatch, candidate: VerifiedCandidate, m4_workspace: Path
) -> None:
    monkeypatch.setattr(docker, "_docker_binary", lambda: "/mock/docker")
    calls = []

    def cli(args, _deadline, _env):
        calls.append(args[5:])
        return docker._Completed(1, b"permission denied at unix socket")

    monkeypatch.setattr(docker, "_command", cli)
    result = docker.DockerRunner().validate(m4_workspace, candidate)
    assert result.status == "unavailable"
    assert [args[:2] for args in calls] == [["image", "inspect"]]
    assert not result.log
    assert "inspect the trusted validation image" in result.detail


def _inspect_json(source: str) -> dict:
    return {
        "Image": IMAGE_ID,
        "Path": docker.ENTRYPOINT[0],
        "Args": docker.ENTRYPOINT[1:],
        "Config": {"User": "65532:65532"},
        "HostConfig": {
            "NetworkMode": "none",
            "ReadonlyRootfs": True,
            "Privileged": False,
            "CapDrop": ["ALL"],
            "SecurityOpt": ["no-new-privileges"],
            "NanoCpus": 1_000_000_000,
            "Memory": 268435456,
            "MemorySwap": 268435456,
            "PidsLimit": 64,
            "CgroupnsMode": "private",
            "IpcMode": "none",
            "Init": True,
            "AutoRemove": True,
            "LogConfig": {"Type": "none"},
            "Tmpfs": {"/tmp": "rw,noexec,nosuid,nodev,size=16777216,mode=1777"},
        },
        "Mounts": [
            {
                "Type": "bind",
                "Source": source,
                "Destination": "/candidate/adapter.py",
                "RW": False,
            }
        ],
    }


@pytest.mark.parametrize(
    ("failure", "expected", "started"),
    [
        ("timeout", "timeout", True),
        ("cleanup", "cleanup_failed", True),
        ("isolation", "isolation_error", False),
        ("create_timeout", "timeout", False),
        ("interrupt", None, True),
    ],
)
def test_mock_docker_timeout_or_rejection_cleans_up(
    monkeypatch: pytest.MonkeyPatch,
    candidate: VerifiedCandidate,
    failure: str,
    expected: str | None,
    started: bool,
    m4_workspace: Path,
) -> None:
    monkeypatch.setattr(docker, "_docker_binary", lambda: "/mock/docker")
    monkeypatch.setenv("DOCKER_HOST", "tcp://external.invalid:2375")
    monkeypatch.setenv("API_TOKEN", "do-not-pass")
    calls = []
    source = ""
    name = ""
    labels = {}

    def cli(args, deadline, env, **kwargs):
        nonlocal source, name, labels
        assert args[3:5][0] == "--host" and args[4].startswith("unix://")
        assert set(env) == {"PATH", "HOME"}
        action = tuple(args[5:7])
        calls.append((action, deadline))
        if action == ("image", "inspect"):
            return docker._Completed(
                0,
                json.dumps(
                    {
                        "Id": IMAGE_ID,
                        "Os": "linux",
                        "Architecture": "arm64",
                        "Config": {
                            "Labels": {"org.schemashield.validation": "m3"},
                            "Entrypoint": docker.ENTRYPOINT,
                        },
                    }
                ).encode(),
            )
        if action == ("container", "create"):
            name = args[args.index("--name") + 1]
            labels = dict(
                args[index + 1].split("=", 1)
                for index, arg in enumerate(args)
                if arg == "--label"
            )
            assert kwargs["pass_fds"]
            (mount,) = [arg for arg in args if arg.startswith("type=bind,src=")]
            source = mount.split(",")[1].removeprefix("src=")
            assert Path(source).read_bytes() == candidate.proposal.content
            assert os.stat(source).st_mode & 0o777 == 0o444
            assert args[-1] == IMAGE_ID and "--pull=never" in args and "--rm" in args
            return (
                docker._Completed(None, timed_out=True)
                if failure == "create_timeout"
                else docker._Completed(0, CONTAINER_ID.encode())
            )
        if action == ("container", "inspect"):
            info = _inspect_json(source)
            info.update(Id=CONTAINER_ID, Name="/" + name)
            info["Config"]["Labels"] = labels
            if failure == "isolation":
                info["Mounts"][0]["RW"] = True
            return docker._Completed(0, json.dumps(info).encode())
        if action == ("container", "start"):
            if failure == "interrupt":
                raise KeyboardInterrupt
            return docker._Completed(None, timed_out=True)
        if action == ("container", "ls"):
            return docker._Completed(0, CONTAINER_ID.encode())
        assert action == ("container", "rm") and args[-2:] == ["--force", CONTAINER_ID]
        if failure == "cleanup":
            return docker._Completed(1, b"daemon dropped")
        return docker._Completed(0)

    monkeypatch.setattr(docker, "_command", cli)
    if failure == "interrupt":
        with pytest.raises(KeyboardInterrupt):
            docker.DockerRunner().validate(m4_workspace, candidate)
    else:
        result = docker.DockerRunner().validate(m4_workspace, candidate)
        assert result.status == expected
        assert result.cleanup_confirmed is (failure != "cleanup")
    assert (("container", "start") in [action for action, _ in calls]) is started
    assert ("container", "rm") in [action for action, _ in calls]
    if failure == "cleanup":
        assert Path(source).exists()
        import shutil

        shutil.rmtree(Path(source).parent)
    else:
        assert not Path(source).exists()


def _harness_report() -> dict:
    demo = json.loads((ROOT / "docs/m3-demo.json").read_text())["attempts"][0][
        "validation"
    ]
    tests = demo["tests"]
    tests[-3]["evidence"] = {"payment": CANONICAL_PAYMENT}
    tests[-2]["evidence"] = {"error": "KeyError", "args": ["transaction_id"]}
    tests[-1]["evidence"] = {"payment": CANONICAL_PAYMENT}
    return {
        "mode": "candidate",
        "candidate_sha256": IDENTITY["CANDIDATE"],
        "test_bundle_sha256": IDENTITY["BUNDLE"],
        "isolation": demo["isolation"]["runtime"],
        "tests": tests,
    }


@pytest.mark.parametrize("key", ["test_bundle_sha256", "candidate_sha256"])
def test_mismatched_harness_evidence_is_never_accepted(key: str) -> None:
    report = _harness_report()
    report[key] = "tampered"
    result = docker._Completed(0, json.dumps(report).encode())
    assert docker._evidence(result, IDENTITY)[0] == "integrity_error"


def test_structured_candidate_test_failure_is_distinct_from_harness_failure() -> None:
    report = _harness_report()
    report["tests"][-1]["passed"] = False
    assert (
        docker._evidence(docker._Completed(20, json.dumps(report).encode()), IDENTITY)[
            0
        ]
        == "tests_failed"
    )
    report["tests"][0]["passed"] = False
    assert (
        docker._evidence(docker._Completed(21, json.dumps(report).encode()), IDENTITY)[
            0
        ]
        == "integrity_error"
    )
