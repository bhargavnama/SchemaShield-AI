"""Fixed validation harness. This file is invoked inside the trusted Docker image."""

import asyncio
import fcntl
import hashlib
import json
import os
import socket
import struct
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

from httpx import ASGITransport, AsyncClient
from openapi_schema_validator import OAS30Validator
from openapi_spec_validator import OpenAPIV30SpecValidator

ROOT = Path("/trusted")
CANDIDATE = Path("/candidate/adapter.py")
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from demo.providers import v1, v2  # noqa: E402
from schemashield._validation_bundle import (  # noqa: E402
    ADAPTER_PATH,
    CANONICAL_PAYMENT,
    CONTRACT_V1,
    CONTRACT_V2,
    LEGACY_V2_FAILURE,
    MODE_TEST_NAMES,
    bundle_sha256,
)

ENDPOINT = "/payments/demo-001"
_WORKERS = {
    "legacy-v1": ("v1", ROOT / ADAPTER_PATH, "SOURCE"),
    "legacy-v2": ("v2", ROOT / ADAPTER_PATH, "SOURCE"),
    "candidate-v2": ("v2", CANDIDATE, "CANDIDATE"),
    "mounted-v1": ("v1", CANDIDATE, "ADAPTER"),
    "mounted-v2": ("v2", CANDIDATE, "ADAPTER"),
}


class IsolationError(ValueError):
    """The container runtime view does not meet a required isolation control."""


def checked_bytes(path: Path, kind: str) -> bytes:
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != os.environ[f"SCHEMASHIELD_{kind}_SHA256"]:
        raise ValueError(f"{kind} hash mismatch")
    return data


def check_isolation() -> dict[str, object]:
    fields = dict(
        line.split(":", 1)
        for line in Path("/proc/self/status").read_text().splitlines()
    )
    mounts = {
        parts[1]: (parts[2], set(parts[3].split(",")))
        for line in Path("/proc/mounts").read_text().splitlines()
        if (parts := line.split())
    }
    interfaces = sorted(name for _, name in socket.if_nameindex())
    # Linux may create inactive tunnel devices in a fresh network namespace.
    # SIOCGIFFLAGS identifies which interfaces can carry traffic. With no
    # NET_ADMIN capability, the adapter cannot activate the inactive devices.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        active = [
            name
            for name in interfaces
            if struct.unpack_from(
                "H",
                fcntl.ioctl(probe, 0x8913, struct.pack("16s24x", name.encode())),
                16,
            )[0]
            & 1
        ]
    ipv4_routes = Path("/proc/net/route").read_text().splitlines()[1:]
    ipv6_routes = Path("/proc/net/ipv6_route").read_text().splitlines()
    routed = {route.split()[0] for route in ipv4_routes}
    routed.update(route.split()[-1] for route in ipv6_routes)
    capabilities = {
        key: int(fields[key].strip(), 16) for key in ("CapEff", "CapBnd", "CapPrm")
    }
    scratch_fs, scratch_flags = mounts["/tmp"]
    checks = {
        "uid and gid": (os.geteuid(), os.getegid()) == (65532, 65532),
        "empty capability sets": not any(capabilities.values()),
        "no new privileges": fields["NoNewPrivs"].strip() == "1",
        "seccomp filter": fields["Seccomp"].strip() == "2",
        "read-only root": "ro" in mounts["/"][1],
        "read-only candidate": "ro" in mounts[str(CANDIDATE)][1],
        "restricted scratch tmpfs": scratch_fs == "tmpfs"
        and {"rw", "nodev", "nosuid", "noexec"} <= scratch_flags,
        "only loopback is active and routed": active == ["lo"] and routed <= {"lo"},
        "no Docker socket": not Path("/var/run/docker.sock").exists(),
    }
    if missing := [name for name, passed in checks.items() if not passed]:
        raise IsolationError("failed runtime checks: " + ", ".join(missing))
    return {
        "uid": os.geteuid(),
        "gid": os.getegid(),
        "capabilities": capabilities,
        "no_new_privileges": True,
        "seccomp_mode": 2,
        "network_interfaces": interfaces,
        "active_network_interfaces": active,
        "routed_network_interfaces": sorted(routed),
        "root_read_only": True,
        "candidate_read_only": True,
        "scratch_fs": scratch_fs,
        "scratch_flags": sorted(scratch_flags),
    }


