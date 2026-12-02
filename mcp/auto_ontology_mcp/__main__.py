# SPDX-FileCopyrightText: Copyright (c) 2026, NVIDIA CORPORATION & AFFILIATES.
# All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Auto Ontology MCP server entrypoint.

Exposes the Auto Ontology semantic layer to any MCP-capable agent harness. It holds no
database connections and no model configuration: it is an HTTP client of the
FastAPI backend, which it calls as one static service account.

Usage (from the project root, so the shared ``.env`` is loaded)::

    python -m auto_ontology_mcp

Required in ``.env``: ``AUTO_ONTOLOGY_API_KEY`` (same value as the backend's).
Optional: ``AUTO_ONTOLOGY_API_URL`` (default http://localhost:3001),
``AUTO_ONTOLOGY_USER_ID`` (default mcp-service-account).

MCP clients connect to http://localhost:3003/mcp without signing in.
"""

from __future__ import annotations

import logging
import sys

from dotenv import load_dotenv

# Load before importing config so a `.env` beside the working directory can
# supply the URL, matching how the rest of Auto Ontology is configured locally.
load_dotenv()

from auto_ontology_mcp import get_version  # noqa: E402
from auto_ontology_mcp.config import ConfigError, load_settings  # noqa: E402
from auto_ontology_mcp.server import build_server  # noqa: E402

logger = logging.getLogger(__name__)


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )

    try:
        settings = load_settings()
    except ConfigError as exc:
        logger.error("%s", exc)
        return 2

    logger.info(
        "Starting Auto Ontology MCP server — version %s, listening on %s",
        get_version(),
        settings.public_url,
    )

    mcp, _client = build_server(settings)

    # FastMCP owns the event loop and closes the client's connections when the
    # transport shuts down, so there is no separate teardown to run here.
    mcp.run(transport="http", host=settings.host, port=settings.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
