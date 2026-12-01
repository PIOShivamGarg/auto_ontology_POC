# Auto Ontology POC: MCP + Text-to-SQL

A standalone extraction of the core question-answering stack from NVIDIA's
[Auto Ontology](https://github.com/PioManojDatt/auto-ontology) (fork of the NVIDIA project).
Only three parts are kept:

1. **Ontology generation.** Catalog ingest plus semantic compilation (business terms mapped onto real columns).
2. **ReAct text-to-SQL agent.** Answers natural-language questions with SQL over the connected database.
3. **MCP server.** Exposes the agent to MCP clients such as VS Code Copilot Chat.

The original Next.js frontend, Better Auth / OAuth, browser UI and Prisma are **removed**.

---

## Architecture

```
VS Code Copilot Chat / MCP client
        │   (no sign-in)
        ▼
MCP server            :3003   python -m auto_ontology_mcp
        │   x-api-key + x-auto-ontology-user-id
        ▼
FastAPI backend       :3001   python -m auto_ontology.server
        │                          │
        │   proxies ingest /        │  SQL
        │   compile status          ▼
        ▼                    Source DB (e.g. wideworldimporters)
Ingestion service     :3002   python -m auto_ontology.ingestion_service
        │
        ▼
Postgres "auto_ontology" (catalog, glossary, pgvector embeddings)
```

### What changed from the original

| Area | Original | This project |
|---|---|---|
| Caller auth | Each MCP caller signed in via OAuth (Better Auth in Next.js) | No sign-in for MCP clients. The MCP server authenticates to FastAPI as **one static service account**. |
| MCP → backend | Forwarded the caller's bearer token through Next.js | Sends `x-api-key` and `x-auto-ontology-user-id` straight to FastAPI (`mcp/auto_ontology_mcp/auto_ontology_auth.py`) |
| Backend trust | Trusted `x-auto-ontology-user-id` from the private Next.js gateway | `auto_ontology/server/api_key.py` middleware: rejects requests without a valid `x-api-key` (401) and pins the user id to the service account. `/api/health` stays open. |
| DB connections | Saved through the UI | `CONNECTION_STRINGS` in `.env` |
| MCP `check_readiness` | Counted UI-saved connections only | Also recognises `.env`-configured connections (`/api/connections/source`) |
| Tests | Present | Removed |

---

## Prerequisites

- **Python 3.12 or 3.13.** The current venv uses 3.13.
- **PostgreSQL** with the **pgvector** extension. Local install: PostgreSQL 19.
- An **NVIDIA API key** (`nvapi-...`) from https://build.nvidia.com for the LLM, embedding and rerank models.
- **VS Code** with Copilot Chat (Agent mode), or any MCP client.

---

## Setup

### 1. Virtual environment and packages

```powershell
python -m venv venv
venv\Scripts\activate
pip install -e .          # backend + ingestion + semantic (auto-ontology-server)
pip install -e ./mcp      # MCP server (auto-ontology-mcp)
```

### 2. `.env` (project root)

Copy `.env.example` to `.env` and fill it in. `.env.example` still lists some
Next.js-era variables (`APP_URL`, `AUTH_SECRET`, `AUTO_ONTOLOGY_ADMIN_*`); they are unused.

The values that matter:

```ini
# Auto Ontology's own metadata DB
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
POSTGRES_USER=postgres
POSTGRES_PASSWORD=<password>
POSTGRES_DATABASE=auto_ontology

# Source database that questions are answered against.
# URL-encode special characters in the password (@ -> %40, : -> %3A, / -> %2F)
CONNECTION_STRINGS=postgresql://postgres:<url-encoded-password>@localhost:5432/wideworldimporters

# Model endpoints (NVIDIA API catalog)
DEFAULT_MODELS_API_KEY=nvapi-...
REASONING_API_KEY=nvapi-...
NON_REASONING_API_KEY=nvapi-...
EMBED_API_KEY=nvapi-...
RERANK_API_KEY=nvapi-...

# MCP <-> FastAPI auth (replaces Next.js / Better Auth)
AUTO_ONTOLOGY_API_URL=http://localhost:3001
AUTO_ONTOLOGY_API_KEY=<long random secret>          # must match on both sides
AUTO_ONTOLOGY_USER_ID=mcp-service-account
```

Generate a key with `python -c "import secrets; print(secrets.token_urlsafe(32))"`.

> `.env` is git-ignored. Never commit it.

### 3. Metadata database and migrations

```powershell
# create the empty "auto_ontology" database once (pgAdmin or psql), then:
python -m alembic upgrade head
```

This creates 40 tables and 1 view (`join_path_edge`) in `auto_ontology.public`.
The expected head revision is `8d94b61ac2f0`.

### 4. pgvector

Needed for embeddings during ingest. On Windows you build it with the Visual
Studio Build Tools, in an **administrator** command prompt:

```bat
call "C:\Program Files (x86)\Microsoft Visual Studio\18\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
set "PGROOT=C:\Program Files\PostgreSQL\19"
cd /d %TEMP%
git clone --branch v0.8.7 https://github.com/pgvector/pgvector.git
cd pgvector
nmake /F Makefile.win
nmake /F Makefile.win install
```

To verify, run `select name, default_version from pg_available_extensions where name='vector';`. It should return one row.

### 5. Test source database (WideWorldImporters)

The dataset ships with [NVIDIA/auto-ontology-eval](https://github.com/NVIDIA/auto-ontology-eval)
(cloned at `..\auto-ontology-eval`): 48 tables, about 2.26M rows. Run the seed
**from this project root**, so it uses **this** `.env`. The eval repo has its own `.env`
with different credentials. Use `-X utf8`, because some CSVs contain UTF-8 characters
and Windows defaults to cp1252.

```powershell
venv\Scripts\python -X utf8 -c "import sys, runpy; from dotenv import load_dotenv; load_dotenv('.env'); sys.argv=['seed_wwi.py','--database-name','wideworldimporters']; runpy.run_path('../auto-ontology-eval/scripts/seed/seed_wwi.py', run_name='__main__')"
```

`..\auto-ontology-eval\datasets\wideworldimporters\evaluation.json` holds 41 test
questions with expected SQL.

---

## Running

Use three terminals, each starting from the project root with the venv activated:

| # | Command | Port | Role |
|---|---|---|---|
| 1 | `python -m auto_ontology.server` | 3001 | FastAPI backend (chat / text-to-SQL, catalog and glossary reads) |
| 2 | `python -m auto_ontology.ingestion_service` | 3002 | Ingests the source DB at startup, runs semantic compilation |
| 3 | `python -m auto_ontology_mcp` | 3003 | MCP server (`http://localhost:3003/mcp`) |

Compilation can also be run directly from the CLI:
`python -m auto_ontology.semantic --database-name wideworldimporters`.

### VS Code

`.vscode/mcp.json`:

```json
{
  "servers": {
    "auto-ontology": {
      "type": "http",
      "url": "http://localhost:3003/mcp"
    }
  }
}
```

Start the server from `mcp.json`. Then open Copilot Chat in **Agent** mode; it should list 9 tools.

### MCP tools

| Tool | Purpose |
|---|---|
| `ask_question` | Runs the full text-to-SQL agent and returns the answer, SQL and rows |
| `check_readiness` | Whether the deployment can answer at all (catalog, connection, semantic layer) |
| `check_answerable` | Cheap check that a question is covered by the semantic layer |
| `search_terms`, `get_term` | Look up business terms |
| `get_term_columns`, `get_term_sql_attributes`, `get_sql_attribute` | Columns and reviewed SQL behind a term |
| `describe_table` | Meaning of a table |

All tools are read-only.

---

## Current status (2026-12-01)

| Step | Status |
|---|---|
| MCP static API-key auth (no OAuth) | ✅ Done |
| Backend API-key middleware | ✅ Done, verified: no or wrong key gets 401; a spoofed user id is overwritten |
| All source modules copied, standalone import check | ✅ 297 modules import cleanly |
| venv + both packages installed | ✅ |
| Metadata DB + Alembic migrations | ✅ At head `8d94b61ac2f0` |
| VS Code → MCP → FastAPI with **no OAuth prompt** | ✅ Verified (9 tools listed; backend calls return 200) |
| Test DB (WideWorldImporters) loaded and connected | ✅ `check_readiness` reports `can_execute_sql: true` |
| pgvector | ⏳ Pending (IT install) |
| Ingest → semantic compilation → `ask_question` end-to-end | ⏳ Blocked on pgvector and on the compilation flag (see below) |

### Known gaps / TODO

1. **The semantic compilation switch lives in a Prisma table that no longer exists.**
   - The ingestion service only compiles when `frontend.configurations` has
     `semantic_compilation_enabled = 'true'`. Both the automatic run and
     `POST /semantic/compile` check this flag.
   - The table was created by Prisma, so it is missing and compilation stays **off**.
   - **Fix:** an Alembic migration that creates `frontend.configurations (key text primary key, value text, updated_at timestamptz)` and seeds the flag.
   - **Workaround:** run the `python -m auto_ontology.semantic` CLI directly.
2. **Other `frontend.*` tables are missing** (`conversations`, `messages`, `conversation_analytics`, `acronyms`, `prompts`, `user`).
   - A first question still works: settings fall back to defaults, and history persistence is best-effort, so it only logs errors.
   - A follow-up with `conversation_id` returns 503 until these tables exist.
   - The same migration as item 1 should create them.
3. **Out-of-scope features are still wired in.** `conversations/`, `retrieval/kumo/`, `pii_detection/`,
   `visualization/`, UI-only routers (zones, users, rules, tags, model_interchange), and non-Postgres
   connectors are all imported by in-scope code. Remove them only after the end-to-end test passes,
   one feature at a time.
4. **Small leftovers.**
   - `auto_ontology/semantic/loaders.py` is unused.
   - `.env.example` and `.python-version` (3.12) are outdated.
   - Some MCP docstrings in `config.py` and `__main__.py` still describe OAuth sign-in.

---

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| VS Code shows an OAuth or "Dynamic Client Registration" prompt | The MCP server was built with `auth=`. It must not be (see `mcp/auto_ontology_mcp/server.py`). |
| Backend returns 401 to the MCP server | `AUTO_ONTOLOGY_API_KEY` differs between the processes. Start both from the project root so they read the same `.env`. |
| `failed to resolve host '...@localhost'` | The password in `CONNECTION_STRINGS` contains `@`. Write it as `%40`. |
| `password authentication failed for user "user"` | `CONNECTION_STRINGS` still holds the example value |
| `Worker init failed: couldn't get a connection` | The source DB in `CONNECTION_STRINGS` is unreachable |
| `localhost:3002 ... actively refused` in backend logs | The ingestion service is not running |
| `check_readiness`: `catalog_present: false`, `databases: []` | Nothing has been ingested yet. `databases` lists *ingested* DBs, not connections. |
| psql warning `Console code page (437) differs` | Run `chcp 1252` before `psql`. It only affects display. |

Inspect the databases with psql:

```powershell
& "C:\Program Files\PostgreSQL\19\bin\psql.exe" -U postgres -h localhost -d auto_ontology
& "C:\Program Files\PostgreSQL\19\bin\psql.exe" -U postgres -h localhost -d wideworldimporters
```

---

## Project layout

```
auto_ontology/
  server/              FastAPI app (__main__.py), api_key.py, chat/ (text-to-SQL endpoint + worker), routers
  ingestion_service/   Ingest + semantic compilation scheduler service (:3002)
  semantic/            Ontology generation (semantic compilation)
  retrieval/text_to_sql/  ReAct agent (react/), pipeline, prompts, SQL execution
  catalog/ dal/ vdb/   Catalog model, data-access layer, pgvector store
  connectors/          Source DB connectors (postgres used here)
  utils/               LLM client (llm_invoke.py), embeddings, retriever, model config
mcp/auto_ontology_mcp/ MCP server: server.py, auth, chat (ask_question), readiness, tools,
                       auto-ontology-api.json (the OpenAPI spec the tools are generated from)
alembic/               Migrations for the auto_ontology metadata schema
```

## License

Source derived from NVIDIA Auto Ontology (Apache-2.0); see the SPDX headers in each file.
The WideWorldImporters sample data is MIT-licensed (Microsoft).
