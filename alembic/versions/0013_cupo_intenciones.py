"""cupo_intenciones

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-27 00:04:32.059968

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0013'
down_revision: Union[str, Sequence[str], None] = '0012'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # DDL y versión en la misma transacción, incluso con sqlite3 en modo legado.
    if not op.get_bind().connection.driver_connection.in_transaction:
        op.execute("BEGIN IMMEDIATE")
    op.create_table('cupo_intenciones',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('dia', sa.String(length=10), nullable=False),
    sa.Column('diario', sa.Integer(), nullable=False),
    sa.Column('total', sa.Integer(), nullable=False),
    sa.CheckConstraint('id = 1 AND total >= diario AND diario >= 0'),
    sa.PrimaryKeyConstraint('id')
    )
    op.execute("""
        INSERT INTO cupo_intenciones (id, dia, diario, total)
        SELECT 1, date('now'), count(CASE WHEN date(creado_en) = date('now') THEN 1 END),
               count(*) FROM intenciones_pedido
    """)


def downgrade() -> None:
    if op.get_bind().exec_driver_sql("SELECT 1 FROM intenciones_pedido LIMIT 1").first():
        raise RuntimeError("Con huellas no se puede retirar el contador de capacidad")
    op.drop_table('cupo_intenciones')
