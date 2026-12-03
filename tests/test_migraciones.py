"""Migraciones de Alembic: BD nueva, BD creada antes de Alembic y coherencia con los modelos."""

from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import func, inspect, select

from app.database import Base, SessionLocal, engine
from app.migraciones import configuracion_alembic, migrar_bd
from app.models import Producto


def version_actual() -> str | None:
    with engine.connect() as conn:
        return MigrationContext.configure(conn).get_current_revision()


def version_head() -> str:
    return ScriptDirectory.from_config(configuracion_alembic()).get_current_head()


def test_bd_nueva_queda_en_la_ultima_version(client):
    tablas = set(inspect(engine).get_table_names())

    assert {"productos", "pedidos", "pedido_items", "alembic_version"} <= tablas
    assert version_actual() == version_head()


def test_migraciones_coinciden_con_los_modelos(client):
    """Si falla, se cambió un modelo sin crear su migración (`uv run alembic revision --autogenerate`)."""
    with engine.connect() as conn:
        diferencias = compare_metadata(MigrationContext.configure(conn), Base.metadata)

    assert diferencias == []


def test_bd_creada_sin_alembic_se_migra_sin_perder_datos(bd_vacia):
    # Simula una BD de producción creada con create_all antes de introducir Alembic.
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        db.add(Producto(
            nombre="Producto existente", categoria="Filtros", descripcion="Ya estaba en la BD.",
            precio=10_000, stock=3, imagen_url="https://example.com/x.png",
        ))
        db.commit()
    assert version_actual() is None

    migrar_bd()

    assert version_actual() == version_head()
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Producto)) == 1
        assert db.scalar(select(Producto.stock).where(Producto.nombre == "Producto existente")) == 3


def test_migrar_dos_veces_no_falla(client):
    migrar_bd()

    assert version_actual() == version_head()
