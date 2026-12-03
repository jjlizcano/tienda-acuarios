"""Productos: columna `activo` para el borrado lógico (RF-10).

Los productos existentes quedan activos (`server_default` verdadero). En SQLite se añade con
`ALTER TABLE ... ADD COLUMN`, sin recrear la tabla ni tocar los datos.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-02 19:55:13.581274
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("productos") as batch_op:
        batch_op.add_column(
            sa.Column("activo", sa.Boolean(), server_default=sa.true(), nullable=False)
        )


def downgrade() -> None:
    # Pierde qué productos estaban inactivos (vuelven a verse en la tienda). Solo para desarrollo.
    with op.batch_alter_table("productos") as batch_op:
        batch_op.drop_column("activo")
