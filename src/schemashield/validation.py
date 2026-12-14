"""Isolated validation through a fixed local Docker command sequence."""

import json
import os
import re
import selectors
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
from typing import Any, Literal, Protocol, TypeVar, runtime_checkable

from schemashield._evidence_json import load_evidence
from schemashield._local_files import MAX_INPUT_BYTES, read_registered_file
from schemashield._validation_bundle import (
    ADAPTER_PATH,
    CANONICAL_PAYMENT,
    CONTRACT_V1,
    CONTRACT_V2,
    LEGACY_V2_FAILURE,
    MODE_TEST_NAMES,
    HarnessMode,
    VerificationMode,
    bundle_sha256,
)
from schemashield.policy import VerifiedCandidate
from schemashield.repair import read_adapter
from schemashield.validation_recovery import (
    MOUNT_TARGET,
    Recovery,
    Resource,
    ResourceJournal,
    reconcile_resource,
)
from schemashield.workspace import WorkspaceBusy, validation_lock

IMAGE = "schemashield-validation:m3"
BENCHMARK_IMAGE = "schemashield-validation:m6-holdout"
MAX_OUTPUT = 64 * 1024
MAX_VALIDATION_SECONDS = 60
UID = "65532:65532"
MEMORY = 256 * 1024 * 1024
PIDS = 64
SCRATCH_OPTIONS = "rw,noexec,nosuid,nodev,size=16777216,mode=1777"
ENTRYPOINT = (
    "/usr/bin/timeout",
    "--kill-after=1s",
    "50s",
    "/opt/validation/bin/python",
    "-IBu",
    "/trusted/validation/harness.py",
)
ValidationStatus = Literal[
    "passed",
    "tests_failed",
    "unavailable",
    "timeout",
    "integrity_error",
    "isolation_error",
    "cleanup_failed",
]


@dataclass(frozen=True, slots=True, kw_only=True)
class _RunEvidence:
    receipt_schema_version: Literal[2] | None = None
    fixture: Literal["primary", "holdout"] | None = None
    test_bundle_sha256: str | None = None
    image_id: str | None = None
    image_platform: str | None = None
    resource_attempt_id: str | None = None
    exit_code: int | None = None
    duration_ms: int = 0
    log: str = ""
    output_truncated: bool = False
    isolation: dict[str, Any] | None = None
    tests: tuple[dict[str, Any], ...] = ()
    cleanup_confirmed: bool | None = None
    detail: str = ""


@dataclass(frozen=True, slots=True)
class ValidationResult(_RunEvidence):
    status: ValidationStatus
    candidate_sha256: str
    mode: Literal["candidate"] = "candidate"
    incident_id: str | None = None
    candidate_id: str | None = None


@dataclass(frozen=True, slots=True)
class VerificationResult(_RunEvidence):
    status: ValidationStatus
    adapter_sha256: str
    mode: VerificationMode


@runtime_checkable
class SourceVerifier(Protocol):
    def verify_source(
        self,
        workspace: Path,
        mode: VerificationMode,
        content: bytes,
    ) -> VerificationResult: ...


@dataclass(frozen=True, slots=True)
class BaselineVerification:
    live_sha256: str
    passed: bool
    result: VerificationResult


def verify_baseline(workspace: Path, runner: SourceVerifier) -> BaselineVerification:
    original = read_adapter(workspace)
    bundle = bundle_sha256(workspace)
    identity = sha256(original).hexdigest()
    result = runner.verify_source(workspace, "baseline", original)
    if read_adapter(workspace) != original:
        raise ValueError("adapter changed during isolated verification")
    return BaselineVerification(
        live_sha256=identity,
        passed=passing_verification(result, "baseline", identity, bundle),
        result=result,
    )


_RunResult = TypeVar("_RunResult", ValidationResult, VerificationResult)


def _adapter_identity(mode: HarnessMode) -> str:
    return "CANDIDATE" if mode == "candidate" else "ADAPTER"


