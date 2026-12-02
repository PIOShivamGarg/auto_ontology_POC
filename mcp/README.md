<!--
SPDX-FileCopyrightText: Copyright (c) 2026, NVIDIA CORPORATION & AFFILIATES.
All rights reserved.
SPDX-License-Identifier: Apache-2.0
-->

# auto-ontology-mcp

An [MCP](https://modelcontextprotocol.io) server for this standalone Auto Ontology
POC. Any MCP-capable agent, such as VS Code Copilot Chat, Cursor or Claude Desktop,
can use it to ask natural-language questions about the connected database and to
inspect the semantic layer behind the answers.

See the [project README](../README.md) for the full setup: backend, ingestion
service, database, and `.env`.

## How auth works here

- **MCP clients connect without signing in.** There is no OAuth and no Dynamic
  Client Registration.
- **The MCP server calls the FastAPI backend directly as one static service
  account.** Every request carries two headers:
  - `x-api-key: $AUTO_ONTOLOGY_API_KEY`
  - `x-auto-ontology-user-id: $AUTO_ONTOLOGY_USER_ID`

  `auto_ontology_mcp/auto_ontology_auth.py` adds them.
- **The backend middleware (`auto_ontology/server/api_key.py`)** rejects a missing or
  wrong key with 401, and pins the user id to the service account.

## Install and run

From the project root, with the venv active:

```powershell
pip install -e ./mcp
python -m auto_ontology_mcp      # listens on http://localhost:3003/mcp
```

Run it from the project root so it loads the same `.env` as the backend.

| Variable | Default | Purpose |
|---|---|---|
| `AUTO_ONTOLOGY_API_KEY` | *(required)* | Shared secret; must match the backend |
| `AUTO_ONTOLOGY_USER_ID` | `mcp-service-account` | Caller id recorded by the backend |
| `AUTO_ONTOLOGY_API_URL` | `http://localhost:3001` | FastAPI backend |
| `AUTO_ONTOLOGY_MCP_HOST` / `AUTO_ONTOLOGY_MCP_PORT` | `0.0.0.0` / `3003` | Bind address |
| `AUTO_ONTOLOGY_MCP_TIMEOUT_S` | `30` | Timeout for catalog and glossary reads |
| `AUTO_ONTOLOGY_MCP_CHAT_TIMEOUT_S` | `900` | Timeout for one `ask_question` run |
| `AUTO_ONTOLOGY_OPENAPI_SPEC` | packaged `auto-ontology-api.json` | Override the spec the tools are generated from |

## Connect a client

VS Code, in `.vscode/mcp.json`:

```json
{
  "servers": {
    "auto-ontology": { "type": "http", "url": "http://localhost:3003/mcp" }
  }
}
```

Cursor or Claude Desktop:

```json
{ "mcpServers": { "auto-ontology": { "url": "http://localhost:3003/mcp" } } }
```

No credentials go in the client config.

## Tools

| Tool | Purpose |
|---|---|
| `ask_question` | Runs the text-to-SQL agent and returns the answer, the SQL it ran, and the rows |
| `check_readiness` | Whether the deployment can answer at all: catalog ingested, DB connection (including `.env` `CONNECTION_STRINGS`), semantic layer built |
| `check_answerable` | Cheap check that the semantic layer covers a question |
| `search_terms`, `get_term` | Look up business terms |
| `get_term_columns`, `get_term_sql_attributes`, `get_sql_attribute` | Columns and reviewed SQL behind a term |
| `describe_table` | What a table means |

Every tool is read-only and works through the semantic layer. No tool browses
raw databases, schemas or columns.

## OpenAPI spec

`auto_ontology_mcp/auto-ontology-api.json` is the only copy of the spec in this project.
The tools are generated from it at startup. If backend routes change, update it
by hand together with `tools.py`. The server refuses to start if a curated operation
is missing from the spec.
