"""Esquema inicial: productos, pedidos y pedido_items.

Refleja el esquema que creaba `Base.metadata.create_all` antes de usar Alembic.

Es idempotente: las bases de datos creadas con `create_all` (sin tabla `alembic_version`)
ya tienen estas tablas, así que solo se crean las que falten y Alembic registra la versión
sin tocar los datos.

Revision ID: 0001
Revises:
Create Date: 2026-12-02 19:44:43.766890
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _existe(tabla: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(tabla)


def upgrade() -> None:
    if not _existe("pedidos"):
        op.create_table(
            "pedidos",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("cliente", sa.String(length=100), nullable=False),
            sa.Column("telefono", sa.String(length=30), nullable=False),
            sa.Column("total", sa.Integer(), nullable=False),
            sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )

    if not _existe("productos"):
        op.create_table(
            "productos",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("nombre", sa.String(length=120), nullable=False),
            sa.Column("categoria", sa.String(length=40), nullable=False),
            sa.Column("descripcion", sa.String(length=300), nullable=False),
            sa.Column("precio", sa.Integer(), nullable=False),
            sa.Column("stock", sa.Integer(), nullable=False),
            sa.Column("imagen_url", sa.String(length=500), nullable=False),
            sa.CheckConstraint("precio > 0", name="ck_precio_positivo"),
            sa.CheckConstraint("stock >= 0", name="ck_stock_no_negativo"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("nombre"),
        )
        op.create_index("ix_productos_categoria", "productos", ["categoria"], unique=False)

    if not _existe("pedido_items"):
        op.create_table(
            "pedido_items",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("pedido_id", sa.Integer(), nullable=False),
            sa.Column("producto_id", sa.Integer(), nullable=False),
            sa.Column("nombre", sa.String(length=120), nullable=False),
            sa.Column("precio_unitario", sa.Integer(), nullable=False),
            sa.Column("cantidad", sa.Integer(), nullable=False),
            sa.Column("subtotal", sa.Integer(), nullable=False),
            sa.ForeignKeyConstraint(["pedido_id"], ["pedidos.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["producto_id"], ["productos.id"]),
            sa.PrimaryKeyConstraint("id"),
        )


def downgrade() -> None:
    # Borra todas las tablas y sus datos. Solo para desarrollo, nunca en producción.
    op.drop_table("pedido_items")
    op.drop_index("ix_productos_categoria", table_name="productos")
    op.drop_table("productos")
    op.drop_table("pedidos")
