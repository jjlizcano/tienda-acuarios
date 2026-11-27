import os
import tempfile
from pathlib import Path

# La configuración se lee al importar app.config, así que estas variables deben fijarse
# antes de importar la app: BD temporal (nunca acuarios.db) y sin token de admin.
_tmp = Path(tempfile.mkdtemp(prefix="acuarios-tests-"))
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp / 'test.db'}"
os.environ["WHATSAPP_NUMBER"] = "573000000000"
os.environ["ADMIN_TOKEN"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture
def client():
    """Cliente con la BD recién creada y sembrada (el lifespan crea las tablas y la precarga)."""
    Base.metadata.drop_all(engine)
    with TestClient(app) as c:
        yield c
