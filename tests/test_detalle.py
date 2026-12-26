"""RF-13 · Vista de detalle de producto con URL compartible."""

import html
import io
import re

from PIL import Image

ADMIN = {"X-Admin-Token": "token-de-prueba"}  # el token ficticio de conftest.py (RF-5 CA2)


def producto_por_nombre(client, nombre: str) -> dict:
    return next(p for p in client.get("/api/productos").json() if p["nombre"] == nombre)


def meta(pagina: str, propiedad: str) -> str:
    coincidencia = re.search(rf'<meta property="{propiedad}" content="([^"]*)">', pagina)
    assert coincidencia, f"falta {propiedad}"
    return html.unescape(coincidencia.group(1))


# CA1


def test_obtener_producto_activo(client):
    chihiros = producto_por_nombre(client, "Chihiros WRGB II 60")

    resp = client.get(f"/api/productos/{chihiros['id']}")

    assert resp.status_code == 200
    assert resp.json() == chihiros


def test_obtener_producto_inexistente_o_inactivo_da_404(client):
    chihiros = producto_por_nombre(client, "Chihiros WRGB II 60")
    client.delete(f"/api/productos/{chihiros['id']}", headers=ADMIN)

    assert client.get(f"/api/productos/{chihiros['id']}").status_code == 404
    assert client.get("/api/productos/999999").status_code == 404


# CA2


def test_pagina_de_producto_con_etiquetas_open_graph(client):
    chihiros = producto_por_nombre(client, "Chihiros WRGB II 60")

    resp = client.get(f"/producto/{chihiros['id']}")

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/html")
    pagina = resp.text
    assert "<title>Chihiros WRGB II 60 · Acuaviver</title>" in pagina
    assert pagina.count("<title>") == 1
    assert meta(pagina, "og:title") == "Chihiros WRGB II 60"
    assert "$1.250.000 COP" in meta(pagina, "og:description")
    # Sin foto propia (placeholder de la semilla) no se anuncia og:image (RF-16 CA7).
    assert chihiros["imagen_url"].startswith("https://placehold.co/")
    assert 'property="og:image"' not in pagina
    assert '<meta name="twitter:card" content="summary">' in pagina
    assert meta(pagina, "og:url") == f"http://testserver/producto/{chihiros['id']}"
    assert re.search(r'<script src="/static/js/tienda\.js\?v=[0-9a-f]{12}">', pagina)  # es la tienda


def test_og_image_absoluta_para_fotos_subidas_y_url_publica(client, monkeypatch):
    monkeypatch.setattr("app.main.URL_PUBLICA", "https://tienda.example.com")
    producto = client.get("/api/productos").json()[0]
    salida = io.BytesIO()
    Image.new("RGB", (300, 200), (0, 100, 200)).save(salida, "JPEG")
    url = client.post(
        f"/api/productos/{producto['id']}/imagen", files={"archivo": ("f.jpg", salida.getvalue(), "image/jpeg")},
        headers=ADMIN,
    ).json()["imagen_url"]

    pagina = client.get(f"/producto/{producto['id']}").text

    assert meta(pagina, "og:image") == f"https://tienda.example.com{url}"
    assert meta(pagina, "og:url") == f"https://tienda.example.com/producto/{producto['id']}"
    assert '<meta name="twitter:card" content="summary_large_image">' in pagina


def test_og_image_con_foto_externa_y_sin_ella_con_cualquier_url_de_placehold_co(client):
    # RF-16 CA7: una foto externa real se anuncia tal cual; cualquier variante de placehold.co, no.
    producto = client.get("/api/productos").json()[0]
    ruta = f"/api/productos/{producto['id']}"

    client.patch(ruta, json={"imagen_url": "https://cdn.example.com/fotos/lampara.webp"}, headers=ADMIN)
    assert meta(client.get(f"/producto/{producto['id']}").text, "og:image") == "https://cdn.example.com/fotos/lampara.webp"

    for url in ("HTTPS://PLACEHOLD.CO/600x400", "https://www.placehold.co/600", "http://placehold.co/1x1.png?text=a"):
        assert client.patch(ruta, json={"imagen_url": url}, headers=ADMIN).status_code == 200
        assert 'property="og:image"' not in client.get(f"/producto/{producto['id']}").text, url