@dataclass(frozen=True, slots=True)
class _Completed:
    code: int | None
    output: bytes = b""
    truncated: bool = False
    timed_out: bool = False


def _command(
    args: list[str],
    deadline: float,
    env: dict[str, str],
    *,
    pass_fds: tuple[int, ...] = (),
) -> _Completed:
    if time.monotonic() >= deadline:
        return _Completed(None, timed_out=True)
    captured = bytearray()
    truncated = False
    timed_out = False
    with (
        subprocess.Popen(
            args,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            pass_fds=pass_fds,
        ) as process,
        selectors.DefaultSelector() as selector,
    ):
        assert process.stdout is not None
        selector.register(process.stdout, selectors.EVENT_READ)
        try:
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not selector.select(remaining):
                    timed_out = True
                    break
                chunk = os.read(process.stdout.fileno(), 8192)
                if not chunk:
                    process.wait(timeout=max(0, deadline - time.monotonic()))
                    break
                space = MAX_OUTPUT - len(captured)
                truncated |= len(chunk) > space
                captured.extend(chunk[:space])
        except subprocess.TimeoutExpired:
            timed_out = True
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
    return _Completed(
        None if timed_out else process.returncode, bytes(captured), truncated, timed_out
    )


def _docker_binary() -> str | None:
    found = shutil.which("docker")
    if found:
        return str(Path(found).resolve())
    desktop = Path.home() / ".docker/bin/docker"
    return str(desktop.resolve()) if os.access(desktop, os.X_OK) else None


def _docker_prefix(binary: str, config: Path) -> list[str]:
    socket = (
        Path.home() / ".docker/run/docker.sock"
        if sys.platform == "darwin"
        else Path("/var/run/docker.sock")
    )
    return [binary, "--config", str(config), "--host", f"unix://{socket}"]


def _create_args(
    resource: Resource, image: str, identity: dict[str, str], mode: HarnessMode
) -> list[str]:
    args = [
        "container",
        "create",
        "--name",
        resource.name,
        "--rm",
        "--pull=never",
        "--network=none",
        "--user",
        UID,
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--cpus=1",
        f"--memory={MEMORY}",
        f"--memory-swap={MEMORY}",
        f"--pids-limit={PIDS}",
        "--cgroupns=private",
        "--ipc=none",
        "--init",
        "--log-driver=none",
        "--no-healthcheck",
        "--tmpfs",
        f"/tmp:{SCRATCH_OPTIONS}",
        "--mount",
        f"type=bind,src={resource.source},dst={MOUNT_TARGET},readonly",
        "--env",
        f"SCHEMASHIELD_MODE={mode}",
    ]
    for key, value in resource.labels.items():
        args.extend(["--label", f"{key}={value}"])
    for key, value in identity.items():
        args.extend(["--env", f"SCHEMASHIELD_{key}_SHA256={value}"])
    return [*args, image]


_HOST_ISOLATION = {
    "network": "none",
    "user": UID,
    "read_only_root": True,
    "privileged": False,
    "dropped_capabilities": ["ALL"],
    "security_options": ["no-new-privileges"],
    "nano_cpus": 1_000_000_000,
    "memory_bytes": MEMORY,
    "memory_swap_bytes": MEMORY,
    "pids_limit": PIDS,
    "cgroup_namespace": "private",
    "ipc": "none",
    "init": True,
    "auto_remove": True,
    "log_driver": "none",
    "scratch": {"/tmp": SCRATCH_OPTIONS},
}


