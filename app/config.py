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

# Fotos subidas desde /admin (RF-12), servidas en /media. En Docker debe estar en un volumen.
# Una ruta relativa se toma desde la raíz del repo.
MEDIA_DIR = BASE_DIR / (os.getenv("MEDIA_DIR") or "media")

# Base absoluta para las etiquetas Open Graph de /producto/{id} (RF-13), ej. https://tienda.example.com.
# Si está vacía se usa la URL de la petición (detrás de un proxy, arranca uvicorn con --proxy-headers).
URL_PUBLICA = os.getenv("URL_PUBLICA", "").rstrip("/")

# Las categorías viven en la tabla `categorias` (RF-11); la migración 0003 siembra las iniciales.
