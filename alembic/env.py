"""Entorno de Alembic de tienda-acuarios.

Usa el mismo engine que la app (app/database.py), así que migra la base de datos indicada
por DATABASE_URL (app/config.py). Lo ejecutan tanto la CLI (`uv run alembic ...`) como el
arranque de la app (app/migraciones.py).
"""

from logging.config import fileConfig

from alembic import context

from app import models  # noqa: F401  (registra las tablas en Base.metadata)
from app.database import Base, engine

config = context.config

# Solo la CLI configura el logging: desde la app pisaría la configuración de uvicorn.
if config.config_file_name is not None and not config.attributes.get("desde_app"):
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Genera el SQL sin conectarse (`uv run alembic upgrade head --sql`)."""
    context.configure(
        url=engine.url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def _pragma_foreign_keys(connection, activas: bool) -> None:
    # PRAGMA foreign_keys no tiene efecto dentro de una transacción: se ejecuta y se confirma suelto.
    connection.exec_driver_sql(f"PRAGMA foreign_keys = {'ON' if activas else 'OFF'}")
    connection.commit()


def run_migrations_online() -> None:
    with engine.connect() as connection:
        es_sqlite = connection.dialect.name == "sqlite"
        if es_sqlite:
            # El modo batch recrea tablas (DROP + RENAME). Con las FK activas, borrar una tabla
            # referenciada (p. ej. productos, desde pedido_items) fallaría.
            _pragma_foreign_keys(connection, activas=False)
        try:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                # SQLite no admite la mayoría de ALTER TABLE: el modo batch recrea la tabla.
                render_as_batch=True,
            )
            with context.begin_transaction():
                context.run_migrations()
                if es_sqlite:
                    rotas = connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
                    if rotas:
                        raise RuntimeError(f"La migración dejó claves foráneas rotas: {rotas}")
        finally:
            if es_sqlite:
                connection.rollback()
                _pragma_foreign_keys(connection, activas=True)


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
