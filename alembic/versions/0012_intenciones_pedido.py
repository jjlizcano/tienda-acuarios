"""Intenciones de pedido sin datos personales adicionales (RF-36).

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-26 13:39:09.474337

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0012'
down_revision: Union[str, Sequence[str], None] = '0011'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "intenciones_pedido",
        sa.Column("huella", sa.LargeBinary(), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False),
        sa.Column("pedido_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["pedido_id"], ["pedidos.id"]),
        sa.PrimaryKeyConstraint("huella"),
        sa.UniqueConstraint("pedido_id"),
    )


def downgrade() -> None:
    if op.get_bind().exec_driver_sql("SELECT 1 FROM intenciones_pedido LIMIT 1").first():
        raise RuntimeError("No se pueden perder las huellas de intentos de pedido")
    op.drop_table('intenciones_pedido')
