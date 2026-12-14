"""Shared identity for the immutable image inputs and test protocol."""

import hashlib
from pathlib import Path
from typing import Literal, TypeAlias

from schemashield._local_files import read_registered_file

ADAPTER_PATH = "demo/consumer/adapter.py"
CONTRACT_V1 = "demo/providers/contracts/v1.json"
CONTRACT_V2 = "demo/providers/contracts/v2.json"
ORIGINAL_TEST_NAMES = (
    "provider_v1_contract",
    "provider_v2_contract",
    "legacy_v1_canonical_output",
    "legacy_v2_missing_field",
)
TEST_NAMES = (*ORIGINAL_TEST_NAMES, "candidate_v2_canonical_output")
VerificationMode: TypeAlias = Literal["baseline", "applied", "restored"]
HarnessMode: TypeAlias = Literal["candidate", "baseline", "applied", "restored"]
MODE_TEST_NAMES: dict[HarnessMode, tuple[str, ...]] = {
    "candidate": TEST_NAMES,
    "baseline": ORIGINAL_TEST_NAMES,
    "applied": ("provider_v2_contract", "applied_v2_canonical_output"),
    "restored": ORIGINAL_TEST_NAMES,
}

CANONICAL_PAYMENT = {"transaction_id": "demo-001", "amount": 100}
LEGACY_V2_FAILURE = {"error": "KeyError", "args": ["transaction_id"]}
BUNDLE_FILES = (
    "Dockerfile.validation",
    "Dockerfile.validation.dockerignore",
    ADAPTER_PATH,
    "demo/__init__.py",
    "demo/providers/__init__.py",
    "demo/providers/v1.py",
    "demo/providers/v2.py",
    CONTRACT_V1,
    CONTRACT_V2,
    "pyproject.toml",
    "src/schemashield/__init__.py",
    "src/schemashield/_local_files.py",
    "src/schemashield/_validation_bundle.py",
    "uv.lock",
    "validation/harness.py",
)


def bundle_sha256(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(BUNDLE_FILES):
        data = read_registered_file(root, path, directory=(), suffix=Path(path).suffix)
        digest.update(path.encode("utf-8") + b"\x00")
        digest.update(hashlib.sha256(data).digest())
    return digest.hexdigest()
