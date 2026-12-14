"""Loopback request checks and launch-scoped operator authorization."""

import hmac
import ipaddress
import re
import secrets
from collections.abc import Awaitable, Callable
from hashlib import sha256
from typing import Literal

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

OPERATOR_HEADER = "X-SchemaShield-Operator-Credential"
AUTHENTICATE_PATH = "/session/authenticate"
_HOST = re.compile(r"(127\.0\.0\.1|localhost|\[::1\])(?::([0-9]{1,5}))?", re.I)
_HEX = re.compile(r"[a-f0-9]{64}")
_CREDENTIAL = re.compile(r"[A-Za-z0-9_-]{43}")
_PUBLIC_GET = {
    "/",
    "/health",
    "/scenarios",
    "/openapi.json",
    "/session",
    "/dashboard/assets/dashboard.css",
    "/dashboard/assets/dashboard.js",
}
_SessionRole = Literal["guest", "operator"]


def _error(detail: str, status: int = 403) -> JSONResponse:
    return JSONResponse(
        {"detail": detail}, status_code=status, headers={"Cache-Control": "no-store"}
    )


def _cookie_name(host: str, role: _SessionRole) -> str:
    # Browsers share cookies across ports. Separate names avoid overwriting
    # sessions when two local demos run on the same hostname.
    _, _, port = host.rpartition(":")
    return f"schemashield_{role}_{port if port.isascii() and port.isdigit() else '80'}"


class LocalBoundary:
    def __init__(self, app: FastAPI, operator_credential: str | None) -> None:
        self._key = secrets.token_bytes(32)
        self._credential_digest = None
        if operator_credential is not None:
            if not _CREDENTIAL.fullmatch(operator_credential):
                raise ValueError("operator credential must be a 32-byte URL-safe token")
            self._credential_digest = sha256(
                operator_credential.encode("ascii")
            ).digest()
        app.middleware("http")(self.guard)

    def _mac(self, purpose: str, host: str, role: _SessionRole, nonce: str) -> str:
        data = f"{purpose}\n{host}\n{role}\n{nonce}".encode("ascii")
        return hmac.digest(self._key, data, "sha256").hex()

    def start_session(
        self, request: Request, response: Response, role: _SessionRole
    ) -> str:
        host = request.headers["host"].lower()
        nonce = secrets.token_hex(32)
        response.set_cookie(
            _cookie_name(host, role),
            f"{nonce}.{self._mac('cookie', host, role, nonce)}",
            httponly=True,
            samesite="strict",
        )
        return self._mac("csrf", host, role, nonce)

    def authenticate(self, request: Request, response: Response) -> str | None:
        values = request.headers.getlist(OPERATOR_HEADER)
        if (
            self._credential_digest is None
            or len(values) != 1
            or not _CREDENTIAL.fullmatch(values[0])
            or not hmac.compare_digest(
                sha256(values[0].encode("ascii")).digest(), self._credential_digest
            )
        ):
            return None
        return self.start_session(request, response, "operator")

    def _session(self, request: Request, host: str, role: _SessionRole) -> str | None:
        value = request.cookies.get(_cookie_name(host, role), "")
        nonce, _, signature = value.partition(".")
        if (
            _HEX.fullmatch(nonce)
            and _HEX.fullmatch(signature)
            and hmac.compare_digest(signature, self._mac("cookie", host, role, nonce))
        ):
            return nonce
        return None

    async def guard(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        path = request.scope["path"]
        hosts = request.headers.getlist("host")
        host = _HOST.fullmatch(hosts[0]) if len(hosts) == 1 else None
        try:
            local = (
                request.client is not None
                and ipaddress.ip_address(request.client.host).is_loopback
            )
        except ValueError:
            local = False
        if (
            not local
            or host is None
            or (host[2] is not None and not 1 <= int(host[2]) <= 65535)
        ):
            return _error("loopback client and Host required")

        authority = hosts[0].lower()
        origins = request.headers.getlist("origin")
        if (origins and origins != [f"http://{authority}"]) or any(
            value not in {"same-origin", "none"}
            for value in request.headers.getlist("sec-fetch-site")
        ):
            return _error("same-origin request required")

        if request.method != "GET" or path not in _PUBLIC_GET:
            login = request.method == "POST" and path == AUTHENTICATE_PATH
            role: _SessionRole = "guest" if login else "operator"
            session = self._session(request, authority, role)
            if not login and session is None:
                return _error("operator sign-in required", 401)
            tokens = request.headers.getlist("x-csrf-token")
            if (
                session is None
                or len(tokens) != 1
                or not _HEX.fullmatch(tokens[0])
                or not hmac.compare_digest(
                    tokens[0], self._mac("csrf", authority, role, session)
                )
            ):
                return _error("session CSRF token required")

        if request.method == "POST":
            types = request.headers.getlist("content-type")
            if types and (
                len(types) != 1
                or types[0].split(";", 1)[0].strip() != "application/json"
            ):
                return _error("JSON request required", 422)

        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response
