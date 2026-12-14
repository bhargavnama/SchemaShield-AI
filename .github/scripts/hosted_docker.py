"""Provision and attest the Docker runtime on the disposable Noble AMD64 CI runner."""

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from importlib.metadata import version
from pathlib import Path

SOCKET = "unix:///var/run/docker.sock"
CONTAINERD_SOCKET = "/run/containerd/containerd.sock"
DOCKER = ("/usr/bin/docker", "--host", SOCKET)
MINIMUM = {
    "Engine": "29.10.2",
    "containerd": "2.4.3",
    "runc": "1.5.3",
    "BuildKit": "0.35.2",
}
UNITS = ("docker.socket", "docker.service", "containerd.service")
PACKAGES = Path(__file__).with_name("docker-noble-amd64.json")
BUILDX = "/usr/libexec/docker/cli-plugins/docker-buildx"


class ProvisionError(RuntimeError):
    """An unexpected runner, package transaction or active runtime."""


def output(*args: str, timeout: int = 15) -> str:
    result = subprocess.run(
        args, capture_output=True, text=True, timeout=timeout, check=False
    )
    if result.returncode:
        # Keep failures readable without printing daemon configs, environment or logs.
        detail = (result.stderr or result.stdout).strip()[-1500:]
        raise ProvisionError(
            f"{' '.join(args[:4])} exited {result.returncode}: {detail}"
        )
    return result.stdout.strip()


def docker(*args: str) -> str:
    return output(*DOCKER, *args)


def preflight(os_release: dict[str, str], machine: str) -> None:
    if (
        os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"
        or os.geteuid() == 0
        or (os_release.get("ID"), os_release.get("VERSION_CODENAME"), machine)
        != ("ubuntu", "noble", "x86_64")
    ):
        raise ProvisionError(
            "Expected a non-root GitHub-hosted Ubuntu Noble AMD64 runner"
        )
    overrides = (
        "DOCKER_HOST",
        "DOCKER_CONTEXT",
        "DOCKER_CONFIG",
        "DOCKER_API_VERSION",
        "BUILDX_BUILDER",
        "BUILDX_CONFIG",
    )
    if any(os.environ.get(key) for key in overrides):
        raise ProvisionError(
            "Unexpected Docker endpoint, API, configuration or builder override"
        )
    if Path(shutil.which("docker") or "/nonexistent").resolve() != Path(DOCKER[0]):
        raise ProvisionError("PATH does not select /usr/bin/docker")
    if output(DOCKER[0], "context", "show") != "default":
        raise ProvisionError("Expected the default Docker context")
    context = json.loads(output(DOCKER[0], "context", "inspect", "default"))[0]
    if context["Endpoints"]["docker"]["Host"] != SOCKET:
        raise ProvisionError("Default context points away from the validation socket")


def inspect_runtime() -> dict:
    versions = json.loads(docker("version", "--format", "{{json .}}"))
    server = versions["Server"]
    info = json.loads(docker("info", "--format", "{{json .}}"))
    builder = output(DOCKER[0], "buildx", "inspect", "default")
    fields = dict(
        re.findall(
            r"^(Driver|Endpoint|Status|BuildKit version):\s+([^\n]+)$", builder, re.M
        )
    )
    plugins = info["ClientInfo"]["Plugins"]
    buildx = next((item for item in plugins if item["Name"] == "buildx"), {})
    return {
        "client": versions["Client"]["Version"],
        "engine": server["Version"],
        "platform": f"{server['Os']}/{server['Arch']}",
        "go": server["GoVersion"],
        "kernel": server["KernelVersion"],
        "components": {item["Name"]: item["Version"] for item in server["Components"]},
        "default_runtime": info["DefaultRuntime"],
        "runc_path": info["Runtimes"]["runc"]["path"],
        "runc_args": info["Runtimes"]["runc"].get("runtimeArgs"),
        "buildx": buildx.get("Version"),
        "buildx_path": buildx.get("Path"),
        "builder": "default",
        "builder_driver": fields.get("Driver"),
        "builder_endpoint": fields.get("Endpoint"),
        "builder_status": fields.get("Status"),
        "buildkit": fields.get("BuildKit version"),
        "storage_driver": info["Driver"],
        "storage_status": info["DriverStatus"],
    }


def stable_version(value: str | None) -> tuple[int, ...]:
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", value or "")
    return tuple(map(int, match.groups())) if match else ()


def unmet_floors(runtime: dict) -> list[str]:
    components = runtime["components"]
    actual = components | {"BuildKit": runtime["buildkit"]}
    low = [
        name
        for name, floor in MINIMUM.items()
        if stable_version(actual.get(name)) < stable_version(floor)
    ]
    if stable_version(runtime["client"]) < stable_version(MINIMUM["Engine"]):
        low.append("Docker CLI")
    return low


