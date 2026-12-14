"""Durable ownership and bounded reconciliation for one Docker attempt."""

import json
import os
import re
import shutil
import stat
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from hashlib import sha256
from pathlib import Path
from typing import Literal, Protocol
from uuid import uuid4

from schemashield.workspace import _check_file, _check_private

_JOURNAL = "validation-resource.json"
_PENDING = ".validation-resource.tmp"
_LABEL = "org.schemashield.validation"
_CONTAINER_ID = re.compile(r"[0-9a-f]{64}")
_IMAGE_ID = re.compile(r"sha256:[0-9a-f]{64}")
MOUNT_TARGET = "/candidate/adapter.py"
_CREATE_GRACE_SECONDS = 60
RecoveryStatus = Literal[
    "idle",
    "active",
    "removed",
    "absent",
    "unavailable",
    "mismatch",
    "pending",
    "storage_error",
]


class CommandResult(Protocol):
    @property
    def code(self) -> int | None: ...
    @property
    def output(self) -> bytes: ...
    @property
    def truncated(self) -> bool: ...


@dataclass(frozen=True, slots=True)
class Recovery:
    status: RecoveryStatus
    attempt_id: str | None = None

    @property
    def confirmed(self) -> bool:
        return self.status in {"idle", "removed", "absent"}


@dataclass(frozen=True, slots=True)
class Resource:
    schema_version: int
    workspace_id: str
    attempt_id: str
    image: str | None = None
    create_deadline: int | None = None
    container_id: str | None = None

    @property
    def name(self) -> str:
        return f"schemashield-validation-{self.attempt_id}"

    @property
    def directory(self) -> Path:
        return Path("/tmp").resolve() / self.name

    @property
    def source(self) -> Path:
        return self.directory / "adapter.py"

    @property
    def labels(self) -> dict[str, str]:
        return {
            f"{_LABEL}.workspace": self.workspace_id,
            f"{_LABEL}.attempt": self.attempt_id,
        }

    def owns(self, info: dict) -> bool:
        try:
            labels = info["Config"]["Labels"]
            return (
                self.image is not None
                and info["Name"] == "/" + self.name
                and info["Image"] == self.image
                and _CONTAINER_ID.fullmatch(info["Id"]) is not None
                and self.container_id in {None, info["Id"]}
                and all(labels[key] == value for key, value in self.labels.items())
                and any(
                    mount["Type"] == "bind"
                    and mount["Destination"] == MOUNT_TARGET
                    and mount["Source"] == str(self.source)
                    for mount in info["Mounts"]
                )
            )
        except (KeyError, TypeError):
            return False


