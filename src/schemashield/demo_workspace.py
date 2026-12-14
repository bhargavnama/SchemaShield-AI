"""Launch the local dashboard against a private, resumable fixture copy."""

import argparse
import os
import re
import secrets
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from schemashield._local_files import InputFileError, read_registered_file
from schemashield._validation_bundle import ADAPTER_PATH, BUNDLE_FILES
from schemashield.repair import HINT_PATH
from schemashield.workspace import _check_private, _directory, _runtime

_DEMO_NAME = re.compile(r"demo-[0-9a-f]{32}")


def copy_fixture(
    source: Path, destination: Path, *, original: bytes | None = None
) -> None:
    """Copy only the trusted validation inputs and the registered migration hint."""
    for path in (*BUNDLE_FILES, HINT_PATH):
        relative = Path(path)
        data = (
            original
            if path == ADAPTER_PATH and original is not None
            else read_registered_file(
                source, path, directory=(), suffix=relative.suffix
            )
        )
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(data)


def demo_workspace(root: Path, resume: str | None = None) -> Path:
    if resume is not None and not _DEMO_NAME.fullmatch(resume):
        raise InputFileError("use the demo ID printed by this launcher")
    name = resume if resume is not None else f"demo-{uuid4().hex}"
    with _runtime(root) as runtime:
        try:
            os.mkdir("demos", dir_fd=runtime, mode=0o700)
        except FileExistsError:
            pass
        with _directory("demos", runtime) as demos:
            _check_private(os.fstat(demos))
            if resume is None:
                os.mkdir(name, dir_fd=demos, mode=0o700)
            with _directory(name, demos) as demo:
                _check_private(os.fstat(demo))
    workspace = root / ".schemashield" / "demos" / name
    if resume is None:
        copy_fixture(root, workspace)
    return workspace


@contextmanager
def _launch_credential() -> Iterator[tuple[str, Path]]:
    credential = secrets.token_urlsafe(32)
    with TemporaryDirectory(prefix="schemashield-operator-") as directory:
        path = Path(directory) / "credential"
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as stream:
            stream.write(credential + "\n")
        yield credential, path


def main() -> None:
    from uvicorn import run

    from schemashield.api import create_app
    from schemashield.local_model import OllamaRepairProvider

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--resume", metavar="DEMO_ID")
    mode.add_argument(
        "--direct-checkout",
        action="store_true",
        help="explicitly allow approved changes to the current checkout adapter",
    )
    parser.add_argument(
        "--provider", choices=("deterministic", "ollama"), default="deterministic"
    )
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    root = Path.cwd()
    if args.direct_checkout:
        workspace = root
        print(
            "Direct checkout mode. Apply targets demo/consumer/adapter.py.", flush=True
        )
    else:
        try:
            workspace = demo_workspace(root, args.resume)
        except (OSError, InputFileError) as exc:
            parser.error(str(exc))
        print(f"Demo ID: {workspace.name}", flush=True)
    with ExitStack() as resources:
        credential, path = resources.enter_context(_launch_credential())
        print(f"Dashboard: http://127.0.0.1:{args.port}/", flush=True)
        print(f"Operator credential file: {path}", flush=True)
        run(
            create_app(
                workspace,
                dashboard_demo=not args.direct_checkout,
                provider=OllamaRepairProvider() if args.provider == "ollama" else None,
                operator_credential=credential,
                # Uvicorn can re-raise SIGTERM before this outer context unwinds.
                on_shutdown=resources.close,
            ),
            host="127.0.0.1",
            port=args.port,
            proxy_headers=False,
            access_log=False,
            lifespan="on",
        )


if __name__ == "__main__":
    main()