def check_topology(runtime: dict) -> None:
    if (
        runtime["platform"] != "linux/amd64"
        or runtime["components"].get("Engine") != runtime["engine"]
        or runtime["default_runtime"] != "runc"
        or runtime["runc_path"] not in ("runc", "/usr/bin/runc")
        or runtime["runc_args"]
        or runtime["builder_driver"] != "docker"
        or runtime["builder_endpoint"] != "default"
        or runtime["builder_status"] != "running"
        or runtime["buildx_path"] != BUILDX
        or not stable_version(runtime["buildx"])
    ):
        raise ProvisionError(
            "Unexpected daemon, runc, Buildx plugin or default builder topology"
        )


def check_process(service: str, binary: str, expected_args: list[str]) -> dict:
    pid = output("systemctl", "show", "-p", "MainPID", "--value", service)
    if not pid.isdecimal() or int(pid) <= 1:
        raise ProvisionError(f"{service} has no active main PID")
    name = Path(binary).name
    matching = output("ps", "-eo", "pid=,comm=").splitlines()
    if [line.split()[0] for line in matching if line.split(maxsplit=1)[1] == name] != [
        pid
    ]:
        raise ProvisionError(f"{service} has a missing or competing process")
    proc = f"/proc/{pid}"
    exe = output("sudo", "-n", "readlink", f"{proc}/exe")
    argv = output("sudo", "-n", "cat", f"{proc}/cmdline").rstrip("\0").split("\0")
    if exe != binary or argv != [binary, *expected_args]:
        raise ProvisionError(
            f"{service} executable or arguments differ from the packaged unit"
        )
    env = output("sudo", "-n", "cat", f"{proc}/environ").split("\0")
    path = next((item[5:] for item in env if item.startswith("PATH=")), "")
    resolved = {}
    for executable in ("runc", "containerd-shim-runc-v2"):
        expected = f"/usr/bin/{executable}"
        # Noble usrmerge may report /bin for the same binary.
        found = shutil.which(executable, path=path) if path else None
        if not found or Path(found).resolve() != Path(expected):
            raise ProvisionError(f"{service} resolves {executable} outside /usr/bin")
        resolved[executable] = expected
    return {"pid": int(pid), "executable": exe, "runtime_paths": resolved}


def attest_services(runtime: dict) -> None:
    runtime["services"] = {
        "dockerd": check_process(
            "docker.service",
            "/usr/bin/dockerd",
            ["-H", "fd://", f"--containerd={CONTAINERD_SOCKET}"],
        ),
        "containerd": check_process("containerd.service", "/usr/bin/containerd", []),
    }
    ctr = output(
        "sudo", "-n", "/usr/bin/ctr", "--address", CONTAINERD_SOCKET, "version"
    )
    server = re.search(r"^Server:\s*\n\s*Version:\s+(\S+)", ctr, re.M)
    runc = re.match(r"runc version (\S+)", output("/usr/bin/runc", "--version"))
    for name, match in (("containerd", server), ("runc", runc)):
        component = stable_version(runtime["components"].get(name))
        if match is None or not component or stable_version(match[1]) != component:
            raise ProvisionError(
                f"Active Docker component and direct {name} probe disagree"
            )
    runtime["containerd_server"] = server[1]
    runtime["runc_binary"] = runc[1]


def verify_archive(path: Path, record: dict) -> None:
    with path.open("rb") as archive:
        digest = hashlib.file_digest(archive, "sha256").hexdigest()
    if path.stat().st_size != int(record["Size"]) or digest != record["SHA256"]:
        raise ProvisionError(f"Archive size or SHA-256 mismatch for {path.name}")


def check_transaction(plan: str, packages: dict) -> None:
    installs = {}
    for line in plan.splitlines():
        if line.startswith(("Inst ", "Conf ", "Remv ", "Purg ")):
            match = re.match(r"^(Inst|Conf) (\S+)(?: \[[^\]]+\])? \((\S+)", line)
            if match is None:
                raise ProvisionError(f"Unexpected APT transaction line: {line[:220]}")
            action, name, selected = match.groups()
            if name not in packages or selected != packages[name]["Version"]:
                raise ProvisionError(
                    f"APT selected an unreviewed package or version: {line[:220]}"
                )
            if action == "Inst":
                installs[name] = selected
    if installs.keys() != packages.keys():
        raise ProvisionError("APT simulation did not select all four reviewed archives")


def systemctl(*args: str) -> str:
    return output("sudo", "-n", "systemctl", *args, timeout=45)


def stop_services() -> None:
    systemctl("stop", *UNITS[:2])
    systemctl("stop", UNITS[2])
    processes = output("ps", "-eo", "comm=").splitlines()
    if any(
        name.strip() in ("dockerd", "containerd")
        or name.strip().startswith("containerd-shim")
        for name in processes
    ):
        raise ProvisionError(
            "Docker, containerd or shim remained after stopping the units"
        )


