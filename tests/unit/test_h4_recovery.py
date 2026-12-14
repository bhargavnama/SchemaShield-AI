"""Synthetic daemon responses for recovery states and ownership boundaries."""

import json
from pathlib import Path

import pytest

from schemashield import validation
from schemashield.validation_recovery import ResourceJournal
from schemashield.workspace import validation_lock

IMAGE = "sha256:" + "a" * 64
CONTAINER = "b" * 64


@pytest.mark.parametrize(
    "state", ["before_create", "already_removed", "daemon_down", "unconfirmed"]
)
def test_recovery_states(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, state: str):
    with validation_lock(tmp_path) as (directory, _):
        journal = ResourceJournal(tmp_path, directory)
        resource = journal.prepare()
        if state != "before_create":
            resource = journal.creating(resource, IMAGE)
            if state != "unconfirmed":
                resource = journal.created(resource, CONTAINER)
    monkeypatch.setattr(validation, "_docker_binary", lambda: "/mock/docker")

    def command(args, *_):
        if state == "before_create":
            pytest.fail("prepared attempt must not query Docker")
        if args[5:7] == ["container", "inspect"]:
            return validation._Completed(1, b"synthetic daemon error")
        assert args[5:7] == ["container", "ls"]
        assert args[-1] == (
            f"name=^/{resource.name}$" if state == "unconfirmed" else f"id={CONTAINER}"
        )
        return validation._Completed(1 if state == "daemon_down" else 0)

    monkeypatch.setattr(validation, "_command", command)
    runner = validation.DockerRunner()
    try:
        recovered = runner.recover(tmp_path)
        expected = {
            "before_create": "absent",
            "already_removed": "absent",
            "daemon_down": "unavailable",
            "unconfirmed": "pending",
        }
        assert recovered.status == expected[state]
        assert recovered.attempt_id == resource.attempt_id
        if state == "daemon_down":
            monkeypatch.setattr(
                validation,
                "_command",
                lambda args, *_: validation._Completed(
                    int(args[5:7] == ["container", "inspect"])
                ),
            )
            assert runner.recover(tmp_path).status == "absent"
        if state != "unconfirmed":
            assert runner.recover(tmp_path).status == "idle"
            assert not resource.directory.exists()
    finally:
        if resource.directory.exists():
            with validation_lock(tmp_path) as (directory, _):
                ResourceJournal(tmp_path, directory).finish(resource)


@pytest.mark.parametrize(
    "mismatch", ["generic", "workspace", "attempt", "container", "mount"]
)
def test_deletion_requires_inspected_exact_ownership(tmp_path, monkeypatch, mismatch):
    with validation_lock(tmp_path) as (directory, _):
        journal = ResourceJournal(tmp_path, directory)
        resource = journal.created(
            journal.creating(journal.prepare(), IMAGE), CONTAINER
        )
    monkeypatch.setattr(validation, "_docker_binary", lambda: "/mock/docker")
    report = {
        "Name": "/" + resource.name,
        "Id": CONTAINER,
        "Image": IMAGE,
        "Config": {"Labels": resource.labels},
        "Mounts": [
            {
                "Type": "bind",
                "Source": str(resource.source),
                "Destination": "/candidate/adapter.py",
            }
        ],
    }
    if mismatch == "generic":
        report["Config"]["Labels"] = {"org.schemashield.validation": "m3"}
    elif mismatch in {"workspace", "attempt"}:
        report["Config"]["Labels"][f"org.schemashield.validation.{mismatch}"] = "other"
    elif mismatch == "container":
        report["Id"] = "d" * 64
    else:
        report["Mounts"][0]["Source"] = "/tmp/other/adapter.py"

    def command(args, *_):
        assert args[5:7] == ["container", "inspect"]
        return validation._Completed(0, json.dumps(report).encode())

    monkeypatch.setattr(validation, "_command", command)
    try:
        assert validation.DockerRunner().recover(tmp_path).status == "mismatch"
    finally:
        with validation_lock(tmp_path) as (directory, _):
            ResourceJournal(tmp_path, directory).finish(resource)


def test_active_lock_and_wrong_workspace_never_query_docker(tmp_path, monkeypatch):
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    monkeypatch.setattr(
        validation, "_command", lambda *_: pytest.fail("unexpected Docker")
    )
    runner = validation.DockerRunner()
    with validation_lock(first) as (directory, _):
        journal = ResourceJournal(first, directory)
        resource = journal.prepare()
        try:
            assert runner.recover(first).status == "active"
            assert runner.recover(second).status == "idle"
            relative = ".schemashield/validation-resource.json"
            (second / relative).write_bytes((first / relative).read_bytes())
            (second / relative).chmod(0o600)
            assert runner.recover(second).status == "storage_error"
            assert resource.directory.exists()
        finally:
            journal.finish(resource)
