"""Estado de los pedidos (RF-26).

Los pedidos ya existentes quedan en `anterior`: no caducan, no devuelven stock y no admiten cambios.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-16 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ESTADOS = "'pendiente', 'confirmado', 'entregado', 'cancelado', 'caducado', 'anterior'"


def upgrade() -> None:
    with op.batch_alter_table("pedidos") as batch_op:
        batch_op.add_column(sa.Column("estado", sa.String(length=12), nullable=True))
    op.execute("UPDATE pedidos SET estado = 'anterior'")
    with op.batch_alter_table("pedidos") as batch_op:
        batch_op.alter_column("estado", existing_type=sa.String(length=12), nullable=False)
        batch_op.create_check_constraint("ck_pedidos_estado", f"estado IN ({ESTADOS})")


def downgrade() -> None:
    with op.batch_alter_table("pedidos") as batch_op:
        batch_op.drop_constraint("ck_pedidos_estado", type_="check")
        batch_op.drop_column("estado")
