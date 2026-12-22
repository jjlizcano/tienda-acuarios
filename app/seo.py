"""Etiquetas para buscadores y vistas previas al compartir (RF-28). El favicon es static/favicon.svg."""

import html
import json

# El mismo enlace está escrito en static/index.html y static/admin.html.
FAVICON = '<link rel="icon" href="/static/favicon.svg" type="image/svg+xml">'


def canonica(url: str) -> str:
    return f'<link rel="canonical" href="{html.escape(url, quote=True)}">'


def json_ld(datos: dict) -> str:
    """Bloque `application/ld+json` que ningún texto de la BD puede cerrar.

    Dentro de un `<script>` no valen las entidades HTML: `<`, `>` y `&` van como escapes de JSON, que al
    leerlo devuelven el carácter original (RF-28 CA5).
    """
    texto = json.dumps(datos, ensure_ascii=False)
    texto = texto.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return f'<script type="application/ld+json">{texto}</script>'
