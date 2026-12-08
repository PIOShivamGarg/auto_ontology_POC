"""add frontend."user" with the MCP / UI service account as admin

Edits to the catalog and glossary (table, column and term descriptions) are
permission-checked: ``owners.enforce_edit`` looks the caller's role up in
``frontend."user"``, a table the original Next.js frontend owned through
Prisma (Better Auth's account table). This project has no frontend, so the
table is missing, the lookup fails, the role reads as ``None``, and every edit
is refused with 403 ("You do not have permission to edit this").

Every request reaches the backend as one service account
(``AUTO_ONTOLOGY_USER_ID``, pinned by ``server/api_key.py``). This revision
creates the table with the columns the backend reads (id, name, email, role)
plus Prisma's timestamps, and registers that account with the ``admin`` role.
Only holders of ``AUTO_ONTOLOGY_API_KEY`` can act as this account at all.

Revision ID: c9d1e4f7a2b8
Revises: b5e2d7a9c3f1
Create Date: 2026-12-08 13:30:00.000000

"""

import os
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


# revision identifiers, used by Alembic.
revision: str = "c9d1e4f7a2b8"
down_revision: Union[str, Sequence[str], None] = "b5e2d7a9c3f1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Same default as auto_ontology/server/api_key.py and the MCP's CallerAuth.
DEFAULT_SERVICE_USER_ID = "mcp-service-account"


def _service_user_id() -> str:
    # alembic/env.py loads the project .env, so this matches the running backend.
    return (os.environ.get("AUTO_ONTOLOGY_USER_ID") or "").strip() or DEFAULT_SERVICE_USER_ID


def upgrade() -> None:
    """Create frontend."user" and add the service account as admin."""
    op.execute("CREATE SCHEMA IF NOT EXISTS frontend")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS frontend."user" (
            id              text PRIMARY KEY,
            name            text NOT NULL,
            email           text NOT NULL,
            "emailVerified" boolean NOT NULL DEFAULT false,
            role            text,
            "createdAt"     timestamp(3) NOT NULL DEFAULT now(),
            "updatedAt"     timestamp(3) NOT NULL DEFAULT now()
        )
        """
    )
    # DO NOTHING: never override a role someone has changed by hand.
    op.get_bind().execute(
        sa.text(
            """
            INSERT INTO frontend."user" (id, name, email, role)
            VALUES (:id, 'Service account', :email, 'admin')
            ON CONFLICT (id) DO NOTHING
            """
        ),
        {"id": _service_user_id(), "email": f"{_service_user_id()}@localhost"},
    )


def downgrade() -> None:
    """Drop the table; drop the schema only if nothing else lives in it."""
    op.execute('DROP TABLE IF EXISTS frontend."user"')
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'frontend'
            ) THEN
                DROP SCHEMA IF EXISTS frontend;
            END IF;
        END $$;
        """
    )
