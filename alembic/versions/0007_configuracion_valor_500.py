"""Datos del negocio (RF-24): `configuracion.valor` pasa de 200 a 500 caracteres.

Los enlaces de Google Maps superan los 200. No crea filas: un dato sin guardar se lee vacío.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-16 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("configuracion") as batch_op:
        batch_op.alter_column(
            "valor", existing_type=sa.String(length=200), type_=sa.String(length=500), existing_nullable=False
        )


def downgrade() -> None:
    with op.batch_alter_table("configuracion") as batch_op:
        batch_op.alter_column(
            "valor", existing_type=sa.String(length=500), type_=sa.String(length=200), existing_nullable=False
        )
