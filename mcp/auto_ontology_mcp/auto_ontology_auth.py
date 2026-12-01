# SPDX-FileCopyrightText: Copyright (c) 2026, NVIDIA CORPORATION & AFFILIATES.
# All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Outbound auth for calls to the FastAPI backend.

The original file verified incoming OAuth bearer tokens against Auto
Ontology's Better-Auth UserInfo endpoint (AutoOntologyTokenVerifier), because
every MCP caller signed in as themselves through Next.js, and forwarded that
caller's own token upstream (auto_ontology_access_token).

This project drops Next.js entirely and has no per-caller sign-in: the MCP
server authenticates itself to FastAPI as one fixed service account, using a
static API key. So this file no longer needs TokenVerifier,
RemoteAuthProvider, AccessToken, or a way to read back "the token this
request was authenticated with" — there is no per-request token anymore.
What's left is just the httpx.Auth that attaches the service account's
credentials to every outbound call.
"""

from __future__ import annotations

import os

import httpx

# Headers the FastAPI backend's auth dependency checks. Keep these names in
# sync with whatever you write on the backend side.
API_KEY_HEADER = "x-api-key"
USER_ID_HEADER = "x-auto-ontology-user-id"


class CallerAuth(httpx.Auth):
    """Authenticate every outbound call to the backend as one fixed service account.

    Attached as httpx auth (rather than set per call site), same reasoning as
    the original: it covers the generated tools and the hand-written
    streaming one through the single client they share, so no tool added
    later can forget to authenticate.
    """

    def __init__(self) -> None:
        self.api_key = os.environ["AUTO_ONTOLOGY_API_KEY"]
        self.user_id = os.environ.get("AUTO_ONTOLOGY_USER_ID", "mcp-service-account")

    def auth_flow(self, request: httpx.Request):  # type: ignore[override]
        request.headers[API_KEY_HEADER] = self.api_key
        request.headers[USER_ID_HEADER] = self.user_id
        yield request


__all__ = [
    "API_KEY_HEADER",
    "USER_ID_HEADER",
    "CallerAuth",
]