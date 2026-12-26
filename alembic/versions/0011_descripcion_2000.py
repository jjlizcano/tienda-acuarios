"""Descripción de producto de hasta 2.000 caracteres (RF-35); antes, 300.

SQLite no permite cambiar el tipo de una columna: se recrea `productos` (modo batch) con su
definición completa, para conservar las CHECK, el nombre único, la FK, el índice y AUTOINCREMENT,
que autogenerate no detecta.

Al recrearla, SQLite deja `sqlite_sequence` en el id más alto que quede en la tabla. Si el último
producto se había eliminado, su id volvería a usarse (RF-20): por eso se restaura el valor anterior.

Si se interrumpe a mitad, se puede repetir: ver `_borrar_resto_de_un_intento`.

Al bajar no se corta ni se pierde ningún texto: SQLite no aplica el largo de VARCHAR, así que las
descripciones de más de 300 caracteres quedan enteras. La versión anterior de la app las muestra
completas, pero al editar una de ellas habrá que acortarla a 300 para poder guardarla.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-26 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | Sequence[str] | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _productos(metadata: sa.MetaData, largo_descripcion: int) -> sa.Table:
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
        sa.Column("descripcion", sa.String(length=largo_descripcion), nullable=False),
        sa.Column("precio", sa.Integer(), nullable=False),
        sa.Column("stock", sa.Integer(), nullable=False),
        sa.Column("imagen_url", sa.String(length=500), nullable=False),
        sa.Column("activo", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.CheckConstraint("precio > 0", name="ck_precio_positivo"),
        sa.CheckConstraint("stock >= 0", name="ck_stock_no_negativo"),
        sa.UniqueConstraint("nombre"),
        sa.Index("ix_productos_categoria_id", "categoria_id"),
    )


def _borrar_resto_de_un_intento(conexion: sa.Connection) -> None:
    """Quita la tabla temporal que deja una migración interrumpida; sin esto, la app no volvería a arrancar.

    El CREATE de la temporal se confirma solo, y del INSERT en adelante todo va en una transacción
    (con el DROP de `productos` y el RENAME): tras un corte, `productos` siempre está completa y la
    temporal sobra. Si `productos` no estuviera, la temporal podría ser la única copia: no se toca,
    y la migración falla al crearla.
    """
    if sa.inspect(conexion).has_table("productos"):
        op.execute("DROP TABLE IF EXISTS _alembic_tmp_productos")


def _cambiar_largo(de: int, a: int) -> None:
    conexion = op.get_bind()
    _borrar_resto_de_un_intento(conexion)
    ultimo_id = conexion.scalar(sa.text("SELECT seq FROM sqlite_sequence WHERE name = 'productos'"))
    with op.batch_alter_table(
        "productos",
        copy_from=_productos(sa.MetaData(), de),
        recreate="always",
        table_kwargs={"sqlite_autoincrement": True},
    ) as batch_op:
        batch_op.alter_column(
            "descripcion",
            existing_type=sa.String(length=de),
            type_=sa.String(length=a),
            existing_nullable=False,
        )
    if ultimo_id is not None:
        # Borrar e insertar: con la tabla vacía, la recreada no tiene fila en sqlite_sequence.
        conexion.execute(sa.text("DELETE FROM sqlite_sequence WHERE name = 'productos'"))
        conexion.execute(
            sa.text("INSERT INTO sqlite_sequence (name, seq) VALUES ('productos', :seq)"),
            {"seq": ultimo_id},
        )


def upgrade() -> None:
    _cambiar_largo(de=300, a=2000)


def downgrade() -> None:
    _cambiar_largo(de=2000, a=300)