def test_es_placeholder_compara_el_host():
    from app.seed import es_placeholder, imagen_placeholder

    for url in (None, "", imagen_placeholder("Kit"), "HTTPS://PLACEHOLD.CO/600x400", "//placehold.co/600x400.png",
                "https://www.placehold.co/x", "https://placehold.co/600"):
        assert es_placeholder(url), url
    for url in ("/media/productos/8-a.webp", "https://example.com/placehold.co/x.png", "https://notplacehold.co/x"):
        assert not es_placeholder(url), url


# CA3


def test_pagina_de_producto_inexistente_o_inactivo_da_404_con_enlace_a_la_tienda(client):
    chihiros = producto_por_nombre(client, "Chihiros WRGB II 60")
    client.delete(f"/api/productos/{chihiros['id']}", headers=ADMIN)

    for ruta in (f"/producto/{chihiros['id']}", "/producto/999999"):
        resp = client.get(ruta)
        assert resp.status_code == 404
        assert resp.headers["content-type"].startswith("text/html")
        assert 'href="/"' in resp.text
        assert "Chihiros" not in resp.text


# CA4, CA5 y CA6 (comportamiento del cliente; recorrido también en el navegador)


def test_interfaz_de_detalle_en_la_tienda(client):
    index = client.get("/").text
    js = client.get("/static/js/tienda.js").text

    assert 'id="detalle"' in index
    assert 'href="/producto/${p.id}" data-detalle' in js  # las tarjetas enlazan al detalle
    assert "api(`/api/productos/${id}`)" in js
    assert "agregarAlCarrito(productoEnDetalle)" in js  # mismo carrito y control de stock
    assert "history.pushState" in js and '"popstate"' in js
    assert "navigator.share" in js and "navigator.clipboard.writeText" in js
    # Desde RF-14 el enlace abre el chat de la tienda (ver tests/test_configuracion.py).
    assert "https://wa.me/${estado.whatsapp}?text=" in js
    assert "Preguntar por WhatsApp" in js and "Enviar por WhatsApp" not in js


# CA7


def test_texto_de_la_bd_se_escapa_en_la_pagina_y_en_el_cliente(client):
    producto = client.get("/api/productos").json()[0]
    nombre = '<script>alert("x")</script> Lámpara "pro"'
    assert client.patch(f"/api/productos/{producto['id']}", json={"nombre": nombre}, headers=ADMIN).status_code == 200

    pagina = client.get(f"/producto/{producto['id']}").text

    assert "<script>alert" not in pagina
    assert "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;" in pagina
    assert meta(pagina, "og:title") == nombre

    js = client.get("/static/js/tienda.js").text.replace("\r\n", "\n")
    inicio = js.index("function renderDetalle")
    funcion = js[inicio:js.index("\n}\n", inicio)]
    for campo in ("p.nombre", "resumen", "completa", "p.categoria", "whatsapp"):  # la descripción, en dos partes (RF-35)
        assert f"escaparHTML({campo})" in funcion
    # La foto pasa por htmlFoto (RF-16 CA2), que escapa la URL y el texto alternativo. Desde RF-18,
    # renderDetalle la pide a fotoDetalleHTML, que elige la foto de la galería.
    assert "fotoDetalleHTML()" in funcion
    inicio = js.index("function fotoDetalleHTML")
    galeria = js[inicio:js.index("\n}\n", inicio)]
    assert "return htmlFoto(foto ? { ...p, imagen_url: foto.url } : p);" in galeria
    comun = client.get("/static/js/comun.js").text.replace("\r\n", "\n")  # compartida con /admin
    inicio = comun.index("function htmlFoto")
    foto = comun[inicio:comun.index("\n}\n", inicio)]
    assert "escaparHTML(p.imagen_url)" in foto and "escaparHTML(alt)" in foto


# RF-18 CA5 · Galería en el detalle


def test_rf18_detalle_devuelve_la_galeria_en_orden(client):
    producto = client.get("/api/productos").json()[0]
    archivos = []
    for color in ((200, 0, 0), (0, 200, 0)):
        salida = io.BytesIO()
        Image.new("RGB", (300, 200), color).save(salida, "JPEG")
        archivos.append(("archivos", ("f.jpg", salida.getvalue(), "image/jpeg")))
    subidas = client.post(f"/api/productos/{producto['id']}/imagenes", files=archivos, headers=ADMIN).json()["imagenes"]

    detalle = client.get(f"/api/productos/{producto['id']}").json()

    assert detalle["imagenes"] == subidas
    assert detalle["imagen_url"] == subidas[0]["url"]
    assert meta(client.get(f"/producto/{producto['id']}").text, "og:image").endswith(subidas[0]["url"])


