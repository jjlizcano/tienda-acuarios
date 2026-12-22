"""Fecha en que se borraron los datos personales de un pedido (RF-29).

Columna nueva y opcional: los pedidos existentes quedan con NULL (no anonimizados) y no se toca
ningún otro dato. `recreate="never"` obliga a un `ALTER TABLE ADD COLUMN`, sin recrear `pedidos`,
así que la CHECK `ck_pedidos_estado` se conserva tal cual.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-22 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | Sequence[str] | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ESTADOS = "'pendiente', 'confirmado', 'entregado', 'cancelado', 'caducado', 'anterior'"


def _pedidos_0010(metadata: sa.MetaData) -> sa.Table:
    """Tabla `pedidos` tal como la deja esta migración.

    Se pasa como `copy_from` al bajar, porque quitar la columna recrea la tabla en SQLite
    y así la CHECK no depende de la reflexión.
    """
    return sa.Table(
        "pedidos",
        metadata,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("cliente", sa.String(length=100), nullable=False),
        sa.Column("telefono", sa.String(length=30), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False),
        sa.Column("autorizacion_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("autorizacion_version", sa.String(length=20), nullable=True),
        sa.Column("estado", sa.String(length=12), nullable=False),
        sa.Column("anonimizado_en", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(f"estado IN ({ESTADOS})", name="ck_pedidos_estado"),
    )


def upgrade() -> None:
    with op.batch_alter_table("pedidos", recreate="never") as batch_op:
        batch_op.add_column(sa.Column("anonimizado_en", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table(
        "pedidos", copy_from=_pedidos_0010(sa.MetaData()), recreate="always"
    ) as batch_op:
        batch_op.drop_column("anonimizado_en")
