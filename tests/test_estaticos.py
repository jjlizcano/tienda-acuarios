"""RF-33: quien ya visitó la tienda recibe la versión nueva del CSS y del JavaScript."""

import hashlib
import html
import json
import os
import re
import shutil

import pytest

from app import main
from app.config import STATIC_DIR

TIENDA = {"css/tokens.css", "css/app.css", "js/comun.js", "js/tienda.js"}
AVISO = {"css/tokens.css", "css/app.css", "js/comun.js"}  # páginas legales y producto no disponible
PAGINAS = {
    "/": TIENDA,
    "/producto/1": TIENDA,
    "/admin": {"css/tokens.css", "css/app.css", "js/comun.js", "js/admin.js"},
    "/producto/999999": AVISO,
    "/cambios-devoluciones-garantia": AVISO,
    "/privacidad": AVISO,
    "/terminos": AVISO,
}


def enlaces(pagina: str) -> dict[str, str | None]:
    """{archivo: versión} de cada .css y .js propio que la página enlaza."""
    return dict(re.findall(r'(?:href|src)="/static/((?:css|js)/[^"?]+)(?:\?v=([0-9a-f]+))?"', pagina))


@pytest.fixture
def estaticos(tmp_path, monkeypatch):
    """Copia de static/ que se puede cambiar, como al publicar una versión nueva."""
    copia = tmp_path / "static"
    shutil.copytree(STATIC_DIR, copia)
    monkeypatch.setattr(main, "STATIC_DIR", copia)
    montaje = next(r.app for r in main.app.routes if getattr(r, "name", None) == "static")
    monkeypatch.setattr(montaje, "directory", copia)
    monkeypatch.setattr(montaje, "all_directories", [copia])
    return copia


@pytest.mark.parametrize("ruta", PAGINAS)
def test_cada_pagina_enlaza_sus_archivos_con_la_version_del_contenido(client, ruta):
    respuesta = client.get(ruta)

    esperado = {a: hashlib.sha256((STATIC_DIR / a).read_bytes()).hexdigest()[:12] for a in PAGINAS[ruta]}
    assert enlaces(respuesta.text) == esperado
    assert respuesta.headers["Cache-Control"] == "no-cache"  # el HTML viejo apuntaría a la versión vieja
    assert respuesta.status_code == (404 if ruta == "/producto/999999" else 200)


@pytest.mark.parametrize("archivo", ["css/tokens.css", "css/app.css", "js/comun.js", "js/tienda.js", "js/admin.js"])
def test_al_cambiar_un_archivo_cambia_solo_su_direccion(client, estaticos, archivo):
    rutas = [ruta for ruta, archivos in PAGINAS.items() if archivo in archivos]
    antes = {ruta: enlaces(client.get(ruta).text) for ruta in rutas}

    (estaticos / archivo).write_bytes((estaticos / archivo).read_bytes() + b"\n/* nuevo */\n")

    for ruta in rutas:
        despues = enlaces(client.get(ruta).text)
        assert {a for a in despues if despues[a] != antes[ruta][a]} == {archivo}
    nuevo = client.get(f"/static/{archivo}", params={"v": despues[archivo]})
    assert nuevo.text.rstrip().endswith("/* nuevo */")


def test_la_version_no_depende_de_la_fecha_del_archivo(client, estaticos):
    antes = enlaces(client.get("/").text)

    for archivo in antes:
        os.utime(estaticos / archivo, (1_000_000_000, 1_000_000_000))

    assert enlaces(client.get("/").text) == antes


def test_lo_pedido_con_la_version_vigente_no_se_vuelve_a_descargar(client):
    version = enlaces(client.get("/").text)["css/app.css"]

    primera = client.get("/static/css/app.css", params={"v": version})
    revalidada = client.get(
        "/static/css/app.css", params={"v": version}, headers={"If-None-Match": primera.headers["ETag"]}
    )

    assert primera.headers["Cache-Control"] == "public, max-age=31536000, immutable"
    assert revalidada.status_code == 304 and not revalidada.content
    assert revalidada.headers["Cache-Control"] == primera.headers["Cache-Control"]


def test_una_version_que_no_es_la_vigente_no_se_guarda_sin_comprobar(client):
    respuesta = client.get("/static/css/app.css", params={"v": "000000000000"})

    assert respuesta.status_code == 200 and respuesta.headers["Cache-Control"] == "no-cache"


def test_un_archivo_inexistente_con_version_sigue_dando_404(client):
    respuesta = client.get("/static/css/no-existe.css", params={"v": "000000000000"})

    assert respuesta.status_code == 404 and "immutable" not in respuesta.headers.get("Cache-Control", "")


@pytest.mark.parametrize("campo", ["nombre", "descripcion"])
def test_un_producto_que_menciona_un_archivo_estatico_no_rompe_su_pagina(client, campo):
    texto = 'A "/static/js/no.js" src="/static/js/no.js" href="/static/css/app.css" x'
    datos = {"nombre": "Producto de prueba", "descripcion": "Descripción de prueba", "precio": 1000, "stock": 1,
             "categoria_id": client.get("/api/categorias").json()[0]["id"], campo: texto}
    creado = client.post("/api/productos", json=datos, headers={"X-Admin-Token": "token-de-prueba"})
    assert creado.status_code == 201, creado.text

    respuesta = client.get(f"/producto/{creado.json()['id']}")

    assert respuesta.status_code == 200
    bloque = re.search(r'<script type="application/ld\+json">(.*?)</script>', respuesta.text).group(1)
    assert json.loads(bloque)[{"nombre": "name", "descripcion": "description"}[campo]] == texto
    assert html.escape(texto) in respuesta.text  # tal cual en las etiquetas, sin versión añadida
    assert set(enlaces(respuesta.text)) == TIENDA