def _isolated(container: dict[str, Any], source: Path, image: str) -> dict[str, Any]:
    host = container["HostConfig"]
    config = container["Config"]
    observed = {
        "network": host["NetworkMode"],
        "user": config["User"],
        "read_only_root": host["ReadonlyRootfs"],
        "privileged": host["Privileged"],
        "dropped_capabilities": host["CapDrop"],
        "security_options": host["SecurityOpt"],
        "nano_cpus": host["NanoCpus"],
        "memory_bytes": host["Memory"],
        "memory_swap_bytes": host["MemorySwap"],
        "pids_limit": host["PidsLimit"],
        "cgroup_namespace": host["CgroupnsMode"],
        "ipc": host["IpcMode"],
        "init": host["Init"],
        "auto_remove": host["AutoRemove"],
        "log_driver": host["LogConfig"]["Type"],
        "scratch": host["Tmpfs"],
    }
    mounts = container["Mounts"]
    if (
        not _same_json(observed, _HOST_ISOLATION)
        or container["Image"] != image
        or (container["Path"], *container["Args"]) != ENTRYPOINT
        or any(
            host.get(key)
            for key in (
                "CapAdd",
                "Devices",
                "DeviceRequests",
                "PortBindings",
                "PublishAllPorts",
                "VolumesFrom",
                "Binds",
                "PidMode",
            )
        )
        or len(mounts) != 1
        or mounts[0]["Type"] != "bind"
        or mounts[0]["Destination"] != MOUNT_TARGET
        or mounts[0]["RW"] is not False
        or mounts[0]["Source"] != str(source)
    ):
        raise ValueError("Docker inspect did not confirm the fixed isolation settings")
    return {
        **observed,
        "candidate_mount": {"target": MOUNT_TARGET, "read_only": True},
        "container_image_id": container["Image"],
        "entrypoint": [container["Path"], *container["Args"]],
        "host_deadline_seconds": MAX_VALIDATION_SECONDS,
    }


def _same_json(observed: object, expected: object) -> bool:
    return json.dumps(observed, sort_keys=True) == json.dumps(expected, sort_keys=True)


def _runtime_isolated(runtime: object) -> bool:
    if not isinstance(runtime, dict):
        return False
    expected = {
        "uid": 65532,
        "gid": 65532,
        "capabilities": {"CapBnd": 0, "CapEff": 0, "CapPrm": 0},
        "no_new_privileges": True,
        "seccomp_mode": 2,
        "active_network_interfaces": ["lo"],
        "root_read_only": True,
        "candidate_read_only": True,
        "scratch_fs": "tmpfs",
    }
    if runtime.keys() != expected.keys() | {
        "network_interfaces",
        "routed_network_interfaces",
        "scratch_flags",
    }:
        return False
    interfaces = runtime["network_interfaces"]
    routes = runtime["routed_network_interfaces"]
    flags = runtime["scratch_flags"]
    return (
        _same_json({key: runtime[key] for key in expected}, expected)
        and isinstance(interfaces, list)
        and len(interfaces) <= 32
        and "lo" in interfaces
        and all(
            isinstance(name, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,15}", name)
            for name in interfaces
        )
        and routes in ([], ["lo"])
        and isinstance(flags, list)
        and len(flags) <= 16
        and all(
            isinstance(flag, str) and re.fullmatch(r"[a-z0-9_=]{1,24}", flag)
            for flag in flags
        )
        and {"rw", "nodev", "nosuid", "noexec"} <= set(flags)
    )


