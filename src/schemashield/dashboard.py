"""Same-origin dashboard shell and safe, fixed demonstration routes."""

from collections.abc import Callable
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from schemashield.api_models import Hash, Version
from schemashield.dashboard_verification import baseline, verify_integration
from schemashield.incident_state import State
from schemashield.incidents import Incidents
from schemashield.local_model import MODEL, OllamaRepairProvider
from schemashield.repair import DeterministicRepairProvider, RepairProvider
from schemashield.validation import VerificationResult
from schemashield.workflow import MAX_ATTEMPTS

_ASSETS = Path(__file__).with_name("dashboard_assets")
_FILES = {"dashboard.css": "text/css", "dashboard.js": "text/javascript"}
_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'; object-src 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
}


class DashboardConfig(BaseModel):
    repair_provider: str
    max_attempts: int
    demo_workspace: bool


class SourceEvidence(BaseModel):
    live_sha256: Hash
    passed: bool
    result: VerificationResult


class IntegrationEvidence(SourceEvidence):
    state: State
    version: int


def install_dashboard(
    app: FastAPI,
    service: Callable[[], Incidents],
    *,
    demo: bool,
    provider: RepairProvider | None,
) -> None:
    @app.get("/", response_class=FileResponse)
    def index() -> FileResponse:
        return FileResponse(
            _ASSETS / "index.html", media_type="text/html", headers=_HEADERS
        )

    @app.get("/dashboard/assets/{name}", include_in_schema=False)
    def asset(name: str) -> FileResponse:
        if name not in _FILES:
            raise HTTPException(status_code=404)
        return FileResponse(_ASSETS / name, media_type=_FILES[name], headers=_HEADERS)

    @app.get("/dashboard/config", response_model=DashboardConfig)
    def config() -> DashboardConfig:
        deterministic = provider is None or isinstance(
            provider, DeterministicRepairProvider
        )
        label = "Deterministic" if deterministic else "Configured"
        if isinstance(provider, OllamaRepairProvider):
            label = f"Local Ollama · {MODEL}"
        return DashboardConfig(
            repair_provider=label,
            max_attempts=MAX_ATTEMPTS,
            demo_workspace=demo,
        )

    @app.post("/incidents/{incident_id}/verify", response_model=IntegrationEvidence)
    def verify(incident_id: UUID, payload: Version) -> dict:
        return verify_integration(service(), str(incident_id), payload.expected_version)

    if demo:

        @app.post("/demo/baseline", response_model=SourceEvidence)
        def check_baseline() -> dict:
            return baseline(service())
