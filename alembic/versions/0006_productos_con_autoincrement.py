"""Ids de producto sin reutilización (RF-20): `productos` pasa a `AUTOINCREMENT`.

Sin AUTOINCREMENT, SQLite vuelve a dar el id más alto si se elimina ese producto, y el nuevo
heredaría su enlace `/producto/{id}` y los carritos guardados en el navegador. SQLite solo
permite añadirlo recreando la tabla (modo batch). Al copiar las filas, `sqlite_sequence` queda
en el id más alto. Los datos y las referencias desde otras tablas se conservan.

Escrita a mano: autogenerate no detecta `sqlite_autoincrement`.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-09 18:40:23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _productos(metadata: sa.MetaData) -> sa.Table:
    """Columnas, restricciones e índices de `productos`, para recrearla sin perder ninguno."""
    sa.Table("categorias", metadata, sa.Column("id", sa.Integer(), primary_key=True))
    return sa.Table(
        "productos",
        metadata,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("nombre", sa.String(length=120), nullable=False),
        sa.Column(
            "categoria_id",
            sa.Integer(),
            sa.ForeignKey("categorias.id", name="fk_productos_categoria_id"),
            nullable=False,
        ),
        sa.Column("descripcion", sa.String(length=300), nullable=False),
        sa.Column("precio", sa.Integer(), nullable=False),
        sa.Column("stock", sa.Integer(), nullable=False),
        sa.Column("imagen_url", sa.String(length=500), nullable=False),
        sa.Column("activo", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.CheckConstraint("precio > 0", name="ck_precio_positivo"),
        sa.CheckConstraint("stock >= 0", name="ck_stock_no_negativo"),
        sa.UniqueConstraint("nombre"),
        sa.Index("ix_productos_categoria_id", "categoria_id"),
    )


def _recrear_productos(autoincrement: bool) -> None:
    with op.batch_alter_table(
        "productos",
        copy_from=_productos(sa.MetaData()),
        recreate="always",
        table_kwargs={"sqlite_autoincrement": autoincrement},
    ):
        pass


def upgrade() -> None:
    _recrear_productos(autoincrement=True)


def downgrade() -> None:
    _recrear_productos(autoincrement=False)
