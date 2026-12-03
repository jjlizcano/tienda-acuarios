import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"

DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'acuarios.db'}")

# Número de WhatsApp de la tienda en formato internacional sin "+" (ej. 573001234567).
# Si está vacío, wa.me deja que el cliente elija el contacto.
WHATSAPP_NUMBER = "".join(ch for ch in os.getenv("WHATSAPP_NUMBER", "") if ch.isdigit())

# Si se define, los endpoints de administración exigen el header X-Admin-Token.
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "")

# Las categorías viven en la tabla `categorias` (RF-11); la migración 0003 siembra las iniciales.
