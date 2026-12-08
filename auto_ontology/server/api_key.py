"""API-key gate in front of every route.

The original deployment put FastAPI behind a private Next.js gateway that
signed callers in and then forwarded ``x-auto-ontology-user-id``; the routes
trust that header without checking it (see ``identity.py``). This project has
no gateway: the MCP server calls FastAPI directly as one service account. So
this middleware takes the gateway's place:

* every request must carry ``x-api-key`` matching ``AUTO_ONTOLOGY_API_KEY``,
  otherwise it gets a 401 before any route runs;
* once the key checks out, ``x-auto-ontology-user-id`` is overwritten with the
  configured service-account id, so a caller holding the key still cannot
  pose as some other user.

Routes keep calling ``resolve_internal_user`` exactly as before.
"""

from __future__ import annotations

import hmac
import json
import os

from starlette.types import ASGIApp, Receive, Scope, Send

from auto_ontology.server.identity import INTERNAL_USER_HEADER

API_KEY_HEADER = "x-api-key"
API_KEY_ENV = "AUTO_ONTOLOGY_API_KEY"
USER_ID_ENV = "AUTO_ONTOLOGY_USER_ID"
DEFAULT_SERVICE_USER_ID = "mcp-service-account"

# Paths that work without a credential: liveness probes, FastAPI's own
# Swagger UI / ReDoc / schema, and the static definitions UI (/ui). These pages
# only describe or display; every API call made from them still needs the key.
# Swagger's "Authorize" button and the /ui key prompt send it as x-api-key.
OPEN_PATH_PREFIXES = ("/api/health", "/docs", "/redoc", "/openapi.json", "/ui")


def configured_api_key() -> str:
    """The expected key, or an error explaining how to set it."""
    key = (os.environ.get(API_KEY_ENV) or "").strip()
    if not key:
        raise RuntimeError(
            f"{API_KEY_ENV} is not set. Add it to .env; the MCP server must "
            "send the same value."
        )
    return key


def service_user_id() -> str:
    return (os.environ.get(USER_ID_ENV) or "").strip() or DEFAULT_SERVICE_USER_ID


class ApiKeyMiddleware:
    """Pure ASGI middleware, so it can rewrite headers before routes read them."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"].startswith(OPEN_PATH_PREFIXES):
            await self.app(scope, receive, send)
            return

        # Read per request rather than at import, so building the app without
        # an environment (OpenAPI spec generation, tests) still works.
        expected = configured_api_key().encode()

        headers = list(scope.get("headers") or [])
        sent = b""
        for name, value in headers:
            if name == API_KEY_HEADER.encode():
                sent = value
                break

        if not hmac.compare_digest(sent, expected):
            await _reject(send)
            return

        user_header = INTERNAL_USER_HEADER.encode()
        headers = [(n, v) for n, v in headers if n != user_header]
        headers.append((user_header, service_user_id().encode()))
        scope = {**scope, "headers": headers}
        await self.app(scope, receive, send)


def add_api_key_to_openapi(app) -> None:
    """Declare the x-api-key header in the OpenAPI schema.

    Swagger UI (/docs) then shows an "Authorize" button. A key entered there is
    sent as x-api-key on every "Try it out" call, so the docs page is usable
    against the protected routes.
    """
    from fastapi.openapi.utils import get_openapi

    def custom_openapi():
        if app.openapi_schema:
            return app.openapi_schema
        schema = get_openapi(title=app.title, version=app.version, routes=app.routes)
        schema.setdefault("components", {}).setdefault("securitySchemes", {})[
            "ApiKeyHeader"
        ] = {"type": "apiKey", "in": "header", "name": API_KEY_HEADER}
        schema["security"] = [{"ApiKeyHeader": []}]
        app.openapi_schema = schema
        return schema

    app.openapi = custom_openapi


async def _reject(send: Send) -> None:
    body = json.dumps({"detail": "Missing or invalid API key"}).encode()
    await send(
        {
            "type": "http.response.start",
            "status": 401,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


__all__ = [
    "API_KEY_HEADER",
    "ApiKeyMiddleware",
    "add_api_key_to_openapi",
    "configured_api_key",
    "service_user_id",
]
