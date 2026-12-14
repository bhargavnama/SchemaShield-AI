import stat
from contextlib import nullcontext
from pathlib import Path

import pytest
import uvicorn

from schemashield._local_files import InputFileError
from schemashield._validation_bundle import ADAPTER_PATH, bundle_sha256
from schemashield.demo_workspace import _launch_credential, demo_workspace, main


def test_demo_is_new_and_resumable_without_copying_history(m4_workspace: Path) -> None:
    first = demo_workspace(m4_workspace)
    runtime = first / ".schemashield"
    runtime.mkdir(mode=0o700)
    (runtime / "evidence").write_text("preserve", encoding="utf-8")
    second = demo_workspace(m4_workspace)
    assert second != first
    assert bundle_sha256(first) == bundle_sha256(second) == bundle_sha256(m4_workspace)
    assert not (second / ".schemashield").exists()
    assert demo_workspace(m4_workspace, first.name) == first
    assert (runtime / "evidence").read_text(encoding="utf-8") == "preserve"
    (first / ADAPTER_PATH).write_bytes(b"# disposable workspace edit\n")
    assert (m4_workspace / ADAPTER_PATH).read_bytes() == (
        second / ADAPTER_PATH
    ).read_bytes()


@pytest.mark.parametrize("name", ["../", "/tmp/workspace", "main"])
def test_demo_resume_rejects_path_inputs(m4_workspace: Path, name: str) -> None:
    with pytest.raises(InputFileError):
        demo_workspace(m4_workspace, name)
    assert not (m4_workspace / ".schemashield").exists()


def test_demo_resume_rejects_symlink(m4_workspace: Path) -> None:
    first = demo_workspace(m4_workspace)
    symlink = first.parent / ("demo-" + "0" * 32)
    symlink.symlink_to(first, target_is_directory=True)
    with pytest.raises(OSError):
        demo_workspace(m4_workspace, symlink.name)


def test_launch_credential_is_private_short_lived_and_rotated() -> None:
    with _launch_credential() as (credential, path):
        assert len(credential) == 43
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
        if path.read_text() != credential + "\n":
            pytest.fail("credential file contents did not match", pytrace=False)
    assert not path.parent.exists()
    with _launch_credential() as (fresh, fresh_path):
        if fresh == credential:
            pytest.fail("credential did not rotate", pytrace=False)
        assert fresh_path != path


@pytest.mark.parametrize(
    ("mode", "server_exit"),
    [
        ([], "return"),
        (["--direct-checkout"], "return"),
        ([], "lifespan"),
        ([], "exception"),
    ],
    ids=["demo", "direct", "repeated-cleanup", "exception"],
)
def test_launcher_requires_opt_in_for_checkout_and_prints_only_credential_path(
    m4_workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys,
    mode: list[str],
    server_exit: str,
) -> None:
    from schemashield import api

    calls = []
    monkeypatch.chdir(m4_workspace)
    monkeypatch.setattr("sys.argv", ["demo_workspace", *mode])

    def make_app(
        workspace, *, dashboard_demo, operator_credential, provider, on_shutdown
    ):
        calls.append((workspace, dashboard_demo, operator_credential))
        assert provider is None
        return on_shutdown

    observed_files = []

    def run(on_shutdown, **options):
        assert options == {
            "host": "127.0.0.1",
            "port": 8000,
            "proxy_headers": False,
            "access_log": False,
            "lifespan": "on",
        }
        workspace, is_demo, credential = calls[0]
        startup = capsys.readouterr()
        if credential in startup.out or credential in startup.err:
            pytest.fail("launcher printed the credential", pytrace=False)
        assert "Dashboard: http://127.0.0.1:8000/" in startup.out
        path = Path(startup.out.split("Operator credential file: ")[1].strip())
        if path.read_text().strip() != credential:
            pytest.fail("credential file contents did not match", pytrace=False)
        assert not path.is_relative_to(m4_workspace)
        observed_files.append(path)
        if mode:
            assert not is_demo and workspace == m4_workspace
            assert "Direct checkout mode" in startup.out
        else:
            assert is_demo and workspace.parent == m4_workspace / ".schemashield/demos"
            assert (workspace / ADAPTER_PATH).read_bytes() == (
                m4_workspace / ADAPTER_PATH
            ).read_bytes()
        if server_exit == "lifespan":
            on_shutdown()
            assert not path.parent.exists()
            on_shutdown()
            assert not path.parent.exists()
        if server_exit == "exception":
            raise RuntimeError("test server failure")

    monkeypatch.setattr(api, "create_app", make_app)
    monkeypatch.setattr(uvicorn, "run", run)
    expected = (
        pytest.raises(RuntimeError, match="test server failure")
        if server_exit == "exception"
        else nullcontext()
    )
    with expected:
        main()
    assert len(calls) == 1
    assert not observed_files[0].exists()
    assert not observed_files[0].parent.exists()
