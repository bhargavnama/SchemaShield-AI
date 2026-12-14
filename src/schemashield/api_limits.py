"""Bound transmitted POST bodies before FastAPI parses or validates them."""

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

MAX_REQUEST_BYTES = 4096
NEXT_CURSOR = "X-SchemaShield-Next-Cursor"


class BoundedBody:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST":
            await self.app(scope, receive, send)
            return

        async def reject() -> None:
            await JSONResponse(
                {"detail": "request body exceeds 4096 bytes", "code": "body_too_large"},
                status_code=413,
                headers={"Cache-Control": "no-store"},
            )(scope, receive, send)

        for key, value in scope["headers"]:
            if key.lower() == b"content-length" and value.isdigit():
                digits = value.lstrip(b"0")
                if len(digits) > 4 or int(digits or b"0") > MAX_REQUEST_BYTES:
                    await reject()
                    return

        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(chunk) > MAX_REQUEST_BYTES - len(body):
                await reject()
                return
            body.extend(chunk)
            if not message.get("more_body", False):
                break

        buffered = bytes(body)
        delivered = False

        async def replay():
            nonlocal delivered
            if delivered:
                return await receive()
            delivered = True
            return {"type": "http.request", "body": buffered, "more_body": False}

        await self.app(scope, replay, send)
