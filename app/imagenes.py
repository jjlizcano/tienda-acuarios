"""Conversión de las fotos subidas desde /admin a WebP optimizado (RF-12)."""

import io

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 8 * 1024 * 1024  # tamaño máximo del archivo subido
LADO_MAXIMO = 1200  # px del lado mayor tras redimensionar
CALIDAD_WEBP = 80
MAX_PIXELES = 40_000_000  # por encima se considera una bomba de descompresión
FORMATOS_ADMITIDOS = {"JPEG", "PNG", "WEBP", "AVIF"}  # AVIF desde RF-17


class ImagenInvalida(ValueError):
    """El archivo no es una imagen admitida; el mensaje se muestra al usuario."""


def convertir_a_webp(datos: bytes) -> bytes:
    """Valida la imagen, corrige la orientación EXIF, la reduce y la devuelve como WebP sin metadatos."""
    try:
        with Image.open(io.BytesIO(datos)) as original:
            # El formato lo detecta Pillow por el contenido, no por la extensión ni el Content-Type.
            if original.format not in FORMATOS_ADMITIDOS:
                raise ImagenInvalida("Formato no admitido: usa una imagen JPG, PNG, WebP o AVIF")
            if original.width * original.height > MAX_PIXELES:
                raise ImagenInvalida("La imagen tiene demasiados píxeles (máximo 40 megapíxeles)")
            original.load()
            imagen = ImageOps.exif_transpose(original)
    except ImagenInvalida:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, ValueError):
        raise ImagenInvalida("El archivo no es una imagen válida") from None

    transparente = imagen.mode in ("RGBA", "LA", "PA") or (
        imagen.mode == "P" and "transparency" in imagen.info
    )
    imagen = imagen.convert("RGBA" if transparente else "RGB")
    imagen.thumbnail((LADO_MAXIMO, LADO_MAXIMO), Image.Resampling.LANCZOS)  # no agranda

    salida = io.BytesIO()
    # Sin exif= ni icc_profile=: el WebP no conserva metadatos (GPS, cámara…).
    imagen.save(salida, "WEBP", quality=CALIDAD_WEBP, method=6)
    return salida.getvalue()
