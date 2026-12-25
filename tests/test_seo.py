"""RF-23 y RF-28: robots.txt, sitemap.xml, favicon y datos de cada página para los buscadores."""

import json
import re
import xml.etree.ElementTree as ET
from datetime import timedelta

import pytest
from sqlalchemy import update

from app.database import SessionLocal
from app.models import Pedido

ADMIN = {"X-Admin-Token": "token-de-prueba"}  # el token ficticio de conftest.py (RF-5 CA2)

NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}


def urls_del_sitemap(texto: str) -> list[str]:
    return [loc.text for loc in ET.fromstring(texto).findall("s:url/s:loc", NS)]


def test_robots_permite_la_tienda_bloquea_admin_y_apunta_al_sitemap(client, monkeypatch):
    monkeypatch.setattr("app.main.URL_PUBLICA", "https://tienda.example.com")

    respuesta = client.get("/robots.txt")

    assert respuesta.status_code == 200
    assert respuesta.headers["content-type"].startswith("text/plain")
    lineas = respuesta.text.splitlines()
    assert "User-agent: *" in lineas
    assert "Disallow: /admin" in lineas
    assert "Sitemap: https://tienda.example.com/sitemap.xml" in lineas
    # La API no se bloquea: el catálogo se pinta con JS a partir de ella.
    assert not any(linea.startswith("Disallow: /api") for linea in lineas)


def test_sin_url_publica_robots_y_sitemap_usan_la_url_de_la_peticion(client):
    assert "Sitemap: http://testserver/sitemap.xml" in client.get("/robots.txt").text
    assert urls_del_sitemap(client.get("/sitemap.xml").text)[0] == "http://testserver/"


def test_sitemap_lista_la_tienda_y_los_productos_activos(client, monkeypatch):
    monkeypatch.setattr("app.main.URL_PUBLICA", "https://tienda.example.com")
    ids = [p["id"] for p in client.get("/api/productos").json()]

    respuesta = client.get("/sitemap.xml")

    assert respuesta.status_code == 200
    assert respuesta.headers["content-type"].startswith("application/xml")
    assert urls_del_sitemap(respuesta.text) == [
        "https://tienda.example.com/",
        "https://tienda.example.com/cambios-devoluciones-garantia",
        "https://tienda.example.com/privacidad",
        *(f"https://tienda.example.com/producto/{i}" for i in sorted(ids)),
    ]


def test_sitemap_no_incluye_productos_inactivos(client):
    producto = client.get("/api/productos").json()[0]
    assert client.delete(f"/api/productos/{producto['id']}", headers=ADMIN).status_code == 204

    urls = urls_del_sitemap(client.get("/sitemap.xml").text)

    assert f"http://testserver/producto/{producto['id']}" not in urls
    assert "http://testserver/" in urls


# ---------- RF-28: favicon, URL canónicas, Open Graph y JSON-LD ----------

PAGINAS_CON_CANONICA = ("/", "/producto/1", "/cambios-devoluciones-garantia", "/privacidad", "/terminos")
SIN_CANONICA = ("/admin", "/producto/999999")
ENLACE_ICONO = '<link rel="icon" href="/static/favicon.svg" type="image/svg+xml">'


def canonicas(pagina: str) -> list[str]:
    return re.findall(r'<link rel="canonical" href="([^"]*)">', pagina)


def etiquetas_og(pagina: str, propiedad: str) -> list[str]:
    return re.findall(rf'<meta property="{propiedad}" content="([^"]*)">', pagina)


def bloques_json_ld(pagina: str) -> list[str]:
    return re.findall(r'<script type="application/ld\+json">(.*?)</script>', pagina, re.DOTALL)


def datos_del_producto(client, producto_id: int) -> dict:
    [bloque] = bloques_json_ld(client.get(f"/producto/{producto_id}").text)
    return json.loads(bloque)


def test_favicon_svg_propio_sin_texto_ni_recursos_externos(client):
    respuesta = client.get("/static/favicon.svg")

    assert respuesta.status_code == 200
    assert respuesta.headers["content-type"].startswith("image/svg+xml")
    raiz = ET.fromstring(respuesta.text)
    assert raiz.tag == "{http://www.w3.org/2000/svg}svg"
    _, _, ancho, alto = raiz.get("viewBox").split()
    assert ancho == alto
    assert {e.tag.split("}")[1] for e in raiz.iter()} <= {"svg", "rect", "path", "circle"}
    assert not any("href" in atributo for e in raiz.iter() for atributo in e.attrib)


@pytest.mark.parametrize("ruta", (*PAGINAS_CON_CANONICA, *SIN_CANONICA))
def test_todas_las_paginas_enlazan_el_favicon(client, ruta):
    assert client.get(ruta).text.count(ENLACE_ICONO) == 1


@pytest.mark.parametrize("ruta", PAGINAS_CON_CANONICA)
def test_url_canonica_absoluta_y_sin_parametros(client, monkeypatch, ruta):
    assert canonicas(client.get(f"{ruta}?utm_source=x&q=filtro").text) == [f"http://testserver{ruta}"]

    monkeypatch.setattr("app.main.URL_PUBLICA", "https://tienda.example.com")

    pagina = client.get(ruta).text
    assert canonicas(pagina) == [f"https://tienda.example.com{ruta}"]
    assert pagina.count("<title>") == 1


