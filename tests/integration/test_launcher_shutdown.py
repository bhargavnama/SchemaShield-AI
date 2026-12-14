"""Exercise the actual launcher and Uvicorn lifecycle in disposable subprocesses."""

import re
import shutil
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from stat import S_IMODE
from tempfile import TemporaryDirectory

import httpx
import pytest
from pydantic import SecretStr

from schemashield.api_security import AUTHENTICATE_PATH, OPERATOR_HEADER
from schemashield.demo_workspace import demo_workspace

CSRF = "X-CSRF-Token"
SCENARIO = {"scenario_id": "payment-id-rename"}


@pytest.fixture
def checkout(m4_workspace: Path) -> Path:
    # The subprocess imports the demo registry as well as reading the bundle.
    root = Path(__file__).resolve().parents[2]
    for name in ("demo/consumer/__init__.py", "demo/consumer/registry.py"):
        shutil.copyfile(root / name, m4_workspace / name)
    return m4_workspace


@contextmanager
def launch(
    checkout: Path, port: int, *args: str
) -> Iterator[tuple[subprocess.Popen, Path, Path]]:
    with TemporaryDirectory(prefix="launcher-test-", dir=checkout) as directory:
        scratch = Path(directory)
        log = scratch / "launcher.log"
        with (
            log.open("w", encoding="utf-8") as output,
            subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "schemashield.demo_workspace",
                    "--port",
                    str(port),
                    *args,
                ],
                cwd=checkout,
                env={"TMPDIR": directory, "PYTHONDONTWRITEBYTECODE": "1"},
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            ) as process,
        ):
            try:
                yield process, log, scratch
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=5)


def credential_path(log: Path, scratch: Path) -> Path:
    match = re.search(r"^Operator credential file: (.+)$", log.read_text(), re.M)
    assert match is not None, "launcher did not announce a credential path"
    path = Path(match[1])
    assert path.name == "credential"
    assert path.parent.name.startswith("schemashield-operator-")
    assert path.parent.parent == scratch.resolve()
    return path


def wait_ready(process: subprocess.Popen, log: Path, client: httpx.Client) -> None:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        assert process.poll() is None, "launcher exited before readiness"
        if "Uvicorn running on" in log.read_text():
            try:
                health = client.get("/health")
            except httpx.ConnectError:
                pass
            else:
                assert health.status_code == 200 and health.json() == {"status": "ok"}
                return
        time.sleep(0.02)
    pytest.fail("launcher readiness timed out")


def authenticate(
    client: httpx.Client, credential: SecretStr, guest_proof: str
) -> httpx.Response:
    return client.post(
        AUTHENTICATE_PATH,
        headers={OPERATOR_HEADER: credential.get_secret_value(), CSRF: guest_proof},
    )


@pytest.mark.parametrize(
    ("stop_signal", "exit_code"),
    [(signal.SIGINT, 0), (signal.SIGTERM, -signal.SIGTERM)],
    ids=["sigint", "sigterm"],
)
def test_graceful_signal_cleans_credentials_and_preserves_incident(
    checkout: Path, stop_signal: signal.Signals, exit_code: int
) -> None:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    base = f"http://127.0.0.1:{port}"

    with (
        launch(checkout, port) as (process, log, scratch),
        httpx.Client(base_url=base, trust_env=False, timeout=2) as operator,
        httpx.Client(base_url=base, trust_env=False, timeout=2) as guest,
    ):
        wait_ready(process, log, operator)
        credential_file = credential_path(log, scratch)
        assert S_IMODE(credential_file.stat().st_mode) == 0o600
        assert S_IMODE(credential_file.parent.stat().st_mode) == 0o700
        previous_credential = SecretStr(credential_file.read_text().strip())
        guest_proof = guest.get("/session").json()["csrf_token"]
        guest.headers[CSRF] = guest_proof
        assert guest.head("/openapi.json").status_code == 401
        assert guest.post("/incidents", json=SCENARIO).status_code == 401

        login = authenticate(
            operator, previous_credential, operator.get("/session").json()["csrf_token"]
        )
        assert login.status_code == 200
        assert operator.head("/openapi.json").status_code == 403
        operator.headers[CSRF] = login.json()["csrf_token"]
        assert operator.head("/openapi.json").status_code == 200
        created = operator.post("/incidents", json=SCENARIO)
        assert created.status_code == 201
        incident = created.json()
        incident_path = f"/incidents/{incident['id']}"
        assert guest.get(incident_path).status_code == 401
        events = operator.get(f"{incident_path}/events").json()
        (demo_dir,) = (checkout / ".schemashield" / "demos").iterdir()
        database = demo_dir / ".schemashield" / "incidents.sqlite3"
        assert database.is_file()

        process.send_signal(stop_signal)
        assert process.wait(timeout=10) == exit_code
        assert "Application shutdown complete" in log.read_text()
        assert not credential_file.exists() and not credential_file.parent.exists()
        assert database.is_file()

        with launch(checkout, port, "--resume", demo_dir.name) as resumed:
            restarted, restart_log, restart_scratch = resumed
            wait_ready(restarted, restart_log, guest)
            fresh_file = credential_path(restart_log, restart_scratch)
            assert operator.get(incident_path).status_code == 401
            stale_guest = authenticate(guest, previous_credential, guest_proof)
            assert stale_guest.status_code == 403
            fresh_guest = guest.get("/session").json()["csrf_token"]
            refused = authenticate(guest, previous_credential, fresh_guest)
            assert refused.status_code == 401
            fresh_credential = SecretStr(fresh_file.read_text().strip())
            fresh_login = authenticate(guest, fresh_credential, fresh_guest)
            assert fresh_login.status_code == 200
            guest.headers[CSRF] = fresh_login.json()["csrf_token"]
            assert guest.get(incident_path).json() == incident
            assert guest.get(f"{incident_path}/events").json() == events
            restarted.send_signal(stop_signal)
            assert restarted.wait(timeout=10) == exit_code
            assert not fresh_file.exists() and not fresh_file.parent.exists()
            assert database.is_file()


def test_bind_failure_cleans_credentials(checkout: Path) -> None:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        with launch(checkout, listener.getsockname()[1]) as (process, log, scratch):
            assert process.wait(timeout=10) == 3  # Uvicorn startup failure
            assert "Application startup complete" in log.read_text()
            assert "Application shutdown complete" in log.read_text()
            assert "address already in use" in log.read_text().lower()
            path = credential_path(log, scratch)
            assert not path.exists() and not path.parent.exists()


def test_incident_store_startup_failure_cleans_credentials(checkout: Path) -> None:
    demo = demo_workspace(checkout)
    blocked = demo / ".schemashield" / "incidents.sqlite3"
    blocked.parent.mkdir(mode=0o700)
    blocked.mkdir()
    with launch(checkout, 8000, "--resume", demo.name) as (process, log, scratch):
        assert process.wait(timeout=10) == 3
        assert "Application startup failed" in log.read_text()
        path = credential_path(log, scratch)
        assert not path.exists() and not path.parent.exists()
        assert blocked.is_dir()