def provision(packages: dict, directory: Path) -> None:
    archives = []
    for name, record in packages.items():
        archive = directory / f"{name}.deb"
        url = "https://download.docker.com/linux/ubuntu/" + record["Filename"]
        output(
            "curl",
            "--fail",
            "--silent",
            "--show-error",
            "--proto",
            "=https",
            "--max-time",
            "45",
            "--max-filesize",
            record["Size"],
            "--output",
            str(archive),
            url,
            timeout=50,
        )
        verify_archive(archive, record)
        for field, expected in (
            ("Package", name),
            ("Version", record["Version"]),
            ("Architecture", "amd64"),
        ):
            if output("dpkg-deb", "-f", str(archive), field) != expected:
                raise ProvisionError(f"Unexpected {field} in {archive.name}")
        archives.append(str(archive))

    apt = (
        "sudo",
        "-n",
        "env",
        "LC_ALL=C",
        "DEBIAN_FRONTEND=noninteractive",
        "apt-get",
        # With no configured sources, APT can acquire local archives only.
        "-o",
        "Dir::Etc::sourcelist=/dev/null",
        "-o",
        "Dir::Etc::sourceparts=-",
        "--no-remove",
        "--no-install-recommends",
        "--reinstall",
        "-o",
        "Dpkg::Options::=--force-confold",
    )
    check_transaction(
        output(*apt, "--simulate", "install", *archives, timeout=30), packages
    )
    processes = output("ps", "-eo", "comm=").splitlines()
    if docker("container", "ls", "--quiet") or any(
        name.strip().startswith("containerd-shim") for name in processes
    ):
        raise ProvisionError(
            "Refusing to stop the runtime while container tasks are active"
        )
    stop_services()
    output(*apt, "--yes", "install", *archives, timeout=120)
    for name, record in packages.items():
        installed = output(
            "dpkg-query",
            "-W",
            "-f=${db:Status-Status} ${Version} ${Architecture}",
            name,
        )
        if installed != f"installed {record['Version']} amd64":
            raise ProvisionError(f"Unexpected installed package identity for {name}")
    systemctl("daemon-reload")
    # Package scripts may have started services during installation.
    stop_services()
    systemctl("start", "containerd.service")
    systemctl("start", "docker.service")


def wait_for_runtime() -> dict:
    deadline = time.monotonic() + 30
    while True:
        try:
            output(*DOCKER, "version", "--format", "{{.Server.Version}}", timeout=3)
        except (ProvisionError, subprocess.TimeoutExpired) as error:
            if time.monotonic() >= deadline:
                raise ProvisionError(
                    "Docker socket did not report ready within 30 seconds"
                ) from error
            time.sleep(1)
        else:
            return inspect_runtime()


def main() -> int:
    evidence = {}
    target = None
    try:
        if sys.platform != "linux":
            raise ProvisionError(
                "Docker provisioning runs only on GitHub-hosted Ubuntu"
            )
        os_release = platform.freedesktop_os_release()
        machine = platform.machine()
        preflight(os_release, machine)
        target = (
            Path(os.environ["RUNNER_TEMP"]) / "schemashield-evidence/environment.json"
        )
        evidence.update(
            revision=output("git", "rev-parse", "HEAD"),
            runner_os=os_release["PRETTY_NAME"],
            runner_arch=machine,
            runner_image_version=os.environ.get("ImageVersion"),
            python=platform.python_version(),
            uv=output("uv", "--version"),
            ruff=version("ruff"),
            playwright=version("playwright"),
            node=output("node", "--version"),
        )
        runtime = inspect_runtime()
        evidence["docker_before"] = runtime
        check_topology(runtime)
        attest_services(runtime)
        unmet = unmet_floors(runtime)
        evidence["docker_provisioning"] = {"unmet_before": unmet, "result": "reused"}
        if unmet:
            packages = json.loads(PACKAGES.read_bytes())
            evidence["docker_provisioning"].update(result="started", packages=packages)
            with tempfile.TemporaryDirectory(
                prefix="schemashield-docker-", dir=target.parent.parent
            ) as directory:
                provision(packages, Path(directory))
            runtime = wait_for_runtime()
        evidence["docker_runtime"] = runtime
        check_topology(runtime)
        if unmet_after := unmet_floors(runtime):
            raise ProvisionError(
                f"Active runtime misses reviewed floors: {', '.join(unmet_after)}"
            )
        if unmet:
            attest_services(runtime)
        evidence["docker"] = f"{runtime['engine']} {runtime['platform']}"
        if unmet:
            evidence["docker_provisioning"]["result"] = "provisioned"
        print(
            f"Docker {runtime['engine']}, containerd {runtime['containerd_server']}, "
            f"runc {runtime['runc_binary']}, BuildKit {runtime['buildkit']}, "
            f"storage {runtime['storage_driver']}"
        )
    except (
        ProvisionError,
        subprocess.TimeoutExpired,
        OSError,
        ValueError,
        KeyError,
    ) as error:
        evidence["docker_provisioning_error"] = str(error)[:1800]
        print(
            f"Docker provisioning failed: {evidence['docker_provisioning_error']}",
            file=sys.stderr,
        )
        return 1
    finally:
        if target is not None:
            target.write_text(json.dumps(evidence, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
