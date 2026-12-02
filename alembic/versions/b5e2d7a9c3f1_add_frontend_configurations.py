"""add frontend.configurations (replaces the Prisma-managed settings table)

In the original deployment the Next.js frontend owned the ``frontend`` schema
through Prisma, including the ``configurations`` key/value table that holds
feature switches. This project has no frontend, so nothing creates that table,
and every flag read from it falls back to its default. For
``semantic_compilation_enabled`` the default is *off*, which means the
ingestion service never compiles the semantic layer, neither on its own
schedule nor via ``POST /semantic/compile``.

This revision creates the table with the same shape Prisma used and turns
semantic compilation on. Other flags are left unset, so they keep the defaults
the code already uses.

Revision ID: b5e2d7a9c3f1
Revises: 8d94b61ac2f0
Create Date: 2026-12-02 10:00:00.000000

"""

from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "b5e2d7a9c3f1"
down_revision: Union[str, Sequence[str], None] = "8d94b61ac2f0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create frontend.configurations and enable semantic compilation."""
    op.execute("CREATE SCHEMA IF NOT EXISTS frontend")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS frontend.configurations (
            key        text PRIMARY KEY,
            value      text NOT NULL,
            updated_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    # DO NOTHING: never override a value someone has already set by hand.
    op.execute(
        """
        INSERT INTO frontend.configurations (key, value)
        VALUES ('semantic_compilation_enabled', 'true')
        ON CONFLICT (key) DO NOTHING
        """
    )


def downgrade() -> None:
    """Drop the table; keep the schema if anything else lives in it."""
    op.execute("DROP TABLE IF EXISTS frontend.configurations")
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
