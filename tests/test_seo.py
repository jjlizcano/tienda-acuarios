"""RF-23: robots.txt y sitemap.xml para que los buscadores encuentren la tienda."""

import xml.etree.ElementTree as ET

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
        "https://tienda.example.com/terminos",
        *(f"https://tienda.example.com/producto/{i}" for i in sorted(ids)),
    ]


def test_sitemap_no_incluye_productos_inactivos(client):
    producto = client.get("/api/productos").json()[0]
    assert client.delete(f"/api/productos/{producto['id']}").status_code == 204

    urls = urls_del_sitemap(client.get("/sitemap.xml").text)

    assert f"http://testserver/producto/{producto['id']}" not in urls
    assert "http://testserver/" in urls