def test_rf18_galeria_en_el_detalle(client):
    js = client.get("/static/js/tienda.js").text.replace("\r\n", "\n")
    app_css = client.get("/static/css/app.css").text

    def funcion(nombre: str) -> str:
        inicio = js.index(f"function {nombre}")
        return js[inicio:js.index("\n}\n", inicio)]

    # Flechas e indicador solo con 2 o más fotos.
    controles = funcion("htmlControlesGaleria")
    assert "if (total < 2) return" in controles
    assert 'aria-label="Foto anterior"' in controles and 'aria-label="Foto siguiente"' in controles
    assert "${indiceFoto + 1} / ${total}" in controles
    assert "htmlControlesGaleria()" in funcion("renderDetalle")
    # Navegación cíclica, repintando solo la foto.
    mover = funcion("moverGaleria")
    assert "indiceFoto = (indiceFoto + paso + total) % total" in mover
    assert "fundirFoto(fotoDetalleHTML())" in mover and "renderDetalle" not in mover
    # Teclado: ArrowLeft/ArrowRight con el detalle abierto, salvo escribiendo o con el carrito abierto.
    assert "{ ArrowLeft: -1, ArrowRight: 1 }[e.key]" in js
    assert "if (!detalleAbierto() || carritoAbierto || escribiendo || fotosDetalle().length < 2) return;" in js
    # Clic en las flechas, vuelta a la primera foto al abrir otro producto y precarga contra el parpadeo.
    assert 'e.target.closest("[data-galeria]")' in js
    abrir = funcion("abrirDetalle")
    assert "indiceFoto = 0" in abrir and "precargarFotos(producto)" in abrir
    # Una respuesta que llega tarde no repinta el detalle ni devuelve la galería a la primera foto.
    # Desde RF-30 la ficha se abre con los datos de la tarjeta: la respuesta, si no es vieja, solo pone
    # al día lo que cambió y conserva la foto visible.
    despues = abrir[abrir.index("await api("):]
    descarte = despues.rindex("if (peticion !== peticionDetalle) return;")
    assert descarte < despues.index("actualizarDetalle(producto)") < despues.index("indiceFoto = 0")
    actualizar = funcion("actualizarDetalle")
    assert "findIndex((f) => f.url === urlVisible)" in actualizar and "indiceFoto = 0" not in actualizar
    assert "peticionDetalle++" in funcion("ocultarDetalle")
    assert ".galeria-flecha" in app_css and ".galeria-indicador" in app_css


# RF-18 CA6 · Transición entre fotos


def test_rf18_transicion_espera_la_foto_y_descarta_cambios_viejos(client):
    js = client.get("/static/js/tienda.js").text.replace("\r\n", "\n")

    def funcion(nombre: str) -> str:
        inicio = js.index(f"function {nombre}")
        return js[inicio:js.index("\n}\n", inicio)]

    assert '<div class="foto-capa">${fotoDetalleHTML()}</div>' in funcion("renderDetalle")
    fundir = funcion("fundirFoto")
    assert "const cambio = ++cambioFoto;" in fundir
    # Con clics seguidos conserva la capa que más se ve (sin parpadeo) y quita las demás.
    assert "[...marco.children].sort((a, b) => opacidad(b) - opacidad(a))" in fundir
    assert "for (const capa of sobrantes) capa.remove();" in fundir
    assert 'anterior.classList.remove("foto-saliente")' in fundir
    # Primero decodifica (o falla), luego descarta si quedó viejo y solo entonces hace el cambio.
    decodificar = fundir.index('await entrante.querySelector("img")?.decode().catch(() => {});')
    descartar = fundir.index("if (cambio !== cambioFoto || !entrante.isConnected) return;")
    mostrar = fundir.index('entrante.classList.remove("foto-entrante")')
    assert decodificar < descartar < mostrar
    # La anterior se retira al acabar su transición, o enseguida si no hay (sin esperar a transitionend).
    # Un cambio superado no la quita: la puede estar usando el siguiente.
    assert "anterior.getAnimations()" in fundir
    assert "if (cambio === cambioFoto) anterior.remove();" in fundir
    assert "transitionend" not in js
