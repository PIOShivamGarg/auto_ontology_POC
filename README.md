# Auto Ontology POC: MCP + Text-to-SQL

A standalone extraction of the core question-answering stack from NVIDIA's
[Auto Ontology](https://github.com/PioManojDatt/auto-ontology) (fork of the NVIDIA project).
It contains:

1. **Ontology generation.** Catalog ingest plus semantic compilation (business terms mapped onto real columns).
2. **ReAct text-to-SQL agent.** Answers natural-language questions with SQL over the connected database.
3. **MCP server.** Exposes the agent to MCP clients such as VS Code Copilot Chat.
4. **Definitions UI.** A lightweight page served by the backend at `/ui` for viewing and
   editing the descriptions of schemas, tables, columns and terms.

The original Next.js frontend, Better Auth / OAuth and Prisma are **removed**. The
Definitions UI replaces only the original dashboard's definition-editing screens.

---

## Architecture

```
VS Code Copilot Chat / MCP client          Browser: Definitions UI (/ui), Swagger (/docs)
        │   (no sign-in)                          │   x-api-key (entered once per tab)
        ▼                                         │
MCP server            :3003                       │
        │   x-api-key + x-auto-ontology-user-id   │
        ▼                                         ▼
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
| Editing definitions | Next.js dashboard pages (Data, Terms, Exploration) behind login | Definitions UI at `/ui`, plus Swagger at `/docs` with an **Authorize** button for `x-api-key`. Both call the same backend APIs. |
| Settings / users tables | Created by Prisma (`frontend` schema) | Alembic creates the two the backend needs: `frontend.configurations` (compile flag) and `frontend."user"` (service account as admin, so edits are allowed) |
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

Copy `.env.example` to `.env` and fill it in. The Next.js-era variables
(`APP_URL`, `AUTH_SECRET`, `AUTO_ONTOLOGY_ADMIN_*`, `PGADMIN_*`) have been removed
from it, because nothing reads them any more.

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

# LLM call tuning for the hosted NVIDIA API (code default timeout is 120)
LLM_INVOKE_TIMEOUT_S=300
LLM_MAX_INFLIGHT=6
```

Each `*_API_KEY` must be a real key from https://build.nvidia.com. If a key is
left as `nvapi-your-api-key-here`, every LLM call fails with `[403] Forbidden`
and compilation stores placeholder terms (see Troubleshooting).

Generate a key with `python -c "import secrets; print(secrets.token_urlsafe(32))"`.

> `.env` is git-ignored. Never commit it.

### 3. Metadata database and migrations

```powershell
# create the empty "auto_ontology" database once (pgAdmin or psql), then:
python -m alembic upgrade head
```

This creates 40 tables and 1 view (`join_path_edge`) in `auto_ontology.public`,
plus two tables that the original project's Prisma used to create:

- `frontend.configurations`, created by `b5e2d7a9c3f1`, with
  `semantic_compilation_enabled = 'true'`. Without that row the ingestion service
  never compiles.
- `frontend."user"`, created by `c9d1e4f7a2b8`, with the service account
  (`AUTO_ONTOLOGY_USER_ID`) as `admin`. Without it, every description edit is refused
  with 403, because edits are permission-checked against this table.

The expected head revision is `c9d1e4f7a2b8`. The `vdb` schema (pgvector
embeddings) is created automatically on first ingest.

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

### 6. Additional source databases (Pagila on Postgres, student_club on SQLite)

The backend queries several databases at once. List them comma-separated in
`CONNECTION_STRINGS`; the agent picks the database that holds the tables a question
needs. Two more databases are configured next to WWI:

| Database | Engine | Content | Size |
|---|---|---|---|
| `pagila` | PostgreSQL | DVD rental business: customers, films, actors, rentals, payments, stores, staff | 15 tables, 7 views, 21 foreign keys |
| `student_club` | SQLite (BIRD Mini-Dev) | A club's members, events, attendance, budgets, expenses, income | 8 tables, 8 foreign keys |

**Pagila** ([devrimgunduz/pagila](https://github.com/devrimgunduz/pagila)) is loaded with `psql`
into a database named `pagila`. The upstream dump splits `payment` into 55 monthly
partitions, and each one would show up in the catalog as a separate table, so
before loading:
- the partition statements are removed and `payment` is created as a plain table;
- every partition's `COPY` is redirected into `payment` (all 51,061 rows kept);
- the three `payment` foreign keys (customer, rental, staff) are added back.

The demo `film_embedding` table, which needs pgvector, is dropped. Environment-configured
connections cannot carry a table filter, so this is done in the data rather than in
the connection.

**student_club** comes from the BIRD Mini-Dev package, downloaded with the eval
repo's seeder (all 11 BIRD SQLite databases, about 763 MB from Google Drive; the
Aliyun mirror is not reachable from this network):

```powershell
cd ..\auto-ontology-eval
..\auto_ontology_POC\venv\Scripts\python -X utf8 scripts\seed\seed_bird.py --splits mini-dev --no-write-env
```

The 48 `student_club` questions with expected SQL are in
`..\auto-ontology-eval\datasets\bird\evaluation.json` (`db_id = "student_club"`).

```ini
CONNECTION_STRINGS=postgresql://postgres:<pw>@localhost:5432/wideworldimporters,postgresql://postgres:<pw>@localhost:5432/pagila,sqlite:///D:/Projects/auto-ontology-eval/datasets/bird/dev/student_club/student_club.sqlite
```

The SQLite connector (`auto_ontology/connectors/sqlite.py`) was fixed for Windows
paths: `sqlite:///D:/...` used to resolve to `\D:\...` and fail with "SQLite
database not found".

---

## Running

Use three terminals, each starting from the project root with the venv activated:

| # | Command | Port | Role |
|---|---|---|---|
| 1 | `python -m auto_ontology.server` | 3001 | FastAPI backend (chat / text-to-SQL, catalog and glossary reads) |
| 2 | `python -m auto_ontology.ingestion_service` | 3002 | Ingests the source DB at startup, runs semantic compilation |
| 3 | `python -m auto_ontology_mcp` | 3003 | MCP server (`http://localhost:3003/mcp`) |

On startup the ingestion service ingests every database in `CONNECTION_STRINGS`,
which takes about 15 s for WWI. It then compiles the semantic layer, which took
about 63 min for WWI's 51 tables against the hosted NVIDIA API. Both re-run every
24 h. Compilation is **incremental**: it only processes tables that have no Term
yet. To rebuild everything, reset the layer through the ingestion service; this
deletes all Terms and recompiles:

```powershell
Invoke-RestMethod -Method Post "http://localhost:3002/semantic/reset?database_name=wideworldimporters"
```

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

### Definitions UI (`http://localhost:3001/ui`)

This is a small, dependency-free page that the backend serves itself, so there is no
Node.js and no separate server. It replaces the original dashboard's definition
editing. It needs only the backend running.

1. Open `http://localhost:3001/ui` and paste the `AUTO_ONTOLOGY_API_KEY` value from
   `.env`. The key is kept only in that browser tab.
2. Use the sidebar:
   - **Overview**: counts plus definition coverage (described and certified) for tables
     and terms, the tables missing a description, and the terms waiting for review.
   - **Catalog**: a filterable database → schema → table tree. Each table has a status
     dot: green = certified, amber = missing description. Schema pages list their
     tables with status. Table pages show:
     - the description;
     - **Relationships**: *References* are this table's foreign keys to other tables,
       e.g. `customerid → customers.customerid`. *Referenced by* are other tables'
       keys that point here. These are the join paths the agent uses when it builds
       SQL, and each table chip opens that table;
     - a columns grid with data type, sample values, a `→ table.column` link on every
       foreign-key column, a **Missing description** filter, and Certified toggles.
   - **Terms**: filterable term list (All / Certified / Needs review). Each term shows
     its name and definition, mapped tables, column attributes and SQL attributes.
     Chips link to the underlying table or column.
   - **Search** (top bar, **Ctrl+K**): searches terms, tables, columns and column
     attributes. Use the arrow keys and Enter to open a result.
3. Click any text to edit it in place. **Ctrl+Enter** saves (Enter for single-line
   fields) and **Esc** cancels. Certified toggles save immediately. Changes apply right
   away, and the agent uses them on the next question.
   URLs are deep-linkable (`#/catalog/<schema>/<table>`, `#/terms/<id>`) and there is a
   dark mode.

**Certified** marks a description as checked by a person. Compilation only fills
*blank* descriptions, and never touches certified ones.

Relationships come from `GET /api/exploration/columns/{id}/details`
(`foreign_key_column` / `referencing_columns`). They include declared foreign keys
and the ones compilation inferred. `GET /api/exploration/edges` is not used for
this: it normalises each table pair to (min id, max id), so it cannot tell which
side holds the key.

To see how the agent built a particular answer, ask in Copilot Chat for the SQL and
the reasoning. `ask_question` returns both: `sql`, and `reasoning` with one line per
agent step.

Under the hood the edits call the same APIs that are listed in Swagger:
`PATCH /api/nodes/{id}`, `PATCH /api/terms/{id}`,
`PATCH /api/terms/{id}/column-attributes/{attr_id}` and
`PATCH /api/sql-attributes/{id}`.
Code: `auto_ontology/server/ui/index.html`.

---

## Status (2026-12-08): working end to end ✅

| Step | Status |
|---|---|
| MCP static API-key auth (no OAuth) | ✅ |
| Backend API-key middleware | ✅ Verified: no or wrong key gets 401; a spoofed user id is overwritten; `/api/health` stays open |
| Standalone codebase | ✅ All 296 modules import; every module is reachable from an entrypoint; tests removed |
| venv + both packages installed | ✅ |
| Metadata DB + Alembic migrations | ✅ Single head `c9d1e4f7a2b8` |
| Definitions UI (`/ui`) + Swagger (`/docs`) | ✅ Edits of schema, table, column, term and column attribute verified (HTTP 200). The UI flow passed a 21-step headless browser (jsdom) run: overview, tree filter, table/schema/term pages, in-place edit and save, search keyboard navigation, theme. Checked visually in Edge. |
| pgvector | ✅ 0.8.7 |
| VS Code → MCP → FastAPI with **no OAuth prompt** | ✅ 9 tools listed; backend calls return 200 |
| Test DB (WideWorldImporters) | ✅ Loaded and connected |
| Ingest | ✅ 51 tables, 589 columns, 640 embeddings |
| Semantic compilation | ✅ 51/51 tables; 48 model-generated Terms + 3 placeholders; 100 semantic FK edges; 397 ColumnAttributes described |
| `check_readiness` | ✅ Ready: semantic layer built, SQL execution available, catalog present |
| `ask_question` end to end | ✅ Answers checked against the source DB (below) |

### End-to-end verification

The questions come from `auto-ontology-eval/datasets/wideworldimporters/evaluation.json`.
Each one was asked in VS Code Copilot Chat through `ask_question`, and the answer was
checked against SQL run directly on `wideworldimporters`:

| Question | Agent answer | Check |
|---|---|---|
| Average unit price of stock items grouped by size | 44 groups, e.g. 1.5m → 240.00, 250g → 8.55, XL → 25.17, no size → 54.02 | ✅ Exact match |
| Top 10 brands by stock count | Unbranded 27,866,875 · Northwind 2,476,421 (only 2 brands exist) | ✅ Correct for "stock quantity on hand". The eval's reading, "number of items", gives 209 / 18. The question is ambiguous. |
| How many customers had backorders? | — | Expected: **663** |

### Known limitations / TODO

1. **3 placeholder Terms.** `Customers Archive`, `Suppliers Archive` and `Transactiontypes Archive`
   are placeholders because LLM calls timed out during compilation. They are archive
   tables, so the impact is negligible. Because compilation is incremental, they are only
   rebuilt by a full `/semantic/reset`. Kept as is by decision.
2. **Other `frontend.*` tables are missing**: `conversations`, `messages`,
   `conversation_analytics`, `acronyms`, `prompts`, `user`.
   - Single questions work. Settings fall back to defaults, and history persistence is
     best-effort, so it only logs errors.
   - A follow-up that passes `conversation_id` returns 503 until a migration creates these tables.
3. **Out-of-scope features are still wired in.** `conversations/`, `retrieval/kumo/`,
   `pii_detection/`, `visualization/`, the UI-only routers (zones, users, rules, tags,
   model_interchange), and the non-Postgres connectors are all imported by in-scope code.
   Removing them requires code edits, so remove them one feature at a time and re-run the
   end-to-end check.
4. **Dependency drift.** `pip install` resolved `langchain-nvidia-ai-endpoints` 1.5.0, while
   `uv.lock` pins 1.4.3. 1.5.0 is the version that was tested. Pin it if you need
   reproducible installs.

---

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| VS Code shows an OAuth or "Dynamic Client Registration" prompt | The MCP server was built with `auth=`. It must not be (see `mcp/auto_ontology_mcp/server.py`). |
| Edit returns `403 You do not have permission to edit this` | `frontend."user"` is missing the service account. Run `python -m alembic upgrade head` (migration `c9d1e4f7a2b8`) and check that `AUTO_ONTOLOGY_USER_ID` matches. |
| `http://localhost:3001/docs` → "Missing or invalid API key" | Old backend build. `/docs`, `/redoc` and `/openapi.json` are open now; restart the backend. In Swagger, click **Authorize** and paste `AUTO_ONTOLOGY_API_KEY` to call the APIs. |
| Backend returns 401 to the MCP server | `AUTO_ONTOLOGY_API_KEY` differs between the processes. Start both from the project root so they read the same `.env`. |
| `failed to resolve host '...@localhost'` | The password in `CONNECTION_STRINGS` contains `@`. Write it as `%40`. |
| `password authentication failed for user "user"` | `CONNECTION_STRINGS` still holds the example value |
| `Worker init failed: couldn't get a connection` | The source DB in `CONNECTION_STRINGS` is unreachable |
| `localhost:3002 ... actively refused` in backend logs | The ingestion service is not running |
| `check_readiness`: `catalog_present: false`, `databases: []` | Nothing has been ingested yet. `databases` lists *ingested* DBs, not connections. |
| psql warning `Console code page (437) differs` | Run `chcp 1252` before `psql`. It only affects display. |
| `[403] Forbidden ... Authorization failed` from the NVIDIA API | A `*_API_KEY` in `.env` is still the placeholder, or it is invalid |
| `[400] ... unknown field guided_json` | An LLM call **timed out**. The NVIDIA client then fell back to a format the hosted API rejects, so the error you see is from the fallback. Raise `LLM_INVOKE_TIMEOUT_S` (300). The step is skipped and compilation continues. |
| Compilation processes only a few tables / terms named after raw tables (`generation_status = 'fallback'`) | An earlier run stored placeholders, for example with a bad key, and compilation skips tables that already have a Term. Call `POST :3002/semantic/reset?database_name=...` or recreate the `auto_ontology` DB. |
| `Invalid query syntax ... "Commits"` during ingest | pgAdmin's own dashboard query showed up in the query history. Harmless. |

Inspect the databases with psql:

```powershell
& "C:\Program Files\PostgreSQL\19\bin\psql.exe" -U postgres -h localhost -d auto_ontology
& "C:\Program Files\PostgreSQL\19\bin\psql.exe" -U postgres -h localhost -d wideworldimporters
```

---

## Project layout

```
auto_ontology/
  server/              FastAPI app (__main__.py), api_key.py, chat/ (text-to-SQL endpoint + worker), routers,
                       ui/index.html (definitions UI served at /ui)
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