def _evidence(
    completed: _Completed,
    identity: dict[str, str],
    mode: HarnessMode = "candidate",
    fixture: Literal["primary", "holdout"] = "primary",
) -> tuple[ValidationStatus, tuple[dict[str, Any], ...], dict[str, Any] | None]:
    if completed.timed_out or completed.code in {124, 137}:
        return "timeout", (), None
    if completed.code == 22:
        return "isolation_error", (), None
    if completed.truncated or completed.code not in {0, 20, 21}:
        return "integrity_error", (), None
    try:
        report = load_evidence(completed.output)
        adapter = _adapter_identity(mode)
        hash_field = f"{adapter.lower()}_sha256"
        tests = tuple(report["tests"])
        isolation = report["isolation"]
        if (
            report.keys()
            != {"mode", hash_field, "test_bundle_sha256", "tests", "isolation"}
            or report["mode"] != mode
            or report[hash_field] != identity[adapter]
            or report["test_bundle_sha256"] != identity["BUNDLE"]
            or tuple(test["name"] for test in tests) != MODE_TEST_NAMES[mode]
            or not _runtime_isolated(isolation)
            or not all(
                test.keys() == {"name", "passed", "evidence"}
                and type(test["passed"]) is bool
                for test in tests
            )
        ):
            return "integrity_error", (), None
        canonical = {"payment": CANONICAL_PAYMENT}
        checks = {
            "provider_v1_contract": (CANONICAL_PAYMENT,),
            "provider_v2_contract": (
                {
                    "amount": 100,
                    (
                        "payment_id" if fixture == "primary" else "receipt_id"
                    ): "demo-001",
                },
            ),
            "legacy_v1_canonical_output": (canonical,),
            "legacy_v2_missing_field": (LEGACY_V2_FAILURE,),
            "candidate_v2_canonical_output": (canonical,),
            "applied_v2_canonical_output": (canonical,),
        }
        if any(
            test["passed"]
            and not any(
                _same_json(test["evidence"], allowed)
                for allowed in checks[test["name"]]
            )
            for test in tests
        ):
            return "integrity_error", (), None
        if completed.code == 0 and all(test["passed"] for test in tests):
            return "passed", tests, isolation
        if (
            mode == "candidate"
            and completed.code == 20
            and all(test["passed"] for test in tests[:-1])
            and not tests[-1]["passed"]
        ):
            sanitized = {**tests[-1], "evidence": "candidate regression check failed"}
            return "tests_failed", (*tests[:-1], sanitized), isolation
        return "integrity_error", (), None
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return "integrity_error", (), None


def _harness_log(
    mode: HarnessMode,
    identity: dict[str, str],
    tests: tuple[dict[str, Any], ...],
    runtime: dict[str, Any],
) -> str:
    adapter = _adapter_identity(mode)
    return json.dumps(
        {
            "mode": mode,
            f"{adapter.lower()}_sha256": identity[adapter],
            "test_bundle_sha256": identity["BUNDLE"],
            "tests": tests,
            "isolation": runtime,
        },
        sort_keys=True,
    )


def _image_identity(completed: _Completed) -> tuple[str, str]:
    if completed.code != 0 or completed.truncated:
        raise ValueError(
            "could not inspect the validation image. Check Docker and rebuild."
        )
    image = json.loads(completed.output)
    identity = image["Id"]
    config = image["Config"]
    if (
        not re.fullmatch(r"sha256:[0-9a-f]{64}", identity)
        or image["Os"] != "linux"
        or image["Architecture"] not in {"arm64", "amd64"}
        or (config["Labels"] or {}).get("org.schemashield.validation") != "m3"
        or tuple(config["Entrypoint"]) != ENTRYPOINT
        or config.get("Cmd")
        or config.get("Volumes")
    ):
        raise ValueError("local image does not match the trusted validation recipe")
    return identity, f"linux/{image['Architecture']}"


def passing_evidence(
    result: ValidationResult, candidate_hash: str, bundle: str
) -> bool:
    """Check the saved receipt against the fixed harness protocol."""
    return (
        isinstance(result, ValidationResult)
        and result.candidate_sha256 == candidate_hash
        and _verified_evidence(result, candidate_hash, bundle, "candidate", "passed", 0)
    )


def candidate_test_failed(
    result: ValidationResult, candidate_hash: str, bundle: str
) -> bool:
    return (
        isinstance(result, ValidationResult)
        and result.candidate_sha256 == candidate_hash
        and _verified_evidence(
            result, candidate_hash, bundle, "candidate", "tests_failed", 20
        )
    )


