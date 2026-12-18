"""PhenoFlow items keep Ferrum's WES run ids (ULID text), not BRA's UUIDs.

BRA's own WES is gone (Ferrum ADR-043 profile ``compute``). Old UUIDs stay valid as text.
The table ``workflow_runs`` of BRA's former WES is left in place, read by nothing, so
earlier run records are not lost; a later release may drop it.

Revision ID: 012
Revises: 011
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "012"
down_revision: str | None = "011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Batch mode: SQLite (dev, CI) has no ALTER COLUMN and gets a table rebuild;
    # Postgres gets a plain ALTER ... USING.
    with op.batch_alter_table("phenoflow_run_items") as batch:
        batch.alter_column(
            "wes_run_id",
            existing_type=sa.Uuid(),
            type_=sa.String(length=64),
            existing_nullable=True,
            postgresql_using="wes_run_id::text",
        )


def downgrade() -> None:
    # Ferrum run ids are not UUIDs; they become NULL on the way back.
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "UPDATE phenoflow_run_items SET wes_run_id = NULL "
            "WHERE wes_run_id !~ '^[0-9a-fA-F-]{36}$'"
        )
    else:
        op.execute(
            "UPDATE phenoflow_run_items SET wes_run_id = NULL WHERE length(wes_run_id) <> 36"
        )
    with op.batch_alter_table("phenoflow_run_items") as batch:
        batch.alter_column(
            "wes_run_id",
            existing_type=sa.String(length=64),
            type_=sa.Uuid(),
            existing_nullable=True,
            postgresql_using="wes_run_id::uuid",
        )
