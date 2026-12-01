# SPDX-FileCopyrightText: Copyright (c) 2026, NVIDIA CORPORATION & AFFILIATES.
# All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Assemble the Auto Ontology MCP server from the published OpenAPI spec."""

from __future__ import annotations

import base64
import json
import logging
from pathlib import Path
from typing import Any

import httpx
from fastmcp import FastMCP
from mcp.types import Icon

from auto_ontology_mcp import chat, readiness
from auto_ontology_mcp.config import ConfigError, Settings
from auto_ontology_mcp.auto_ontology_auth import CallerAuth
from auto_ontology_mcp.tools import (
    apply_description,
    missing_from_spec,
    names_by_operation_id,
    route_maps,
)
from auto_ontology_mcp import get_version

logger = logging.getLogger(__name__)

SERVER_NAME = "auto-ontology"

ICON_PATH = Path(__file__).resolve().parent / "nvidia-mark.svg"
ICON_MIME_TYPE = "image/svg+xml"

INSTRUCTIONS = """\
Auto Ontology answers questions about an organisation's
structured data. It holds a compiled semantic layer — a glossary of business
terms mapped onto real database columns and reviewed SQL expressions — over the
databases this deployment is connected to.

Use `ask_question` for anything that needs an actual answer from the data. It
runs a full text-to-SQL agent and returns the answer, the SQL it ran, and the
rows.

The other tools exist so you can understand the vocabulary before you ask, and
check your assumptions after. A productive sequence is usually:

1. `search_terms` to find out what a business word means here. Deployments
   differ: "active customer" is a defined term with specific SQL behind it,
   not something to guess at.
2. `check_answerable` if you are unsure the question is in scope. It is far
   cheaper than `ask_question` and tells you whether the semantic layer covers
   the entities involved.
3. `ask_question` to get the answer.

`check_readiness` answers a different question: whether this deployment can
answer anything at all. A deployment with no database connection reads normally
and still fails every question, so reach for it before a first question here, or
when `ask_question` comes back empty — an empty answer is far more often a
deployment that is not set up than a question that was misunderstood.

Work through the semantic layer, not around it. `get_term_columns` tells you
which physical columns a term stands for, `get_term_sql_attributes` and
`get_sql_attribute` give you expressions that were already reviewed here, and
`describe_table` says what a table means rather than only its shape. There is
deliberately no tool for browsing databases, schemas, or raw columns:
questions are answered against the glossary.

Every tool reads. Nothing here modifies the catalog, the glossary, or the
underlying databases.
"""


def load_spec(settings: Settings) -> dict[str, Any]:
    """Read and validate the OpenAPI document the tools are generated from."""
    try:
        spec = json.loads(settings.spec_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{settings.spec_path} is not valid JSON: {exc}") from exc

    if not isinstance(spec, dict) or not spec.get("paths"):
        raise ConfigError(f"{settings.spec_path} has no paths; is it an OpenAPI spec?")

    missing = missing_from_spec(spec)
    if missing:
        raise ConfigError(
            "The OpenAPI spec no longer publishes these curated operations: "
            + ", ".join(missing)
            + ". Regenerate the spec, or update auto_ontology_mcp/tools.py to match."
        )
    return spec


def load_icons() -> list[Icon]:
    """The NVIDIA mark, for clients that show an icon beside each server."""
    try:
        svg = ICON_PATH.read_bytes()
    except OSError as exc:
        logger.warning("No icon at %s (%s); serving without one.", ICON_PATH, exc)
        return []

    encoded = base64.b64encode(svg).decode("ascii")
    return [
        Icon(src=f"data:{ICON_MIME_TYPE};base64,{encoded}", mimeType=ICON_MIME_TYPE)
    ]


def build_client(settings: Settings) -> httpx.AsyncClient:
    """HTTP client for the Auto Ontology FastAPI backend.

    The credential is attached by CallerAuth on every request, so a single
    client works for every tool call — there is no per-caller identity to
    resolve anymore.
    """
    return httpx.AsyncClient(
        base_url=settings.api_url,
        auth=CallerAuth(),
        timeout=settings.timeout_s,
        # An agent harness may fan out across several tools at once.
        limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
    )


def build_server(settings: Settings) -> tuple[FastMCP, httpx.AsyncClient]:
    """Build the server and the client it owns.

    The client is returned rather than hidden so the caller can close it; it
    outlives any single request because the streaming chat tool holds it open.
    """
    spec = load_spec(settings)
    client = build_client(settings)

    mcp: FastMCP = FastMCP.from_openapi(
        openapi_spec=spec,
        client=client,
        name=SERVER_NAME,
        route_maps=route_maps(),
        mcp_names=names_by_operation_id(spec),
        mcp_component_fn=apply_description,
        instructions=INSTRUCTIONS,
        version=get_version(),
        icons=load_icons(),
        # No `auth=` here anymore: incoming MCP clients (VS Code, Copilot,
        # Cursor) connect without any sign-in. Outbound identity to the
        # backend comes from CallerAuth inside build_client() instead.
    )

    chat.register(mcp, settings, client)
    readiness.register(mcp, settings, client)

    logger.info(
        "Auto Ontology MCP server built against %s (spec: %s). Using a "
        "static service-account API key; no per-caller sign-in.",
        settings.api_url,
        settings.spec_path,
    )
    return mcp, client


__all__ = [
    "ICON_PATH",
    "INSTRUCTIONS",
    "SERVER_NAME",
    "build_client",
    "build_server",
    "load_icons",
    "load_spec",
    "CallerAuth",
]