def passing_verification(
    result: VerificationResult, mode: VerificationMode, adapter_hash: str, bundle: str
) -> bool:
    return (
        isinstance(result, VerificationResult)
        and result.adapter_sha256 == adapter_hash
        and _verified_evidence(result, adapter_hash, bundle, mode, "passed", 0)
    )


def _verified_evidence(
    result: ValidationResult | VerificationResult,
    adapter_hash: str,
    bundle: str,
    mode: HarnessMode,
    expected: ValidationStatus,
    exit_code: int,
) -> bool:
    if (
        type(result.receipt_schema_version) is not int
        or result.receipt_schema_version != 2
        or result.status != expected
        or type(result.exit_code) is not int
        or result.exit_code != exit_code
        or result.cleanup_confirmed is not True
        or result.output_truncated is not False
        or result.mode != mode
        or result.test_bundle_sha256 != bundle
        or not isinstance(result.log, str)
        or not isinstance(result.image_id, str)
        or not re.fullmatch(r"sha256:[0-9a-f]{64}", result.image_id)
        or result.image_platform not in ("linux/arm64", "linux/amd64")
        or result.fixture not in ("primary", "holdout")
        or not isinstance(result.resource_attempt_id, str)
        or not re.fullmatch(r"[0-9a-f]{32}", result.resource_attempt_id)
        or not isinstance(result.isolation, dict)
        or not isinstance(result.tests, (list, tuple))
        or type(result.duration_ms) is not int
        or not 0 <= result.duration_ms <= MAX_VALIDATION_SECONDS * 1000
    ):
        return False
    try:
        log = result.log.encode("utf-8")
        if len(log) > MAX_OUTPUT:
            return False
        status, tests, runtime = _evidence(
            _Completed(exit_code, log),
            {_adapter_identity(mode): adapter_hash, "BUNDLE": bundle},
            mode,
            result.fixture,
        )
        required = {
            **_HOST_ISOLATION,
            "runtime": runtime,
            "candidate_mount": {"target": MOUNT_TARGET, "read_only": True},
            "container_image_id": result.image_id,
            "entrypoint": list(ENTRYPOINT),
            "host_deadline_seconds": MAX_VALIDATION_SECONDS,
        }
        return (
            status == expected
            and _same_json(result.tests, tests)
            and _same_json(result.isolation, required)
        )
    except (ValueError, TypeError, RecursionError):
        return False


