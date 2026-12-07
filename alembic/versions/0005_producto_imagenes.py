"""Varias fotos por producto (RF-18): tabla `producto_imagenes`.

Crea la tabla y copia como primera foto (`orden` 0) la `imagen_url` de cada producto que ya
tenga foto propia: no vacía ni de placehold.co. `productos.imagen_url` no cambia; la app la
mantiene igual a la primera foto. No toca otras tablas.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-06 21:32:07
"""

from collections.abc import Sequence
from urllib.parse import urlsplit

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _es_placeholder(url: str | None) -> bool:
    """Copia de la regla de `app.seed.es_placeholder` a la fecha de esta migración.

    Se copia a propósito: una migración no debe depender de código que puede cambiar.
    """
    if not url or not url.strip():
        return True
    try:
        host = (urlsplit(url.strip()).hostname or "").lower()
    except ValueError:
        return False
    return host == "placehold.co" or host.endswith(".placehold.co")


def upgrade() -> None:
    imagenes = op.create_table(
        "producto_imagenes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("producto_id", sa.Integer(), nullable=False),
        sa.Column("url", sa.String(length=500), nullable=False),
        sa.Column("orden", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["producto_id"], ["productos.id"], name="fk_producto_imagenes_producto_id"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_producto_imagenes_producto_id", "producto_imagenes", ["producto_id"], unique=False
    )

    conexion = op.get_bind()
    filas = conexion.execute(sa.text("SELECT id, imagen_url FROM productos ORDER BY id")).all()
    copias = [
        {"producto_id": id_, "url": url, "orden": 0}
        for id_, url in filas
        if not _es_placeholder(url)
    ]
    if copias:
        op.bulk_insert(imagenes, copias)


def downgrade() -> None:
    op.drop_index("ix_producto_imagenes_producto_id", table_name="producto_imagenes")
    op.drop_table("producto_imagenes")