def test_la_canonica_del_producto_usa_su_id(client):
    assert canonicas(client.get("/producto/01").text) == ["http://testserver/producto/1"]


@pytest.mark.parametrize("ruta", SIN_CANONICA)
def test_admin_y_producto_no_disponible_no_tienen_canonica_ni_datos(client, ruta):
    pagina = client.get(ruta).text

    assert canonicas(pagina) == []
    assert bloques_json_ld(pagina) == []


def test_open_graph_de_la_portada(client, monkeypatch):
    monkeypatch.setattr("app.main.URL_PUBLICA", "https://tienda.example.com")

    pagina = client.get("/").text

    [descripcion] = re.findall(r'<meta name="description" content="([^"]*)">', pagina)
    assert etiquetas_og(pagina, "og:type") == ["website"]
    assert etiquetas_og(pagina, "og:site_name") == ["Acuaviver"]
    assert etiquetas_og(pagina, "og:title") == ["Acuaviver · Tienda de Acuariofilia"]
    assert etiquetas_og(pagina, "og:description") == [descripcion]
    assert etiquetas_og(pagina, "og:url") == canonicas(pagina) == ["https://tienda.example.com/"]
    assert '<meta name="twitter:card" content="summary">' in pagina
    assert etiquetas_og(pagina, "og:image") == []
    assert bloques_json_ld(pagina) == []


def test_la_pagina_de_producto_no_repite_etiquetas(client):
    pagina = client.get("/producto/1").text

    for propiedad in ("og:type", "og:site_name", "og:title", "og:description", "og:url"):
        assert len(etiquetas_og(pagina, propiedad)) == 1, propiedad
    assert pagina.count('name="description"') == 1


def test_json_ld_del_producto_solo_con_datos_de_la_tienda(client, monkeypatch):
    monkeypatch.setattr("app.main.URL_PUBLICA", "https://tienda.example.com")
    producto = client.get("/api/productos").json()[0]
    url = f"https://tienda.example.com/producto/{producto['id']}"

    # La semilla usa placeholders: sin foto propia no hay `image`.
    assert datos_del_producto(client, producto["id"]) == {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": producto["nombre"],
        "description": producto["descripcion"],
        "category": producto["categoria"],
        "url": url,
        "offers": {
            "@type": "Offer",
            "url": url,
            "price": producto["precio"],
            "priceCurrency": "COP",
            "availability": "https://schema.org/InStock",
        },
    }


def test_json_ld_con_foto_y_agotado(client):
    ruta = "/api/productos/1"
    assert client.patch(ruta, json={"imagen_url": "https://cdn.example.com/foto.webp", "stock": 0}, headers=ADMIN).status_code == 200

    datos = datos_del_producto(client, 1)

    assert datos["image"] == "https://cdn.example.com/foto.webp"
    assert datos["offers"]["availability"] == "https://schema.org/OutOfStock"


def test_json_ld_no_puede_cerrar_el_script(client):
    nombre = "Kit </script><script>alert(1)</script> <!-- & más"
    descripcion = 'Con "comillas", \\ barra y </ScRiPt ><img src=x onerror=alert(1)>'
    categoria = client.post("/api/categorias", json={"nombre": "</script> & <!--"}, headers=ADMIN).json()
    cambios = {"nombre": nombre, "descripcion": descripcion, "categoria_id": categoria["id"]}
    assert client.patch("/api/productos/1", json=cambios, headers=ADMIN).status_code == 200

    pagina = client.get("/producto/1").text

    [bloque] = bloques_json_ld(pagina)
    assert not set("<>&") & set(bloque)
    assert "<script>alert(1)" not in pagina and "<img src=x" not in pagina
    datos = json.loads(bloque)
    assert (datos["name"], datos["description"], datos["category"]) == (nombre, descripcion, categoria["nombre"])


def test_la_disponibilidad_cuenta_el_stock_de_los_pedidos_caducados(client):
    assert client.patch("/api/productos/1", json={"stock": 1}, headers=ADMIN).status_code == 200
    pedido = {
        "cliente": "Cliente de Prueba",
        "telefono": "3000000000",
        "items": [{"producto_id": 1, "cantidad": 1}],
        "autoriza_datos": True,
    }
    assert client.post("/api/pedidos", json=pedido).status_code == 201
    assert datos_del_producto(client, 1)["offers"]["availability"] == "https://schema.org/OutOfStock"

    with SessionLocal() as db:
        db.execute(update(Pedido).values(creado_en=Pedido.creado_en - timedelta(days=1)))
        db.commit()

    assert datos_del_producto(client, 1)["offers"]["availability"] == "https://schema.org/InStock"


def test_la_portada_lleva_la_verificacion_de_search_console(client):
    respuesta = client.get("/")

    assert respuesta.status_code == 200
    cabeza, _ = respuesta.text.split("</head>", 1)
    assert respuesta.text.count("google-site-verification") == 1
    assert cabeza.count('<meta name="google-site-verification" content="o--N0S4XsDohqFw2I-RossEzTyucMrbQF3vFq7k0ib0">') == 1