class DockerRunner:
    def __init__(self, *, benchmark_holdout: bool = False) -> None:
        self._image = BENCHMARK_IMAGE if benchmark_holdout else IMAGE
        self._fixture: Literal["primary", "holdout"] = (
            "holdout" if benchmark_holdout else "primary"
        )

    def validate(
        self, workspace: Path, candidate: VerifiedCandidate
    ) -> ValidationResult:
        proposal = candidate.proposal
        receipt = ValidationResult(
            "unavailable", proposal.candidate_sha256, receipt_schema_version=2
        )
        if proposal.candidate_sha256 != sha256(proposal.content).hexdigest():
            return replace(
                receipt, status="integrity_error", detail="candidate bytes changed"
            )
        return self._run(
            workspace,
            proposal.content,
            receipt,
            {
                "CANDIDATE": proposal.candidate_sha256,
                "SOURCE": proposal.source_sha256,
                "OLD_CONTRACT": proposal.old_contract_sha256,
                "TARGET_CONTRACT": proposal.target_contract_sha256,
            },
        )

    def verify_source(
        self,
        workspace: Path,
        mode: VerificationMode,
        content: bytes,
        *,
        owner: Path | None = None,
    ) -> VerificationResult:
        if mode not in ("baseline", "applied", "restored"):
            raise ValueError("unsupported source verification mode")
        digest = sha256(content).hexdigest()
        receipt = VerificationResult(
            "unavailable", digest, mode, receipt_schema_version=2
        )
        if not 0 < len(content) <= MAX_INPUT_BYTES:
            return replace(
                receipt, status="integrity_error", detail="invalid adapter size"
            )
        identity = {"ADAPTER": digest}
        try:
            for key, relative in (
                ("SOURCE", ADAPTER_PATH),
                ("OLD_CONTRACT", CONTRACT_V1),
                ("TARGET_CONTRACT", CONTRACT_V2),
            ):
                data = read_registered_file(
                    workspace, relative, directory=(), suffix=Path(relative).suffix
                )
                identity[key] = sha256(data).hexdigest()
        except (OSError, ValueError):
            return replace(
                receipt, detail="trusted source verification inputs are unavailable"
            )
        return self._run(workspace, content, receipt, identity, owner=owner)

    @staticmethod
    def _reconcile(
        journal: ResourceJournal,
        resource: Resource,
        binary: str | None,
        deadline: float,
    ) -> Recovery:
        try:
            if binary is None:
                return reconcile_resource(journal, resource, None)
            prefix = _docker_prefix(binary, resource.directory / "docker-config")
            env = {"PATH": os.defpath, "HOME": str(resource.directory)}
            return reconcile_resource(
                journal,
                resource,
                lambda args: _command([*prefix, *args], deadline, env),
            )
        except (OSError, ValueError, TypeError, RecursionError):
            return Recovery("storage_error", resource.attempt_id)

    def recover(self, workspace: Path) -> Recovery:
        """Reconcile only the current workspace's interrupted validation."""
        try:
            with validation_lock(workspace) as (runtime, _):
                journal = ResourceJournal(workspace, runtime)
                resource = journal.load()
                if resource is None:
                    return Recovery("idle")
                return self._reconcile(
                    journal, resource, _docker_binary(), time.monotonic() + 4
                )
        except WorkspaceBusy:
            return Recovery("active")
        except (OSError, ValueError, TypeError, RecursionError):
            return Recovery("storage_error")

    def _run(
        self,
        workspace: Path,
        content: bytes,
        receipt: _RunResult,
        identity: dict[str, str],
        *,
        owner: Path | None = None,
    ) -> _RunResult:
        binary = _docker_binary()
        try:
            with validation_lock(owner or workspace) as (runtime, lease):
                journal = ResourceJournal(owner or workspace, runtime)
                previous = journal.load()
                if previous is not None:
                    recovery = self._reconcile(
                        journal, previous, binary, time.monotonic() + 4
                    )
                    if not recovery.confirmed:
                        return replace(
                            receipt,
                            status="cleanup_failed",
                            resource_attempt_id=previous.attempt_id,
                            cleanup_confirmed=False,
                            detail=(
                                "previous validation cleanup unresolved "
                                f"({recovery.status})"
                            ),
                        )
                if binary is None:
                    return replace(receipt, detail="Docker CLI is missing")
                try:
                    identity["BUNDLE"] = bundle_sha256(workspace)
                except (OSError, ValueError):
                    return replace(
                        receipt,
                        status="integrity_error",
                        detail="trusted validation bundle cannot be read safely",
                    )
                started = time.monotonic()
                resource = journal.prepare()
                return self._validate(
                    binary,
                    journal,
                    lease,
                    resource,
                    content,
                    receipt,
                    identity,
                    started,
                )
        except WorkspaceBusy:
            return replace(
                receipt, detail="another validation is active in this workspace"
            )
        except (OSError, ValueError, TypeError, RecursionError):
            return replace(
                receipt,
                status="cleanup_failed",
                cleanup_confirmed=False,
                detail="validation workspace or cleanup record is unavailable",
            )

    def _validate(
        self,
        binary: str,
        journal: ResourceJournal,
        lease: int,
        resource: Resource,
        content: bytes,
        receipt: _RunResult,
        identity: dict[str, str],
        started: float,
    ) -> _RunResult:
        final_deadline = started + MAX_VALIDATION_SECONDS
        work_deadline = final_deadline - 4
        prefix = _docker_prefix(binary, resource.directory / "docker-config")
        env = {"PATH": os.defpath, "HOME": str(resource.directory)}
        image: str | None = None
        platform: str | None = None
        config: dict[str, Any] | None = None
        runtime: dict[str, Any] | None = None
        tests: tuple[dict[str, Any], ...] = ()
        status: ValidationStatus = "unavailable"
        detail = "Docker could not inspect the trusted validation image"
        result = _Completed(None)
        try:
            with resource.source.open("xb") as stream:
                stream.write(content)
                os.fchmod(stream.fileno(), 0o444)
            result = _command(
                [*prefix, "image", "inspect", "--format", "{{json .}}", self._image],
                work_deadline,
                env,
            )
            if result.timed_out:
                raise TimeoutError("Docker image inspection timed out")
            image, platform = _image_identity(result)
            detail = "Docker could not create the validation container"
            resource = journal.creating(resource, image)
            # If the Python process exits, the create client retains the lease
            # until it exits, preventing a concurrent recovery during creation.
            result = _command(
                [*prefix, *_create_args(resource, image, identity, receipt.mode)],
                work_deadline,
                env,
                pass_fds=(lease,),
            )
            if result.timed_out:
                raise TimeoutError("Docker container creation timed out")
            if result.code != 0 or result.truncated:
                raise ValueError("Docker create did not confirm an identity")
            resource = journal.created(resource, result.output.decode("ascii").strip())
            status = "isolation_error"
            detail = "Docker could not confirm validation ownership and isolation"
            result = _command(
                [
                    *prefix,
                    "container",
                    "inspect",
                    "--format",
                    "{{json .}}",
                    resource.container_id,
                ],
                work_deadline,
                env,
            )
            if result.timed_out:
                raise TimeoutError("Docker container inspection timed out")
            if result.code != 0 or result.truncated:
                raise ValueError("Docker container inspection failed")
            inspected = json.loads(result.output)
            if not resource.owns(inspected):
                raise ValueError("Docker container ownership did not match")
            config = _isolated(inspected, resource.source, image)
            status = "unavailable"
            detail = "Docker could not run the isolated validation"
            result = _command(
                [*prefix, "container", "start", "--attach", resource.container_id],
                work_deadline,
                env,
            )
            status, tests, runtime = _evidence(
                result, identity, receipt.mode, self._fixture
            )
            if runtime is not None:
                config["runtime"] = runtime
            detail = {
                "passed": "",
                "tests_failed": "candidate did not pass the required validation checks",
                "timeout": "validation exceeded its execution deadline",
                "isolation_error": "validation could not confirm runtime isolation",
                "integrity_error": "validation harness rejected the inputs or evidence",
            }[status]
        except TimeoutError:
            status, detail = "timeout", "Docker exceeded the validation deadline"
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            pass
        finally:
            cleanup = self._reconcile(journal, resource, binary, final_deadline)
            if not cleanup.confirmed:
                status = "cleanup_failed"
                detail = f"validation cleanup is unresolved ({cleanup.status})"
        if (
            status == "integrity_error"
            and result.code == 21
            and result.output
            == b"Validation preflight error: test bundle hash mismatch\n"
        ):
            detail = (
                "trusted test bundle hash mismatch. Check the fixture and local image."
            )
        # Only projected, protocol-checked harness evidence is eligible for display.
        log = (
            _harness_log(receipt.mode, identity, tests, runtime)
            if tests and runtime
            else ""
        )

        return replace(
            receipt,
            status=status,
            fixture=self._fixture,
            test_bundle_sha256=identity["BUNDLE"],
            image_id=image,
            image_platform=platform,
            resource_attempt_id=resource.attempt_id,
            exit_code=result.code,
            duration_ms=int((time.monotonic() - started) * 1000),
            log=log,
            output_truncated=result.truncated,
            isolation=config,
            tests=tests,
            cleanup_confirmed=cleanup.confirmed,
            detail=detail,
        )
