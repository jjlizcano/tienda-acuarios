import os
import tempfile
from pathlib import Path

# La configuración se lee al importar app.config, así que estas variables deben fijarse
# antes de importar la app: BD temporal (nunca acuarios.db) y un token de admin ficticio.
_tmp = Path(tempfile.mkdtemp(prefix="acuarios-tests-"))
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp / 'test.db'}"
os.environ["WHATSAPP_NUMBER"] = "573000000000"
os.environ["ADMIN_TOKEN"] = "token-de-prueba"  # ficticio; sin él la administración da 403 (RF-5 CA2)
os.environ["MEDIA_DIR"] = str(_tmp / "media")  # fotos subidas (RF-12), nunca en media/ del repo
os.environ["URL_PUBLICA"] = ""
for nombre in list(os.environ):
    if nombre.startswith("PEDIDOS_V1_"):
        del os.environ[nombre]

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, engine  # noqa: E402
from app.limites import PEDIDOS, TOKEN_FALLIDO  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture
def presupuesto_ficticio(monkeypatch, tmp_path):
    from app import capacidad

    ventana = capacidad.Ventana(100, 200, 300)
    p = capacidad.Presupuesto(ventana, ventana, ventana, 400, 500, 1)
    monkeypatch.setattr(capacidad, "presupuesto", p)
    monkeypatch.setattr(capacidad, "archivo_marcas", tmp_path / "marcas.db")
    return p


def vaciar_bd() -> None:
    """Borra todas las tablas, también `alembic_version` (no está en los modelos)."""
    Base.metadata.drop_all(engine)
    with engine.begin() as conn:
        conn.exec_driver_sql("DROP TABLE IF EXISTS alembic_version")


@pytest.fixture
def bd_vacia() -> None:
    """BD sin ninguna tabla, sin arrancar la app."""
    vaciar_bd()


@pytest.fixture
def client():
    """Cliente con la BD recién creada y sembrada (el lifespan aplica las migraciones y la precarga)."""
    vaciar_bd()
    PEDIDOS.vaciar()  # los límites viven en memoria (RF-27): cada test empieza sin historial
    TOKEN_FALLIDO.vaciar()
    with TestClient(app) as c:
        yield c
