"""Descriptor-relative boundaries for the one authorized adapter and journal."""

import fcntl
import os
import stat
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from uuid import UUID

from schemashield._local_files import MAX_INPUT_BYTES, InputFileError, read_file
from schemashield.incident_state import IncidentError

_DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
_FILE = os.O_NOFOLLOW | os.O_NONBLOCK
_ADAPTER = "adapter.py"
_RUNTIME = ".schemashield"


class WorkspaceBusy(IncidentError):
    """One other operation owns the workspace lock."""


@contextmanager
def _directory(path: str | Path, parent: int | None = None) -> Iterator[int]:
    descriptor = os.open(path, _DIRECTORY, dir_fd=parent)
    try:
        yield descriptor
    finally:
        os.close(descriptor)


def _check_private(info: os.stat_result) -> None:
    if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 0o077:
        raise InputFileError(
            "workspace runtime data must be private to the current user"
        )


@contextmanager
def _runtime(workspace: Path) -> Iterator[int]:
    with _directory(workspace) as root:
        try:
            os.mkdir(_RUNTIME, mode=0o700, dir_fd=root)
            os.fsync(root)
        except FileExistsError:
            pass
        with _directory(_RUNTIME, root) as runtime:
            _check_private(os.fstat(runtime))
            yield runtime


def _check_file(info: os.stat_result) -> None:
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise InputFileError("expected an unlinked regular runtime file")
    _check_private(info)


def database_path(workspace: Path) -> Path:
    with _runtime(workspace) as runtime:
        for sidecar in (
            "incidents.sqlite3-journal",
            "incidents.sqlite3-wal",
            "incidents.sqlite3-shm",
        ):
            try:
                _check_file(os.stat(sidecar, dir_fd=runtime, follow_symlinks=False))
            except FileNotFoundError:
                pass
        descriptor = os.open(
            "incidents.sqlite3", os.O_RDONLY | os.O_CREAT | _FILE, 0o600, dir_fd=runtime
        )
        try:
            _check_file(os.fstat(descriptor))
        finally:
            os.close(descriptor)
    return workspace / _RUNTIME / "incidents.sqlite3"


@contextmanager
def _locked_runtime(workspace: Path, name: str) -> Iterator[tuple[int, int]]:
    with _runtime(workspace) as runtime:
        descriptor = os.open(
            name, os.O_RDWR | os.O_CREAT | _FILE, 0o600, dir_fd=runtime
        )
        try:
            _check_file(os.fstat(descriptor))
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise WorkspaceBusy(
                    "another workspace operation is in progress"
                ) from exc
            yield runtime, descriptor
        finally:
            os.close(descriptor)


@contextmanager
def workspace_lock(workspace: Path) -> Iterator[None]:
    with _locked_runtime(workspace, "workspace.lock"):
        yield


@contextmanager
def validation_lock(workspace: Path) -> Iterator[tuple[int, int]]:
    # Incident commands acquire the workspace lock first. Standalone repair
    # and recovery acquire only this lock and cannot invert that ordering.
    with _locked_runtime(workspace, "validation.lock") as locked:
        yield locked


@contextmanager
def _consumer(workspace: Path) -> Iterator[int]:
    with _directory(workspace) as root, _directory("demo", root) as demo:
        with _directory("consumer", demo) as consumer:
            yield consumer


def _stage_name(intent_id: str) -> str:
    return f".schemashield-{UUID(intent_id).hex}.tmp"


def clear_staging(workspace: Path, intent_id: str) -> None:
    with _consumer(workspace) as directory:
        try:
            os.unlink(_stage_name(intent_id), dir_fd=directory)
        except FileNotFoundError:
            pass
        os.fsync(directory)


def _file_identity(info: os.stat_result) -> tuple[int, ...]:
    return (
        info.st_dev,
        info.st_ino,
        info.st_mode,
        info.st_nlink,
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
    )


def _source_snapshot(name: str, directory: int) -> tuple[bytes, os.stat_result]:
    fd = os.open(name, os.O_RDONLY | _FILE, dir_fd=directory)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise InputFileError("expected a regular workspace file with one link")
        content = stream.read(MAX_INPUT_BYTES + 1)
        identity = _file_identity(info)
        if (
            len(content) > MAX_INPUT_BYTES
            or _file_identity(os.fstat(stream.fileno())) != identity
            or _file_identity(os.stat(name, dir_fd=directory, follow_symlinks=False))
            != identity
        ):
            raise InputFileError("workspace file changed while reading")
        return content, info


def replace_adapter(
    workspace: Path,
    intent_id: str,
    before_hash: str,
    content: bytes,
    *,
    recheck: Callable[[], None] | None = None,
) -> None:
    """Replace only the known adapter, after an intent has been committed."""
    stage = _stage_name(intent_id)
    with _consumer(workspace) as directory:
        previous, original = _source_snapshot(_ADAPTER, directory)
        if sha256(previous).hexdigest() != before_hash:
            raise InputFileError("adapter changed before staging")
        fd = os.open(
            stage, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _FILE, 0o600, dir_fd=directory
        )
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(content)
                stream.flush()
                os.fchmod(stream.fileno(), stat.S_IMODE(original.st_mode) & 0o777)
                os.fsync(stream.fileno())
                staged = _file_identity(os.fstat(stream.fileno()))
            if recheck is not None:
                recheck()
            staged_bytes, stage_info = _source_snapshot(stage, directory)
            if staged_bytes != content or _file_identity(stage_info) != staged:
                raise InputFileError("staged adapter content changed")
            current, info = _source_snapshot(_ADAPTER, directory)
            with _consumer(workspace) as reopened:
                anchored = os.fstat(directory)
                visible = os.fstat(reopened)
                if (
                    current != previous
                    or _file_identity(info) != _file_identity(original)
                    or _file_identity(
                        os.stat(stage, dir_fd=directory, follow_symlinks=False)
                    )
                    != staged
                    or (anchored.st_dev, anchored.st_ino)
                    != (visible.st_dev, visible.st_ino)
                ):
                    raise InputFileError(
                        "adapter path or content changed before replacement"
                    )
            os.replace(stage, _ADAPTER, src_dir_fd=directory, dst_dir_fd=directory)
            os.fsync(directory)
            if read_file(_ADAPTER, dir_fd=directory) != content:
                raise InputFileError("replacement did not produce the expected bytes")
        finally:
            try:
                os.unlink(stage, dir_fd=directory)
            except FileNotFoundError:
                pass
