"""Loopback API for durable synthetic incidents."""

import sqlite3
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock
from typing import Annotated, Literal
from uuid import UUID

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from schemashield._local_files import InputFileError
from schemashield.api_limits import NEXT_CURSOR, BoundedBody
from schemashield.api_models import (
    AuditEvent,
    CandidateVersion,
    CreateIncident,
    Decision,
    IncidentDetail,
    IncidentSummary,
    Mutation,
    Session,
    Version,
)
from schemashield.api_security import AUTHENTICATE_PATH, LocalBoundary
from schemashield.dashboard import install_dashboard
from schemashield.incident_state import IncidentError
from schemashield.incidents import Incidents
from schemashield.repair import RepairProvider
from schemashield.scenarios import SCENARIOS
from schemashield.workflow import ValidationRunner


class Health(BaseModel):
    status: Literal["ok"]


class ScenarioSummary(BaseModel):
    id: str
    label: str


def create_app(
    workspace: Path | None = None,
    *,
    runner: ValidationRunner | None = None,
    provider: RepairProvider | None = None,
    dashboard_demo: bool = False,
    operator_credential: str | None = None,
    on_shutdown: Callable[[], None] | None = None,
) -> FastAPI:
    root = workspace if workspace is not None else Path.cwd()
    operator_enabled = operator_credential is not None
    operator: Incidents | None = None
    initializing = Lock()

    def service() -> Incidents:
        nonlocal operator
        with initializing:
            if operator is None:
                operator = Incidents(root, runner=runner, provider=provider)
        return operator

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            if operator_enabled:
                await run_in_threadpool(service)
            yield
        finally:
            if on_shutdown is not None:
                on_shutdown()

    application = FastAPI(
        title="SchemaShield",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    application.add_middleware(BoundedBody)
    security = LocalBoundary(application, operator_credential)

    @application.exception_handler(RequestValidationError)
    def request_error(_: Request, _error: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            {"detail": "invalid request parameters or body", "code": "invalid_request"},
            status_code=422,
        )

    @application.exception_handler(IncidentError)
    def incident_error(_: Request, error: IncidentError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=error.status_code)

    def storage_error(_: Request, _error: Exception) -> JSONResponse:
        return JSONResponse(
            {"detail": "incident storage is unavailable"}, status_code=503
        )

    for error in (OSError, InputFileError, sqlite3.DatabaseError):
        application.add_exception_handler(error, storage_error)

    @application.get("/health")
    def health() -> Health:
        return Health(status="ok")

    @application.get("/scenarios")
    def list_scenarios() -> list[ScenarioSummary]:
        return [
            ScenarioSummary(id=scenario.id, label=scenario.label)
            for scenario in SCENARIOS
        ]

    @application.get("/session")
    def session(request: Request, response: Response) -> Session:
        return Session(csrf_token=security.start_session(request, response, "guest"))

    @application.post(AUTHENTICATE_PATH)
    def authenticate(request: Request, response: Response) -> Session:
        token = security.authenticate(request, response)
        if token is None:
            raise HTTPException(status_code=401, detail="operator credential refused")
        return Session(csrf_token=token)

    @application.post("/incidents", response_model=IncidentDetail, status_code=201)
    def create(payload: CreateIncident) -> dict:
        return service().create(payload.scenario_id)

    @application.get("/incidents", response_model=list[IncidentSummary])
    def list_incidents(
        response: Response,
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        after: UUID | None = None,
    ) -> list[dict]:
        rows = service().list_incidents(
            limit=limit + 1, after=str(after) if after else None
        )
        if len(rows) > limit:
            response.headers[NEXT_CURSOR] = rows[limit - 1]["id"]
        return rows[:limit]

    @application.get("/incidents/{incident_id}", response_model=IncidentDetail)
    def detail(incident_id: UUID) -> dict:
        return service().detail(str(incident_id))

    @application.get("/incidents/{incident_id}/events", response_model=list[AuditEvent])
    def events(
        incident_id: UUID,
        response: Response,
        limit: Annotated[int, Query(ge=1, le=25)] = 20,
        after: Annotated[int | None, Query(ge=1, le=2**63 - 1)] = None,
        order: Literal["asc", "desc"] = "asc",
    ) -> list[dict]:
        rows = service().events(
            str(incident_id), limit=limit + 1, after=after, newest_first=order == "desc"
        )
        if len(rows) > limit:
            response.headers[NEXT_CURSOR] = str(rows[limit - 1]["sequence"])
        return rows[:limit]

    @application.get(
        "/incidents/{incident_id}/mutations", response_model=list[Mutation]
    )
    def mutations(
        incident_id: UUID,
        response: Response,
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        after: UUID | None = None,
    ) -> list[dict]:
        rows = service().mutations(
            str(incident_id), limit=limit + 1, after=str(after) if after else None
        )
        if len(rows) > limit:
            response.headers[NEXT_CURSOR] = rows[limit - 1]["id"]
        return rows[:limit]

    @application.post("/incidents/{incident_id}/analyze", response_model=IncidentDetail)
    def analyze(incident_id: UUID, payload: Version | None = None) -> dict:
        return service().analyze(
            str(incident_id), payload.expected_version if payload else None
        )

    @application.post("/incidents/{incident_id}/propose", response_model=IncidentDetail)
    def propose(incident_id: UUID, payload: Version | None = None) -> dict:
        return service().propose(
            str(incident_id), payload.expected_version if payload else None
        )

    @application.post(
        "/incidents/{incident_id}/validate", response_model=IncidentDetail
    )
    def validate(incident_id: UUID, payload: Version | None = None) -> dict:
        return service().validate(
            str(incident_id), payload.expected_version if payload else None
        )

    @application.post(
        "/incidents/{incident_id}/decision", response_model=IncidentDetail
    )
    def decide(incident_id: UUID, payload: Decision) -> dict:
        return service().decide(
            str(incident_id),
            payload.expected_version,
            payload.candidate_hash,
            payload.decision,
        )

    @application.post("/incidents/{incident_id}/apply", response_model=IncidentDetail)
    def apply(incident_id: UUID, payload: CandidateVersion) -> dict:
        return service().apply(
            str(incident_id), payload.expected_version, payload.candidate_hash
        )

    @application.post(
        "/incidents/{incident_id}/rollback", response_model=IncidentDetail
    )
    def rollback(incident_id: UUID, payload: Version) -> dict:
        return service().rollback(str(incident_id), payload.expected_version)

    install_dashboard(application, service, demo=dashboard_demo, provider=provider)
    return application


app = create_app()
