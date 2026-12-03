"""Configuración de la tienda (RF-14): tabla clave-valor `configuracion`.

Solo crea la tabla; no toca productos, categorías ni pedidos. La fila `whatsapp_numero` la
siembra el arranque de la app (`sembrar_configuracion`) con `WHATSAPP_NUMBER`, porque su valor
inicial depende del entorno y la migración no debe leerlo.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-02 23:04:13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "configuracion",
        sa.Column("clave", sa.String(length=50), nullable=False),
        sa.Column("valor", sa.String(length=200), nullable=False),
        sa.PrimaryKeyConstraint("clave"),
    )


def downgrade() -> None:
    op.drop_table("configuracion")
