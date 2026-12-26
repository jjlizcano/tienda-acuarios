"""Intenciones de pedido sin datos personales adicionales (RF-36).

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-26 13:39:09.474337

"""
from typing import Sequence, Union

from alembic import context, op


# revision identifiers, used by Alembic.
revision: str = '0012'
down_revision: Union[str, Sequence[str], None] = '0011'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# DDL de SQLite generado por Alembic. Se conserva literalmente para reconocer
# solo la tabla de esta revisión si CREATE sobrevivió al UPDATE de la versión.
CREAR = """CREATE TABLE intenciones_pedido (
    huella BLOB NOT NULL,
    creado_en DATETIME NOT NULL,
    pedido_id INTEGER,
    PRIMARY KEY (huella),
    FOREIGN KEY(pedido_id) REFERENCES pedidos (id),
    UNIQUE (pedido_id)
)"""


def upgrade() -> None:
    if context.is_offline_mode():
        op.execute(CREAR)
        return
    conexion = op.get_bind()
    objetos = conexion.exec_driver_sql(
        "SELECT type, sql FROM sqlite_schema WHERE tbl_name = 'intenciones_pedido' COLLATE NOCASE"
    ).all()
    if not objetos:
        op.execute(CREAR)
        return

    # Solo se permiten la tabla y los dos índices automáticos de PK y UNIQUE.
    tablas = [sql for tipo, sql in objetos if tipo == "table"]
    if (
        len(tablas) != 1 or tablas[0].split() != CREAR.split()
        or objetos.count(("index", None)) != 2 or len(objetos) != 3
    ):
        raise RuntimeError("Esquema incompatible de intenciones_pedido. Se conservan los datos.")
    if conexion.exec_driver_sql("PRAGMA foreign_key_check(intenciones_pedido)").first():
        raise RuntimeError("Vínculo incompatible en intenciones_pedido. Se conservan los datos.")


def downgrade() -> None:
    if op.get_bind().exec_driver_sql("SELECT 1 FROM intenciones_pedido LIMIT 1").first():
        raise RuntimeError("No se pueden perder las huellas de intentos de pedido")
    op.drop_table('intenciones_pedido')