async def check_provider(version: str, contract: dict) -> dict:
    app = v1.app if version == "v1" else v2.app
    async with AsyncClient(
        transport=ASGITransport(app), base_url="http://fixture"
    ) as client:
        served = await client.get("/openapi.json")
        payment = await client.get(ENDPOINT)
    assert served.status_code == 200 and served.json() == contract
    assert (
        payment.status_code == 200
        and payment.headers["content-type"] == "application/json"
    )
    OpenAPIV30SpecValidator(contract).validate()
    schema = contract["paths"][ENDPOINT]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]
    OAS30Validator(contract).evolve(schema=schema).validate(payment.json())
    return payment.json()


async def worker(mode: str) -> dict[str, object]:
    version, path, identity = _WORKERS[mode]
    data = checked_bytes(path, identity)
    adapter = ModuleType("validation_adapter")
    exec(compile(data, str(path), "exec"), adapter.__dict__)
    app = v1.app if version == "v1" else v2.app
    async with AsyncClient(
        transport=ASGITransport(app), base_url="http://fixture"
    ) as client:
        try:
            return {"payment": await adapter.get_payment(client)}
        except KeyError as exc:
            return {"error": "KeyError", "args": list(exc.args)}


def run_worker(mode: str, expected: dict[str, object]) -> dict[str, object]:
    process = subprocess.run(
        [sys.executable, "-IBu", __file__, "--worker", mode],
        check=False,
        capture_output=True,
        timeout=10,
    )
    if process.returncode != 0 or len(process.stdout) > 8192 or process.stderr:
        raise AssertionError(f"{mode} worker failed with exit {process.returncode}")
    result = json.loads(process.stdout)
    if result != expected:
        raise AssertionError(f"{mode} output differs from the regression fixture")
    return result


def main() -> int:
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        print(json.dumps(asyncio.run(worker(sys.argv[2]))))
        return 0

    try:
        isolation = check_isolation()
        bundle = bundle_sha256(ROOT)
        if bundle != os.environ["SCHEMASHIELD_BUNDLE_SHA256"]:
            raise ValueError("test bundle hash mismatch")
        mode = os.environ["SCHEMASHIELD_MODE"]
        test_names = MODE_TEST_NAMES[mode]
        identity = "CANDIDATE" if mode == "candidate" else "ADAPTER"
        source = checked_bytes(ROOT / ADAPTER_PATH, "SOURCE")
        mounted = checked_bytes(CANDIDATE, identity)
        if mode in {"baseline", "restored"} and mounted != source:
            raise ValueError("mounted adapter differs from the trusted original")
        old = json.loads(checked_bytes(ROOT / CONTRACT_V1, "OLD_CONTRACT"))
        target = json.loads(checked_bytes(ROOT / CONTRACT_V2, "TARGET_CONTRACT"))
    except IsolationError as exc:
        print(f"Validation isolation error: {exc}")
        return 22
    except (OSError, KeyError, ValueError) as exc:
        print(f"Validation preflight error: {exc}")
        return 21

    original_worker = "legacy" if mode == "candidate" else "mounted"
    canonical = {"payment": CANONICAL_PAYMENT}
    checks: dict[str, Callable[[], dict[str, object]]] = {
        "provider_v1_contract": lambda: asyncio.run(check_provider("v1", old)),
        "provider_v2_contract": lambda: asyncio.run(check_provider("v2", target)),
        "legacy_v1_canonical_output": lambda: run_worker(
            f"{original_worker}-v1", canonical
        ),
        "legacy_v2_missing_field": lambda: run_worker(
            f"{original_worker}-v2", LEGACY_V2_FAILURE
        ),
        "candidate_v2_canonical_output": lambda: run_worker("candidate-v2", canonical),
        "applied_v2_canonical_output": lambda: run_worker("mounted-v2", canonical),
    }
    tests = []
    for name in test_names:
        try:
            tests.append({"name": name, "passed": True, "evidence": checks[name]()})
        except Exception as exc:
            tests.append({"name": name, "passed": False, "evidence": str(exc)[:512]})
    result = {
        "mode": mode,
        "test_bundle_sha256": bundle,
        f"{identity.lower()}_sha256": os.environ[f"SCHEMASHIELD_{identity}_SHA256"],
        "isolation": isolation,
        "tests": tests,
    }
    print(json.dumps(result, sort_keys=True))
    if all(test["passed"] for test in tests):
        return 0
    if mode == "candidate" and all(test["passed"] for test in tests[:-1]):
        return 20
    return 21


if __name__ == "__main__":
    sys.exit(main())
