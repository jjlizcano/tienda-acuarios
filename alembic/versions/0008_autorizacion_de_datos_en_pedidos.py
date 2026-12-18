"""Autorización de datos en los pedidos (RF-25): fecha y versión del texto aceptado.

Sin valor por defecto: en los pedidos anteriores quedan en NULL, porque no se registró ninguna autorización.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-16 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("pedidos") as batch_op:
        batch_op.add_column(sa.Column("autorizacion_en", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("autorizacion_version", sa.String(length=20), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("pedidos") as batch_op:
        batch_op.drop_column("autorizacion_version")
        batch_op.drop_column("autorizacion_en")
