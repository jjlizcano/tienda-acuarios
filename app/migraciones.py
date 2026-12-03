"""Aplica las migraciones de Alembic al arrancar la app.

Equivale a `uv run alembic upgrade head`. Sirve para bases de datos nuevas (crea todo) y
para las creadas antes de Alembic con `create_all` (la migración 0001 no recrea las tablas
que ya existen y solo registra la versión).
"""

from alembic import command
from alembic.config import Config

from .config import BASE_DIR

ALEMBIC_INI = BASE_DIR / "alembic.ini"


def configuracion_alembic() -> Config:
    config = Config(str(ALEMBIC_INI))
    config.attributes["desde_app"] = True  # env.py no toca el logging de uvicorn
    return config


def migrar_bd() -> None:
    command.upgrade(configuracion_alembic(), "head")