class ResourceJournal:
    def __init__(self, workspace: Path, runtime: int) -> None:
        root = workspace.stat(follow_symlinks=False)
        self.workspace_id = sha256(
            os.fsencode(workspace.resolve()) + f"\0{root.st_dev}:{root.st_ino}".encode()
        ).hexdigest()
        self.runtime = runtime

    def load(self) -> Resource | None:
        # A crash before the atomic publish leaves only this bounded staging file.
        self._unlink(_PENDING)
        try:
            fd = os.open(
                _JOURNAL,
                os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                dir_fd=self.runtime,
            )
        except FileNotFoundError:
            return None
        with os.fdopen(fd, "rb") as stream:
            _check_file(os.fstat(stream.fileno()))
            data = stream.read(1025)
        if len(data) > 1024:
            raise ValueError("validation recovery record exceeds its size limit")
        resource = Resource(**json.loads(data))
        if (
            type(resource.schema_version) is not int
            or resource.schema_version != 1
            or resource.workspace_id != self.workspace_id
            or not re.fullmatch(r"[0-9a-f]{32}", resource.attempt_id)
            or (resource.image is None) != (resource.create_deadline is None)
            or (
                resource.image is not None
                and (
                    not _IMAGE_ID.fullmatch(resource.image)
                    or type(resource.create_deadline) is not int
                    or not 0 < resource.create_deadline < 2**40
                )
            )
            or (
                resource.container_id is not None
                and (
                    resource.image is None
                    or not _CONTAINER_ID.fullmatch(resource.container_id)
                )
            )
        ):
            raise ValueError("invalid validation recovery identity")
        return resource

    def _unlink(self, name: str) -> None:
        try:
            os.unlink(name, dir_fd=self.runtime)
        except FileNotFoundError:
            pass

    def save(self, resource: Resource) -> None:
        fd = os.open(
            _PENDING,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o600,
            dir_fd=self.runtime,
        )
        with os.fdopen(fd, "w") as stream:
            json.dump(asdict(resource), stream, separators=(",", ":"))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(_PENDING, _JOURNAL, src_dir_fd=self.runtime, dst_dir_fd=self.runtime)
        os.fsync(self.runtime)

    def prepare(self) -> Resource:
        resource = Resource(1, self.workspace_id, uuid4().hex)
        self.save(resource)
        resource.directory.mkdir(mode=0o700)
        (resource.directory / "docker-config").mkdir(mode=0o700)
        return resource

    def creating(self, resource: Resource, image: str) -> Resource:
        resource = replace(
            resource,
            image=image,
            create_deadline=int(time.time()) + _CREATE_GRACE_SECONDS,
        )
        self.save(resource)
        return resource

    def created(self, resource: Resource, container_id: str) -> Resource:
        if not _CONTAINER_ID.fullmatch(container_id):
            raise ValueError("Docker returned an invalid container identifier")
        resource = replace(resource, container_id=container_id)
        self.save(resource)
        return resource

    def finish(self, resource: Resource) -> None:
        try:
            info = resource.directory.lstat()
        except FileNotFoundError:
            pass
        else:
            _check_private(info)
            if not stat.S_ISDIR(info.st_mode):
                raise ValueError("invalid validation staging path")
            shutil.rmtree(resource.directory)
        self._unlink(_JOURNAL)
        os.fsync(self.runtime)


def _absence(
    resource: Resource, command: Callable[[list[str]], CommandResult]
) -> RecoveryStatus:
    # A successful exact lookup distinguishes absence from daemon or CLI failure.
    identity_filter = (
        f"id={resource.container_id}"
        if resource.container_id is not None
        else f"name=^/{resource.name}$"
    )
    listed = command(
        [
            "container",
            "ls",
            "--all",
            "--no-trunc",
            "--format",
            "{{.ID}}",
            "--filter",
            identity_filter,
        ]
    )
    if listed.code != 0 or listed.truncated:
        return "unavailable"
    if listed.output.strip():
        return "pending"
    if resource.container_id is None and time.time() < resource.create_deadline:
        return "pending"
    return "absent"


def reconcile_resource(
    journal: ResourceJournal,
    resource: Resource,
    command: Callable[[list[str]], CommandResult] | None,
) -> Recovery:
    attempt = resource.attempt_id
    if resource.image is None:
        journal.finish(resource)
        return Recovery("absent", attempt)
    if command is None:
        return Recovery("unavailable", attempt)
    # Look up the recorded ID or exact generated name, then remove by full ID.
    # An unrelated container with the same name or a generic label is insufficient.
    inspected = command(
        [
            "container",
            "inspect",
            "--format",
            "{{json .}}",
            resource.container_id or resource.name,
        ]
    )
    if inspected.code != 0:
        status = _absence(resource, command)
    elif inspected.truncated:
        status = "mismatch"
    else:
        try:
            info = json.loads(inspected.output)
        except (ValueError, RecursionError):
            info = {}
        if not resource.owns(info):
            return Recovery("mismatch", attempt)
        removed = command(["container", "rm", "--force", info["Id"]])
        status = "removed" if removed.code == 0 else _absence(resource, command)
    if status in {"removed", "absent"}:
        journal.finish(resource)
    return Recovery(status, attempt)
