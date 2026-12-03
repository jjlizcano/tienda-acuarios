"""Categorías dinámicas (RF-11): tabla `categorias` y `productos.categoria_id`.

1. Crea `categorias` y siembra las 11 categorías iniciales, más cualquier otra que ya usen
   los productos existentes (para no perder ninguna).
2. Añade `productos.categoria_id`, lo rellena a partir del texto `productos.categoria` y
   recrea la tabla (modo batch de SQLite) con la FK, el índice nuevo y sin la columna de texto.

Los productos, pedidos y líneas de pedido se conservan. `alembic/env.py` desactiva las FK de
SQLite mientras dura la migración: al recrear `productos`, el DROP TABLE fallaría porque
`pedido_items` la referencia.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-02 20:10:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CATEGORIAS_INICIALES = [
    "Iluminación",
    "Filtros",
    "Sustratos",
    "Acondicionadores",
    "Accesorios",
    "Alimentos",
    "Peces",
    "Plantas naturales",
    "Urnas y Acuarios",
    "Calefacción y Aireación",
    "Medicamentos y Tests",
]


def _productos_0002(metadata: sa.MetaData) -> sa.Table:
    """Tabla `productos` tal como la dejó la migración 0002.

    Se pasa como `copy_from` al modo batch para que la tabla recreada conserve las CHECK,
    los índices y el `server_default` sin depender de la reflexión de SQLite.
    """
    return sa.Table(
        "productos",
        metadata,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("nombre", sa.String(length=120), nullable=False),
        sa.Column("categoria", sa.String(length=40), nullable=False),
        sa.Column("descripcion", sa.String(length=300), nullable=False),
        sa.Column("precio", sa.Integer(), nullable=False),
        sa.Column("stock", sa.Integer(), nullable=False),
        sa.Column("imagen_url", sa.String(length=500), nullable=False),
        sa.Column("activo", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("categoria_id", sa.Integer(), nullable=True),
        sa.CheckConstraint("precio > 0", name="ck_precio_positivo"),
        sa.CheckConstraint("stock >= 0", name="ck_stock_no_negativo"),
        sa.UniqueConstraint("nombre"),
        sa.Index("ix_productos_categoria", "categoria"),
    )


def upgrade() -> None:
    categorias = op.create_table(
        "categorias",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("nombre", sa.String(length=40), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("nombre"),
    )

    conn = op.get_bind()
    en_uso = conn.execute(sa.text("SELECT DISTINCT categoria FROM productos")).scalars().all()
    nombres = CATEGORIAS_INICIALES + sorted(set(en_uso) - set(CATEGORIAS_INICIALES))
    op.bulk_insert(categorias, [{"nombre": n} for n in nombres])

    # 1) columna nueva, todavía opcional (ALTER TABLE ADD COLUMN, sin recrear la tabla)
    with op.batch_alter_table("productos") as batch_op:
        batch_op.add_column(sa.Column("categoria_id", sa.Integer(), nullable=True))

    # 2) enlazar cada producto con su categoría por nombre
    op.execute(
        "UPDATE productos SET categoria_id = "
        "(SELECT categorias.id FROM categorias WHERE categorias.nombre = productos.categoria)"
    )

    # 3) recrear la tabla: obligatoria, con FK e índice, y sin la columna de texto
    with op.batch_alter_table(
        "productos", copy_from=_productos_0002(sa.MetaData()), recreate="always"
    ) as batch_op:
        batch_op.alter_column("categoria_id", existing_type=sa.Integer(), nullable=False)
        batch_op.create_foreign_key(
            "fk_productos_categoria_id", "categorias", ["categoria_id"], ["id"]
        )
        batch_op.drop_index("ix_productos_categoria")
        batch_op.drop_column("categoria")
        batch_op.create_index("ix_productos_categoria_id", ["categoria_id"], unique=False)


def _productos_0003(metadata: sa.MetaData) -> sa.Table:
    """Tabla `productos` tal como la deja esta migración (para el downgrade)."""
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
        sa.Column("categoria", sa.String(length=40), nullable=True),
        sa.CheckConstraint("precio > 0", name="ck_precio_positivo"),
        sa.CheckConstraint("stock >= 0", name="ck_stock_no_negativo"),
        sa.UniqueConstraint("nombre"),
        sa.Index("ix_productos_categoria_id", "categoria_id"),
    )


def downgrade() -> None:
    # Vuelve al texto en productos.categoria. Solo para desarrollo, nunca en producción.
    with op.batch_alter_table("productos") as batch_op:
        batch_op.add_column(sa.Column("categoria", sa.String(length=40), nullable=True))
    op.execute(
        "UPDATE productos SET categoria = "
        "(SELECT categorias.nombre FROM categorias WHERE categorias.id = productos.categoria_id)"
    )
    with op.batch_alter_table(
        "productos", copy_from=_productos_0003(sa.MetaData()), recreate="always"
    ) as batch_op:
        batch_op.alter_column("categoria", existing_type=sa.String(length=40), nullable=False)
        batch_op.drop_index("ix_productos_categoria_id")
        batch_op.drop_constraint("fk_productos_categoria_id", type_="foreignkey")
        batch_op.drop_column("categoria_id")
        batch_op.create_index("ix_productos_categoria", ["categoria"], unique=False)
    op.drop_table("categorias")
