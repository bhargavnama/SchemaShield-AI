"""Bounded reads for local analysis inputs."""

import os
import stat
from contextlib import ExitStack
from pathlib import Path

MAX_INPUT_BYTES = 1024 * 1024
_FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
_DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


class InputFileError(ValueError):
    """The input violates a local file boundary."""


def read_file(path: Path | str, *, dir_fd: int | None = None) -> bytes:
    fd = os.open(path, _FILE_FLAGS, dir_fd=dir_fd)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise InputFileError("expected a regular file")
        if dir_fd is not None and info.st_nlink != 1:
            raise InputFileError("expected a source file with a single hard link")
        content = stream.read(MAX_INPUT_BYTES + 1)
    if len(content) > MAX_INPUT_BYTES:
        raise InputFileError("input exceeds 1 MiB")
    return content


def read_registered_file(
    workspace: Path, registry_path: str, *, directory: tuple[str, ...], suffix: str
) -> bytes:
    parts = registry_path.split("/")
    if (
        tuple(parts[: len(directory)]) != directory
        or len(parts) <= len(directory)
        or not parts[-1].endswith(suffix)
        or any(part in {"", ".", ".."} for part in parts)
        or any(character in registry_path for character in ("\\", ":", "\x00"))
    ):
        raise InputFileError("unsafe registered file path")

    # Resolve each segment relative to an already-open directory. This keeps
    # the no-symlink check and open in the same operation for each segment.
    with ExitStack() as stack:
        parent = os.open(workspace, _DIRECTORY_FLAGS)
        stack.callback(os.close, parent)
        for part in parts[:-1]:
            parent = os.open(part, _DIRECTORY_FLAGS, dir_fd=parent)
            stack.callback(os.close, parent)
        return read_file(parts[-1], dir_fd=parent)
