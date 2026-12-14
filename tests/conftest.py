"""Authorized fixture copies and explicitly mocked validation transcripts for M4."""

import json
import secrets
import shutil
from collections.abc import Awaitable, Callable
from hashlib import sha256
from pathlib import Path

import pytest
from httpx import AsyncClient

from schemashield._validation_bundle import (
    BUNDLE_FILES,
    MODE_TEST_NAMES,
    VerificationMode,
    bundle_sha256,
)
from schemashield.api_security import AUTHENTICATE_PATH, OPERATOR_HEADER
from schemashield.policy import VerifiedCandidate
from schemashield.repair import HINT_PATH
from schemashield.validation import (
    ENTRYPOINT,
    MAX_VALIDATION_SECONDS,
    ValidationResult,
    VerificationResult,
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def operator_credential() -> str:
    return secrets.token_urlsafe(32)


@pytest.fixture
def operator_login() -> Callable[[AsyncClient, str], Awaitable[None]]:
    async def login(client: AsyncClient, credential: str) -> None:
        guest = await client.get("/session")
        assert guest.status_code == 200
        assert "httponly" in guest.headers["set-cookie"].lower()
        assert "samesite=strict" in guest.headers["set-cookie"].lower()
        operator = await client.post(
            AUTHENTICATE_PATH,
            headers={
                OPERATOR_HEADER: credential,
                "X-CSRF-Token": guest.json()["csrf_token"],
            },
        )
        assert operator.status_code == 200
        assert "httponly" in operator.headers["set-cookie"].lower()
        assert "samesite=strict" in operator.headers["set-cookie"].lower()
        client.headers["X-CSRF-Token"] = operator.json()["csrf_token"]

    return login


@pytest.fixture
def m4_workspace(tmp_path: Path) -> Path:
    for name in (*BUNDLE_FILES, HINT_PATH):
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)
    return tmp_path


def mark_current_receipt(payload: dict) -> None:
    """Supply explicitly mocked H4 inspect evidence for a historical test template."""
    payload.update(
        receipt_schema_version=2,
        fixture="primary",
        image_platform="linux/arm64",
        resource_attempt_id="d" * 32,
    )
    payload["isolation"].update(
        container_image_id=payload["image_id"],
        entrypoint=list(ENTRYPOINT),
        host_deadline_seconds=MAX_VALIDATION_SECONDS,
    )


class MockValidation:
    def __init__(self, failure: bool = False) -> None:
        self.failure = failure
        self.calls = 0
        self.source_checks: list[tuple[VerificationMode, bytes]] = []

    def validate(
        self, workspace: Path, candidate: VerifiedCandidate
    ) -> ValidationResult:
        self.calls += 1
        demo = json.loads((ROOT / "docs/m3-demo.json").read_text())
        payload = demo["attempts"][0]["validation"]
        mark_current_receipt(payload)
        assert candidate.proposal.candidate_sha256 == payload["candidate_sha256"]
        # The saved transcript predates changes to the bundled dependency files.
        bundle = bundle_sha256(workspace)
        payload["test_bundle_sha256"] = bundle
        log = json.loads(payload["log"])
        log["test_bundle_sha256"] = bundle
        log["mode"] = "candidate"
        if self.failure:
            payload["status"], payload["exit_code"] = "tests_failed", 20
            payload["tests"][-1]["passed"] = False
            payload["tests"][-1]["evidence"] = "candidate regression check failed"
            log["tests"] = payload["tests"]
        payload["log"] = json.dumps(log)
        return ValidationResult(**payload)

    def verify_source(
        self,
        workspace: Path,
        mode: VerificationMode,
        content: bytes,
    ) -> VerificationResult:
        self.source_checks.append((mode, content))
        demo = json.loads((ROOT / "docs/m3-demo.json").read_text())
        payload = demo["attempts"][0]["validation"]
        mark_current_receipt(payload)
        digest = sha256(content).hexdigest()
        bundle = bundle_sha256(workspace)
        tests = {test["name"]: test for test in payload["tests"]}
        tests["applied_v2_canonical_output"] = {
            **tests["candidate_v2_canonical_output"],
            "name": "applied_v2_canonical_output",
        }
        selected = tuple(tests[name] for name in MODE_TEST_NAMES[mode])
        log = {
            "mode": mode,
            "adapter_sha256": digest,
            "test_bundle_sha256": bundle,
            "isolation": payload["isolation"]["runtime"],
            "tests": selected,
        }
        del payload["candidate_sha256"]
        payload.update(test_bundle_sha256=bundle, tests=selected, log=json.dumps(log))
        return VerificationResult(adapter_sha256=digest, mode=mode, **payload)


@pytest.fixture
def mock_m4_validation() -> MockValidation:
    return MockValidation()


@pytest.fixture
def mock_m4_test_failure() -> MockValidation:
    return MockValidation(failure=True)


@pytest.fixture
def mock_current_receipt():
    return mark_current_receipt
