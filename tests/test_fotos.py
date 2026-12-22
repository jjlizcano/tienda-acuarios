"""RF-12 · Foto de producto subida desde /admin, convertida a WebP. RF-17 · También AVIF. RF-18 · Galería."""

import io
import re

from PIL import ExifTags, Image

from app.config import MEDIA_DIR

ADMIN = {"X-Admin-Token": "token-de-prueba"}  # el token ficticio de conftest.py (RF-5 CA2)

TOKEN = "token-de-prueba"
DIR_FOTOS = MEDIA_DIR / "productos"


def imagen(formato: str = "JPEG", tamano=(3000, 2000), modo: str = "RGB", color=(10, 120, 200), **opciones) -> bytes:
    salida = io.BytesIO()
    Image.new(modo, tamano, color).save(salida, formato, **opciones)
    return salida.getvalue()


def un_producto(client) -> dict:
    return client.get("/api/productos").json()[0]


def subir(client, producto_id: int, datos: bytes, nombre: str = "foto.jpg", tipo: str = "image/jpeg", **kwargs):
    kwargs.setdefault("headers", ADMIN)
    return client.post(
        f"/api/productos/{producto_id}/imagen", files={"archivo": (nombre, datos, tipo)}, **kwargs
    )


def abrir_guardada(imagen_url: str) -> Image.Image:
    ruta = DIR_FOTOS / imagen_url.removeprefix("/media/productos/")
    assert ruta.is_file()
    return Image.open(ruta)


def fotos_guardadas() -> set[str]:
    return {p.name for p in DIR_FOTOS.iterdir()}


# CA1, CA2 y CA10


def test_subir_jpg_lo_guarda_como_webp_y_lo_vincula(client):
    producto = un_producto(client)

    resp = subir(client, producto["id"], imagen())

    assert resp.status_code == 200
    url = resp.json()["imagen_url"]
    assert re.fullmatch(r"/media/productos/[^/]+\.webp", url)
    with abrir_guardada(url) as guardada:
        assert guardada.format == "WEBP"
        assert guardada.size == (1200, 800)  # lado mayor a 1200 px, misma proporción

    servida = client.get(url)
    assert servida.status_code == 200
    assert servida.headers["content-type"] == "image/webp"
    # La tienda recibe la nueva URL en el catálogo.
    assert any(p["imagen_url"] == url for p in client.get("/api/productos").json())


def test_acepta_png_y_webp(client):
    producto = un_producto(client)
    assert subir(client, producto["id"], imagen("PNG", (500, 500)), "a.png", "image/png").status_code == 200
    assert subir(client, producto["id"], imagen("WEBP", (500, 500)), "a.webp", "image/webp").status_code == 200


def test_reduce_fotos_verticales_y_no_agranda_las_pequenas(client):
    uno, otro = client.get("/api/productos").json()[:2]  # cada subida reemplaza la foto anterior

    vertical = subir(client, uno["id"], imagen(tamano=(1000, 3000))).json()["imagen_url"]
    pequena = subir(client, otro["id"], imagen("PNG", (400, 300)), "p.png", "image/png").json()["imagen_url"]

    with abrir_guardada(vertical) as img:
        assert img.size == (400, 1200)
    with abrir_guardada(pequena) as img:
        assert img.size == (400, 300)


# CA3


def test_respeta_la_orientacion_exif_y_quita_los_metadatos(client):
    exif = Image.Exif()
    exif[ExifTags.Base.Orientation] = 6  # foto de celular girada 90°
    exif[ExifTags.Base.Make] = "CamaraDePrueba"
    gps = exif.get_ifd(ExifTags.IFD.GPSInfo)
    gps[ExifTags.GPS.GPSLatitudeRef] = "N"
    gps[ExifTags.GPS.GPSLatitude] = (4.0, 36.0, 0.0)
    original = imagen(tamano=(600, 400), exif=exif)
    with Image.open(io.BytesIO(original)) as img:
        assert img.getexif().get_ifd(ExifTags.IFD.GPSInfo)  # la entrada sí trae GPS

    url = subir(client, un_producto(client)["id"], original).json()["imagen_url"]

    with abrir_guardada(url) as guardada:
        assert guardada.size == (400, 600)  # quedó vertical
        assert "exif" not in guardada.info
        assert len(guardada.getexif()) == 0


# CA4


def test_png_transparente_conserva_la_transparencia(client):
    img = Image.new("RGBA", (200, 100), (0, 0, 0, 0))
    img.paste((255, 0, 0, 255), (100, 0, 200, 100))
    salida = io.BytesIO()
    img.save(salida, "PNG")

    url = subir(client, un_producto(client)["id"], salida.getvalue(), "t.png", "image/png").json()["imagen_url"]

    with abrir_guardada(url) as guardada:
        assert guardada.mode == "RGBA"
        assert guardada.getpixel((10, 50))[3] == 0
        assert guardada.getpixel((190, 50))[3] == 255


# CA5


def test_archivo_que_no_es_imagen_da_422_y_no_guarda_nada(client):
    producto = un_producto(client)
    antes = fotos_guardadas()

    resp = subir(client, producto["id"], b"esto no es una imagen", "foto.jpg", "image/jpeg")

    assert resp.status_code == 422
    assert "no es una imagen" in resp.json()["detail"]
    assert fotos_guardadas() == antes
    assert un_producto(client)["imagen_url"] == producto["imagen_url"]


def test_formatos_no_admitidos_dan_422_aunque_digan_ser_jpg(client):
    producto = un_producto(client)
    antes = fotos_guardadas()
    for formato in ("GIF", "BMP"):
        resp = subir(client, producto["id"], imagen(formato, (50, 50)), "foto.jpg", "image/jpeg")
        assert resp.status_code == 422
        assert "Formato no admitido" in resp.json()["detail"]
    assert fotos_guardadas() == antes


# CA6


def test_archivo_de_mas_de_8_mb_da_413(client):
    resp = subir(client, un_producto(client)["id"], b"\xff" * (8 * 1024 * 1024 + 1))
    assert resp.status_code == 413


def test_imagen_de_demasiados_pixeles_da_422(client):
    bomba = imagen("PNG", (8000, 6000), modo="1", color=1)  # 48 MP, pocos KB
    assert len(bomba) < 8 * 1024 * 1024

    resp = subir(client, un_producto(client)["id"], bomba, "b.png", "image/png")

    assert resp.status_code == 422
    assert "megapíxeles" in resp.json()["detail"]


# CA7


def test_el_servidor_genera_el_nombre_y_borra_la_foto_anterior(client):
    producto = un_producto(client)

    primera = subir(client, producto["id"], imagen(), "../../malicioso.jpg").json()["imagen_url"]
    nombre = primera.removeprefix("/media/productos/")
    assert re.fullmatch(rf"{producto['id']}-[0-9a-f]{{16}}\.webp", nombre)
    assert (DIR_FOTOS / nombre).is_file()

    segunda = subir(client, producto["id"], imagen()).json()["imagen_url"]

    assert segunda != primera
    assert not (DIR_FOTOS / nombre).exists()
    assert (DIR_FOTOS / segunda.removeprefix("/media/productos/")).is_file()


def test_no_borra_archivos_fuera_de_la_carpeta_de_fotos(client):
    producto = un_producto(client)
    ajeno = MEDIA_DIR / "ajeno.txt"
    ajeno.write_text("no tocar")
    client.patch(f"/api/productos/{producto['id']}", json={"imagen_url": "/media/productos/../ajeno.txt"}, headers=ADMIN)

    assert subir(client, producto["id"], imagen()).status_code == 200

    assert ajeno.read_text() == "no tocar"


def test_reemplazar_un_placeholder_no_falla(client):
    producto = un_producto(client)
    assert producto["imagen_url"].startswith("https://")
    assert subir(client, producto["id"], imagen()).status_code == 200


# CA8


def test_subir_foto_a_producto_inexistente_da_404(client):
    assert subir(client, 999_999, imagen()).status_code == 404


def test_subir_foto_exige_token_si_esta_configurado(client, monkeypatch):
    monkeypatch.setattr("app.main.ADMIN_TOKEN", TOKEN)
    producto = un_producto(client)

    assert subir(client, producto["id"], imagen(), headers={}).status_code == 401  # sin cabecera
    assert subir(client, producto["id"], imagen(), headers={"X-Admin-Token": "otro"}).status_code == 401
    assert subir(client, producto["id"], imagen(), headers={"X-Admin-Token": TOKEN}).status_code == 200


# CA9


def test_interfaz_admin_para_fotos(client):
    admin_html = client.get("/admin").text
    admin_js = client.get("/static/js/admin.js").text.replace("\r\n", "\n")
    comun_js = client.get("/static/js/comun.js").text

    assert 'name="foto" type="file" accept="image/jpeg,image/png,image/webp,image/avif"' in admin_html  # RF-17 CA5
    assert "Foto (JPG, PNG, WebP o AVIF, máx. 8 MB; se convierte a WebP)" in admin_html
    assert "capture" not in admin_html and "capture" not in admin_js
    # Desde RF-18 el selector de cada producto está en su diálogo de fotos y sube a la galería.
    assert 'data-foto accept="image/jpeg,image/png,image/webp,image/avif" multiple' in admin_js
    assert "/imagenes`" in admin_js and 'datos.append("archivos"' in admin_js
    assert "instanceof FormData" in comun_js  # no fuerza Content-Type JSON en la subida

    # Al crear: primero el producto y después las fotos; si fallan, se avisa sin perder el producto.
    inicio = admin_js.index('$("form-nuevo").addEventListener')
    manejador = admin_js[inicio:admin_js.index("\n});\n", inicio)]
    assert manejador.index('"/api/productos"') < manejador.index("subirFotos(p.id")
    assert "las fotos no se subieron" in manejador


# RF-17 · AVIF entra como un formato más (mismas reglas que JPG, PNG y WebP)


def avif(img: Image.Image, **opciones) -> bytes:
    salida = io.BytesIO()
    img.save(salida, "AVIF", speed=10, **opciones)  # speed=10: codificación rápida para los tests
    return salida.getvalue()


def test_rf17_subir_avif_lo_guarda_como_webp_reducido(client):
    producto = un_producto(client)
    original = avif(Image.new("RGB", (3000, 2000), (10, 120, 200)))
    with Image.open(io.BytesIO(original)) as img:
        assert img.format == "AVIF"  # la entrada es AVIF de verdad

    resp = subir(client, producto["id"], original, "foto.avif", "image/avif")

    assert resp.status_code == 200
    url = resp.json()["imagen_url"]
    assert re.fullmatch(r"/media/productos/[^/]+\.webp", url)
    with abrir_guardada(url) as guardada:
        assert guardada.format == "WEBP"
        assert guardada.size == (1200, 800)
    assert client.get(url).headers["content-type"] == "image/webp"


def test_rf17_avif_pequeno_no_se_agranda(client):
    url = subir(client, un_producto(client)["id"], avif(Image.new("RGB", (400, 300))), "p.avif", "image/avif").json()["imagen_url"]
    with abrir_guardada(url) as guardada:
        assert guardada.size == (400, 300)


def test_rf17_avif_con_orientacion_exif_y_transparencia(client):
    uno, otro = client.get("/api/productos").json()[:2]
    exif = Image.Exif()
    exif[ExifTags.Base.Orientation] = 6
    exif[ExifTags.Base.Make] = "CamaraDePrueba"
    girada = subir(client, uno["id"], avif(Image.new("RGB", (600, 400)), exif=exif), "g.avif", "image/avif").json()["imagen_url"]

    transparente = Image.new("RGBA", (200, 100), (0, 0, 0, 0))
    transparente.paste((255, 0, 0, 255), (100, 0, 200, 100))
    con_alfa = subir(client, otro["id"], avif(transparente), "t.avif", "image/avif").json()["imagen_url"]

    with abrir_guardada(girada) as guardada:
        assert guardada.size == (400, 600)  # se aplicó la orientación
        assert "exif" not in guardada.info and len(guardada.getexif()) == 0
    with abrir_guardada(con_alfa) as guardada:
        assert guardada.mode == "RGBA"
        assert guardada.getpixel((10, 50))[3] == 0
        assert guardada.getpixel((190, 50))[3] == 255


def test_rf17_avif_se_detecta_por_contenido_aunque_diga_ser_jpg(client):
    resp = subir(client, un_producto(client)["id"], avif(Image.new("RGB", (300, 200))), "foto.jpg", "image/jpeg")
    assert resp.status_code == 200
    with abrir_guardada(resp.json()["imagen_url"]) as guardada:
        assert guardada.format == "WEBP"


def test_rf17_formatos_no_admitidos_siguen_dando_422_con_el_mensaje_nuevo(client):
    producto = un_producto(client)
    antes = fotos_guardadas()

    for formato in ("GIF", "BMP"):
        resp = subir(client, producto["id"], imagen(formato, (50, 50)), "foto.jpg", "image/jpeg")
        assert resp.status_code == 422
        assert resp.json()["detail"] == "Formato no admitido: usa una imagen JPG, PNG, WebP o AVIF"
    # HEIC (cabecera ISO-BMFF con marca heic): Pillow no lo abre, así que también es 422.
    heic = b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic" + b"\x00" * 64
    assert subir(client, producto["id"], heic, "foto.heic", "image/heic").status_code == 422

    assert fotos_guardadas() == antes
    assert un_producto(client)["imagen_url"] == producto["imagen_url"]


def test_rf17_avif_de_demasiados_pixeles_da_422(client):
    bomba = avif(Image.new("L", (8000, 6000), 255))  # 48 MP en menos de 1 KB
    assert len(bomba) < 8 * 1024 * 1024

    resp = subir(client, un_producto(client)["id"], bomba, "b.avif", "image/avif")

    assert resp.status_code == 422
    assert "megapíxeles" in resp.json()["detail"]


# RF-18 · Varias fotos por producto (CA3 y CA4)


def subir_varias(client, producto_id: int, archivos: list[tuple[str, bytes, str]], **kwargs):
    kwargs.setdefault("headers", ADMIN)
    return client.post(
        f"/api/productos/{producto_id}/imagenes",
        files=[("archivos", archivo) for archivo in archivos],
        **kwargs,
    )


def jpg(nombre: str = "foto.jpg", **opciones) -> tuple[str, bytes, str]:
    return (nombre, imagen(tamano=(300, 200), **opciones), "image/jpeg")


def test_rf18_subir_varias_las_anade_en_orden_y_la_primera_es_la_principal(client):
    producto = un_producto(client)
    assert producto["imagenes"] == []  # los productos sembrados no tienen fotos propias

    resp = subir_varias(client, producto["id"], [jpg("a.jpg"), jpg("b.png"), jpg("c.jpg")])

    assert resp.status_code == 200
    imagenes = resp.json()["imagenes"]
    assert len(imagenes) == 3
    assert resp.json()["imagen_url"] == imagenes[0]["url"]
    for foto in imagenes:
        with abrir_guardada(foto["url"]) as guardada:
            assert guardada.format == "WEBP"

    # Una segunda subida se añade al final; la principal no cambia.
    mas = subir_varias(client, producto["id"], [jpg("d.jpg")]).json()
    assert [f["id"] for f in mas["imagenes"][:3]] == [f["id"] for f in imagenes]
    assert len(mas["imagenes"]) == 4 and mas["imagen_url"] == imagenes[0]["url"]
    # El catálogo y el detalle público devuelven la galería en orden.
    assert client.get(f"/api/productos/{producto['id']}").json()["imagenes"] == mas["imagenes"]


def test_rf18_maximo_10_fotos_por_producto(client):
    producto = un_producto(client)
    assert subir_varias(client, producto["id"], [jpg() for _ in range(8)]).status_code == 200
    antes = fotos_guardadas()

    resp = subir_varias(client, producto["id"], [jpg() for _ in range(3)])

    assert resp.status_code == 422
    assert "10 fotos" in resp.json()["detail"]
    assert fotos_guardadas() == antes
    assert len(un_producto(client)["imagenes"]) == 8
    assert subir_varias(client, producto["id"], [jpg(), jpg()]).status_code == 200  # justo 10


def test_rf18_un_archivo_invalido_no_guarda_ninguno(client):
    producto = un_producto(client)
    antes = fotos_guardadas()

    resp = subir_varias(client, producto["id"], [jpg("buena.jpg"), ("texto.jpg", b"no soy una imagen", "image/jpeg")])

    assert resp.status_code == 422
    assert resp.json()["detail"].startswith("texto.jpg: ")  # el mensaje nombra el archivo
    assert fotos_guardadas() == antes
    assert un_producto(client)["imagenes"] == []


def test_rf18_un_archivo_de_mas_de_8_mb_no_guarda_ninguno(client):
    producto = un_producto(client)
    antes = fotos_guardadas()
    enorme = ("enorme.jpg", b"\xff" * (8 * 1024 * 1024 + 1), "image/jpeg")

    resp = subir_varias(client, producto["id"], [jpg("buena.jpg"), enorme])

    assert resp.status_code == 413
    assert "enorme.jpg" in resp.json()["detail"]
    assert fotos_guardadas() == antes
    assert un_producto(client)["imagenes"] == []


def test_rf18_eliminar_la_principal_pasa_a_la_siguiente(client):
    producto = un_producto(client)
    primera, segunda = subir_varias(client, producto["id"], [jpg(), jpg()]).json()["imagenes"]

    resp = client.delete(f"/api/productos/{producto['id']}/imagenes/{primera['id']}", headers=ADMIN)

    assert resp.status_code == 204
    actual = un_producto(client)
    assert actual["imagenes"] == [segunda]
    assert actual["imagen_url"] == segunda["url"]
    assert not (DIR_FOTOS / primera["url"].removeprefix("/media/productos/")).exists()
    pagina = client.get(f"/producto/{producto['id']}").text
    assert f'{segunda["url"]}">' in pagina  # og:image sigue a la nueva principal


def test_rf18_eliminar_la_ultima_vuelve_al_placeholder(client):
    producto = un_producto(client)
    (foto,) = subir_varias(client, producto["id"], [jpg()]).json()["imagenes"]

    assert client.delete(f"/api/productos/{producto['id']}/imagenes/{foto['id']}", headers=ADMIN).status_code == 204

    actual = un_producto(client)
    assert actual["imagenes"] == []
    assert actual["imagen_url"].startswith("https://placehold.co/")
    assert 'property="og:image"' not in client.get(f"/producto/{producto['id']}").text


def test_rf18_foto_de_otro_producto_o_inexistente_da_404(client):
    uno, otro = client.get("/api/productos").json()[:2]
    (foto,) = subir_varias(client, uno["id"], [jpg()]).json()["imagenes"]

    assert client.delete(f"/api/productos/{otro['id']}/imagenes/{foto['id']}", headers=ADMIN).status_code == 404
    assert client.delete(f"/api/productos/{uno['id']}/imagenes/999999", headers=ADMIN).status_code == 404
    assert client.delete(f"/api/productos/999999/imagenes/{foto['id']}", headers=ADMIN).status_code == 404
    assert subir_varias(client, 999_999, [jpg()]).status_code == 404
    assert len(un_producto(client)["imagenes"]) == 1  # no se borró nada


def test_rf18_galeria_exige_token_si_esta_configurado(client, monkeypatch):
    producto = un_producto(client)
    (foto,) = subir_varias(client, producto["id"], [jpg()]).json()["imagenes"]
    monkeypatch.setattr("app.main.ADMIN_TOKEN", TOKEN)
    ruta_foto = f"/api/productos/{producto['id']}/imagenes/{foto['id']}"

    assert subir_varias(client, producto["id"], [jpg()], headers={}).status_code == 401  # sin cabecera
    assert subir_varias(client, producto["id"], [jpg()], headers={"X-Admin-Token": "otro"}).status_code == 401
    assert client.delete(ruta_foto).status_code == 401
    # RF-19: reordenar también es de admin.
    ruta_orden = f"/api/productos/{producto['id']}/imagenes/orden"
    assert client.put(ruta_orden, json={"imagen_ids": [foto["id"]]}).status_code == 401
    assert client.put(ruta_orden, json={"imagen_ids": [foto["id"]]}, headers={"X-Admin-Token": "otro"}).status_code == 401
    assert client.put(ruta_orden, json={"imagen_ids": [foto["id"]]}, headers={"X-Admin-Token": TOKEN}).status_code == 200
    assert subir_varias(client, producto["id"], [jpg()], headers={"X-Admin-Token": TOKEN}).status_code == 200
    assert client.delete(ruta_foto, headers={"X-Admin-Token": TOKEN}).status_code == 204


def test_rf18_reemplazar_por_imagen_conserva_las_demas_fotos(client):
    producto = un_producto(client)
    primera, segunda = subir_varias(client, producto["id"], [jpg(), jpg()]).json()["imagenes"]

    nueva = subir(client, producto["id"], imagen()).json()

    assert nueva["imagenes"][1] == segunda
    assert nueva["imagenes"][0]["url"] == nueva["imagen_url"] != primera["url"]
    assert not (DIR_FOTOS / primera["url"].removeprefix("/media/productos/")).exists()


def test_rf18_patch_imagen_url_borra_el_archivo_de_la_principal_anterior(client):
    # Cambio de comportamiento de RF-18 CA3 (a): antes, PATCH imagen_url nunca borraba archivos.
    producto = un_producto(client)
    primera, segunda = subir_varias(client, producto["id"], [jpg(), jpg()]).json()["imagenes"]
    externa = "https://cdn.example.com/fotos/lampara.webp"

    actual = client.patch(f"/api/productos/{producto['id']}", json={"imagen_url": externa}, headers=ADMIN).json()

    assert actual["imagen_url"] == externa
    assert [f["url"] for f in actual["imagenes"]] == [externa, segunda["url"]]
    assert not (DIR_FOTOS / primera["url"].removeprefix("/media/productos/")).exists()
    assert (DIR_FOTOS / segunda["url"].removeprefix("/media/productos/")).is_file()


def test_rf18_patch_con_placeholder_quita_la_principal(client):
    # Cambio de comportamiento de RF-18 CA3 (b): un placeholder quita la fila de la foto principal.
    producto = un_producto(client)
    primera, segunda = subir_varias(client, producto["id"], [jpg(), jpg()]).json()["imagenes"]
    ruta = f"/api/productos/{producto['id']}"

    actual = client.patch(ruta, json={"imagen_url": "https://placehold.co/600x400"}, headers=ADMIN).json()
    assert actual["imagenes"] == [segunda] and actual["imagen_url"] == segunda["url"]
    assert not (DIR_FOTOS / primera["url"].removeprefix("/media/productos/")).exists()

    # Sin fotos, imagen_url guarda el placeholder enviado.
    actual = client.patch(ruta, json={"imagen_url": "https://placehold.co/1x1"}, headers=ADMIN).json()
    assert actual["imagenes"] == [] and actual["imagen_url"] == "https://placehold.co/1x1"


def test_rf18_crear_producto_con_url_la_registra_como_principal(client):
    categoria = client.get("/api/categorias").json()[0]["id"]
    base = {"categoria_id": categoria, "descripcion": "x", "precio": 1000, "stock": 1}

    con_url = client.post(
        "/api/productos", json={**base, "nombre": "Con foto", "imagen_url": "https://cdn.example.com/a.webp"},
        headers=ADMIN,
    ).json()
    sin_url = client.post("/api/productos", json={**base, "nombre": "Sin foto"}, headers=ADMIN).json()

    assert [f["url"] for f in con_url["imagenes"]] == ["https://cdn.example.com/a.webp"]
    assert sin_url["imagenes"] == [] and sin_url["imagen_url"].startswith("https://placehold.co/")


def test_rf18_interfaz_admin_para_la_galeria(client):
    admin_html = client.get("/admin").text
    admin_js = client.get("/static/js/admin.js").text.replace("\r\n", "\n")

    # Crear: varias fotos a la vez.
    assert 'name="foto" type="file" accept="image/jpeg,image/png,image/webp,image/avif" multiple' in admin_html
    # La foto de cada fila abre el diálogo de edición "Editar <nombre>" (RF-22), con un lápiz al pasar o enfocar.
    assert '<dialog id="dialogo-fotos"' in admin_html
    assert "data-fotos" in admin_js and "showModal()" in admin_js
    assert '$("dialogo-fotos-titulo").textContent = `Editar ${p.nombre}`' in admin_js
    miniatura = funcion_js(admin_js, "htmlBotonFotos")
    assert 'aria-label="Editar ${escaparHTML(p.nombre)} y sus fotos' in miniatura
    assert "group-hover:opacity-100 group-focus-visible:opacity-100" in miniatura and "${SVG_LAPIZ}" in miniatura
    # Las fotos del diálogo pasan por htmlFoto (placeholder y escape de la URL), nunca por <img>.
    assert "htmlFoto({ ...p, imagen_url: f.url }" in admin_js and "<img" not in admin_js
    # Eliminar una foto pide confirmación antes de llamar a la API.
    inicio = admin_js.index("async function eliminarFoto")
    funcion = admin_js[inicio:admin_js.index("\n}\n", inicio)]
    assert funcion.index("confirm(") < funcion.index('method: "DELETE"')
    assert "/imagenes/${boton.dataset.eliminarFoto}" in funcion


# RF-19 · Reordenar las fotos arrastrándolas


def reordenar(client, producto_id: int, imagen_ids: list[int], **kwargs):
    kwargs.setdefault("headers", ADMIN)
    return client.put(f"/api/productos/{producto_id}/imagenes/orden", json={"imagen_ids": imagen_ids}, **kwargs)


def test_rf19_reordenar_cambia_el_orden_y_la_principal(client):
    producto = un_producto(client)
    a, b, c = subir_varias(client, producto["id"], [jpg(), jpg(), jpg()]).json()["imagenes"]

    resp = reordenar(client, producto["id"], [c["id"], a["id"], b["id"]])

    assert resp.status_code == 200
    assert resp.json()["imagenes"] == [c, a, b]
    # Un GET aparte: el orden quedó guardado (no se perdió al sincronizar la principal).
    guardado = client.get(f"/api/productos/{producto['id']}").json()
    assert guardado["imagenes"] == [c, a, b]
    assert guardado["imagen_url"] == c["url"]
    assert next(p for p in client.get("/api/productos").json() if p["id"] == producto["id"])["imagen_url"] == c["url"]

    # Mandar el mismo orden no cambia nada.
    assert reordenar(client, producto["id"], [c["id"], a["id"], b["id"]]).json()["imagenes"] == [c, a, b]


def test_rf19_og_image_usa_la_nueva_principal(client):
    producto = un_producto(client)
    a, b = subir_varias(client, producto["id"], [jpg(), jpg()]).json()["imagenes"]

    reordenar(client, producto["id"], [b["id"], a["id"]])

    pagina = client.get(f"/producto/{producto['id']}").text
    og_image = re.search(r'<meta property="og:image" content="([^"]+)">', pagina).group(1)
    assert og_image.endswith(b["url"])


def test_rf19_reordenar_no_toca_archivos(client):
    producto = un_producto(client)
    a, b = subir_varias(client, producto["id"], [jpg(), jpg()]).json()["imagenes"]
    antes = fotos_guardadas()

    reordenar(client, producto["id"], [b["id"], a["id"]])

    assert fotos_guardadas() == antes


def test_rf19_orden_invalido_da_422_sin_cambiar_nada(client):
    uno, otro = client.get("/api/productos").json()[:2]
    a, b, c = subir_varias(client, uno["id"], [jpg(), jpg(), jpg()]).json()["imagenes"]
    (ajena,) = subir_varias(client, otro["id"], [jpg()]).json()["imagenes"]

    invalidos = [
        [a["id"], a["id"], b["id"]],  # repetido (y falta c)
        [a["id"], b["id"], c["id"], a["id"]],  # repetido con todas
        [a["id"], b["id"]],  # falta una
        [a["id"], b["id"], c["id"], 999_999],  # desconocida
        [a["id"], b["id"], ajena["id"]],  # de otro producto
        [],
    ]
    for ids in invalidos:
        resp = reordenar(client, uno["id"], ids)
        assert resp.status_code == 422, ids
        assert resp.json()["detail"] == "El orden debe incluir cada foto del producto una sola vez"
    assert reordenar(client, uno["id"], ["x"]).status_code == 422  # ni siquiera son ids

    assert client.get(f"/api/productos/{uno['id']}").json()["imagenes"] == [a, b, c]
    assert client.get(f"/api/productos/{otro['id']}").json()["imagenes"] == [ajena]


def test_rf19_producto_inexistente_da_404_y_sin_fotos_acepta_lista_vacia(client):
    assert reordenar(client, 999_999, []).status_code == 404

    producto = un_producto(client)  # los sembrados no tienen fotos propias
    resp = reordenar(client, producto["id"], [])
    assert resp.status_code == 200
    assert resp.json()["imagenes"] == [] and resp.json()["imagen_url"] == producto["imagen_url"]


def test_rf19_reordenar_un_producto_inactivo(client):
    producto = un_producto(client)
    a, b = subir_varias(client, producto["id"], [jpg(), jpg()]).json()["imagenes"]
    client.delete(f"/api/productos/{producto['id']}", headers=ADMIN)

    assert reordenar(client, producto["id"], [b["id"], a["id"]]).json()["imagen_url"] == b["url"]


def funcion_js(js: str, nombre: str) -> str:
    inicio = js.index(f"function {nombre}")
    return js[inicio:js.index("\n}\n", inicio)]


def test_rf19_interfaz_para_reordenar_en_el_dialogo(client):
    admin_html = client.get("/admin").text.replace("\r\n", "\n")
    admin_js = client.get("/static/js/admin.js").text.replace("\r\n", "\n")
    comun_js = client.get("/static/js/comun.js").text

    # Un único componente para el diálogo y el formulario.
    assert admin_js.count("function hacerOrdenable") == 1
    assert 'hacerOrdenable($("dialogo-fotos"), moverFotoDelDialogo)' in admin_js
    assert 'hacerOrdenable($("vista-previa-fotos")' in admin_js
    # CA4: Pointer Events desde el asa, nunca la API nativa de drag and drop.
    ordenable = funcion_js(admin_js, "hacerOrdenable")
    assert '"pointerdown"' in ordenable and 'closest("[data-asa]")' in ordenable
    # El arrastre se sigue en window, aunque el puntero salga de la lista.
    for evento in ("pointermove", "pointerup", "pointercancel"):
        assert f'window.addEventListener("{evento}"' in admin_js
    assert "draggable" not in admin_js and "dragstart" not in admin_js
    # La zona que se desplaza es el cuerpo del diálogo (RF-22): contiene el formulario y la galería.
    assert admin_html.index("data-desplazable") < admin_html.index('<div id="dialogo-fotos-contenido"></div>')
    assert "scrollBy" in funcion_js(admin_js, "autodesplazar")
    # Escape cancela el arrastre (sin cerrar el diálogo).
    assert 'e.key !== "Escape"' in admin_js and "terminarArrastre(false)" in admin_js
    assert '$("dialogo-fotos").addEventListener("cancel"' in admin_js
    # CA5: botones accesibles, desactivados en los extremos, foco retenido y anuncio aria-live.
    item = funcion_js(admin_js, "htmlItemOrdenable")
    assert 'aria-label="Mover la foto ${i + 1} antes" ${i === 0 ? "disabled" : ""}' in item
    assert 'aria-label="Mover la foto ${i + 1} después" ${i === total - 1 ? "disabled" : ""}' in item
    assert 'i === 0 ? "Principal" : `Foto ${i + 1}`' in funcion_js(admin_js, "etiquetaPosicion")
    assert ".focus()" in ordenable
    assert "Foto movida a la posición ${hasta + 1} de ${total}" in ordenable
    dialogo = admin_html[admin_html.index('<dialog id="dialogo-fotos"'):admin_html.index("</dialog>")]
    assert 'data-anuncio-orden class="sr-only" aria-live="polite"' in dialogo
    # El aviso no está dentro del contenido que se repinta.
    assert dialogo.index("data-anuncio-orden") > dialogo.index('<div id="dialogo-fotos-contenido"></div>')
    # CA6: guardado automático y optimista, un PUT a la vez, deshacer si falla y recargar con 422.
    mover = funcion_js(admin_js, "moverFotoDelDialogo")
    assert mover.index("renderDialogoFotos()") < mover.index("guardarOrdenes()")
    assert "if (!guardandoOrden)" in mover
    guardar = funcion_js(admin_js, "guardarOrdenes")
    assert "while (ordenesPendientes.size)" in guardar
    assert "/imagenes/orden`" in guardar and 'method: "PUT"' in guardar
    assert "actualizarMiniaturaFila(p)" in guardar and "renderInventario" not in guardar
    assert "ordenesConfirmados.get(id)" in guardar and '"error"' in guardar
    # Cada PUT correcto pasa a ser el punto al que volver, también con otro orden en cola: si el siguiente
    # falla, se vuelve a lo que tiene el servidor (orden y foto principal), en el diálogo y en la fila.
    confirmar = "ordenesConfirmados.set(id, { imagenes: actualizado.imagenes, imagen_url: actualizado.imagen_url })"
    assert guardar.index(confirmar) < guardar.index("if (ordenesPendientes.has(id)) continue;")
    fallo = guardar[guardar.index("} catch (err) {"):]
    assert "Object.assign(p, ordenesConfirmados.get(id)" in fallo
    assert "actualizarMiniaturaFila(p)" in fallo and "renderDialogoFotos()" in fallo
    assert "err.status === 422) await recargarFotos(id)" in guardar
    assert "error.status = resp.status" in comun_js
    # La fila solo cambia su miniatura.
    assert "boton.outerHTML = htmlBotonFotos(p)" in funcion_js(admin_js, "actualizarMiniaturaFila")
    # Subir o eliminar espera al orden pendiente, para no pisarlo al recargar.
    assert "await guardadoDeOrden" in funcion_js(admin_js, "eliminarFoto")


def test_rf19_un_422_al_reordenar_relee_solo_ese_producto(client):
    admin_js = client.get("/static/js/admin.js").text.replace("\r\n", "\n")

    # Recargar todo repintaría la tabla y borraría lo escrito sin guardar en las filas (RF-22 CA9).
    guardar = funcion_js(admin_js, "guardarOrdenes")
    recargar = funcion_js(admin_js, "recargarFotos")
    for funcion in (guardar, recargar, funcion_js(admin_js, "aplicarFotos")):
        assert "cargarTodo" not in funcion and "renderInventario" not in funcion and "form-editar" not in funcion
    # De la lista de admin, que incluye los inactivos; aplicarFotos actualiza la fila y el diálogo.
    assert 'adminApi("/api/productos?incluir_inactivos=true")' in recargar and "aplicarFotos(id, actual)" in recargar
    # Si la relectura falla, el error también se ve en el diálogo.
    assert "recargarFotos(id).catch((e) => avisarErrorFotos(id, e.message))" in guardar


def test_rf19_vista_previa_ordenable_al_crear(client):
    admin_html = client.get("/admin").text
    admin_js = client.get("/static/js/admin.js").text.replace("\r\n", "\n")

    assert '<div id="vista-previa-fotos"' in admin_html and "data-lista-orden" in admin_html
    assert "y ordenarlas: la primera será la principal" in admin_html
    # CA7: array propio de File con URL blob:, pintadas por htmlFoto; una selección nueva reemplaza la anterior.
    assert "URL.createObjectURL(archivo)" in admin_js
    assert "fotosNuevas = [...e.target.files].map(" in admin_js
    vista = funcion_js(admin_js, "renderVistaPrevia")
    assert "htmlFoto({ nombre: archivo.name, imagen_url: url }" in vista and "htmlItemOrdenable(" in vista
    # Se liberan las URL al reemplazar la selección, al vaciar el formulario (form.reset()) y al quitar una foto (CA10).
    assert admin_js.count("URL.revokeObjectURL(foto.url)") == 3
    assert "URL.revokeObjectURL" in funcion_js(admin_js, "limpiarVistaPrevia")
    assert '$("form-nuevo").addEventListener("reset", limpiarVistaPrevia)' in admin_js
    # CA8: se suben en el orden de la vista previa; con más de 10 no se crea el producto.
    inicio = admin_js.index('$("form-nuevo").addEventListener("submit"')
    manejador = admin_js[inicio:admin_js.index("\n});\n", inicio)]
    assert "const fotos = fotosNuevas.map((f) => f.archivo)" in manejador
    assert "form.foto.files" not in manejador
    assert manejador.index("fotosNuevas.length > MAX_FOTOS_PRODUCTO") < manejador.index('"/api/productos"')
    assert manejador.index('"/api/productos"') < manejador.index("form.reset()") < manejador.index("subirFotos(p.id, fotos)")


def test_rf19_quitar_fotos_de_la_vista_previa(client):
    admin_js = client.get("/static/js/admin.js").text.replace("\r\n", "\n")
    app_css = client.get("/static/css/app.css").text.replace("\r\n", "\n")

    # El basurero va solo en la vista previa, no en el diálogo, y no envía el formulario.
    vista = funcion_js(admin_js, "renderVistaPrevia")
    assert '<button type="button" data-quitar-foto' in vista
    assert 'aria-label="Quitar la foto ${i + 1}">${SVG_BASURERO}' in vista
    assert "quitar" not in funcion_js(admin_js, "renderDialogoFotos").lower()
    assert "data-quitar-foto" not in funcion_js(admin_js, "htmlItemOrdenable")
    assert "const SVG_BASURERO = '<svg" in admin_js

    quitar = funcion_js(admin_js, "quitarFotoNueva")
    # Quita solo esa foto, sin confirmación, y libera su URL blob:.
    assert "fotosNuevas.splice(indice, 1)" in quitar and "URL.revokeObjectURL(foto.url)" in quitar
    assert "confirm(" not in quitar
    # El selector se reconstruye con las que quedan, sin form.reset() (borraría todo el formulario).
    assert "new DataTransfer()" in quitar and "quedan.items.add(archivo)" in quitar
    assert "selector.files = quedan.files" in quitar and ".reset(" not in quitar
    # El foco pasa a un basurero vecino o al selector, y se anuncia en la región aria-live,
    # que no puede quedar con `hidden` al quitar la última.
    assert "?? selector).focus()" in quitar
    assert "vista.hidden = false" in quitar
    assert "quitada. Quedan ${fotosNuevas.length}" in quitar

    inicio = app_css.index(".btn-quitar-foto {")
    regla = app_css[inicio:app_css.index("}", inicio)]
    assert "position: absolute" in regla and "right: var(--esp-1)" in regla
    assert "color: var(--color-peligro)" in regla
    assert "opacity" not in regla and "display: none" not in regla  # siempre visible


# ---------- RF-22 · Edición completa desde /admin ----------


def test_rf22_dialogo_de_edicion(client):
    admin_html = client.get("/admin").text.replace("\r\n", "\n")
    admin_js = client.get("/static/js/admin.js").text.replace("\r\n", "\n")
    dialogo = admin_html[admin_html.index('<dialog id="dialogo-fotos"'):admin_html.index("</dialog>")]

    # CA4: todos los datos, en un formulario fuera de lo que se repinta, rellenado solo al abrir.
    formulario = dialogo[dialogo.index('<form id="form-editar"'):dialogo.index("</form>")]
    for campo in ("nombre", "descripcion", "categoria_id", "precio", "stock"):
        assert f'name="{campo}"' in formulario
    assert dialogo.index("</form>") < dialogo.index('<div id="dialogo-fotos-contenido"></div>')
    assert "form-editar" not in funcion_js(admin_js, "renderDialogoFotos")
    abrir = funcion_js(admin_js, "abrirEdicion")
    assert "campos[nombre].value = p[nombre]" in abrir and "valoresIniciales = valoresFormulario()" in abrir
    # CA8: el diálogo explica qué se guarda cuándo.
    assert 'Las fotos se guardan al instante; los demás campos, con "Guardar cambios".' in dialogo
    # CA6: el error va dentro del diálogo, y al fallar no se toca el formulario ni se cierra.
    assert 'id="error-edicion" role="alert"' in dialogo
    guardar = funcion_js(admin_js, "guardarEdicion")
    fallo = guardar[guardar.index("} catch (err) {"):guardar.index("} finally {")]
    assert "mostrarErrorEdicion(err.message)" in fallo and "close()" not in fallo and ".value" not in fallo
    # CA11: solo lo modificado, y nunca imagen_url en el cuerpo (reemplazaría la foto principal).
    assert "const campos = camposModificados()" in guardar
    assert "body: JSON.stringify(cambios)" in guardar and "campos.map(" in guardar
    assert '"imagen_url"' not in admin_js[admin_js.index("const CAMPOS_EDITABLES"):admin_js.index("let idProductoFotos")]
    # CA5: solo se actualiza su fila, y los contadores si cambia la categoría.
    assert "actualizarFila(p, campos)" in guardar
    assert "cargarTodo" not in guardar and "renderInventario" not in guardar
    fila = funcion_js(admin_js, "actualizarFila")
    assert "fila.dataset.nombre = p.nombre" in fila and "outerHTML = htmlNombre(p)" in fila
    for etiqueta in ("Categoría de", "Precio de", "Stock de", "Más acciones de", "Acciones de"):
        assert f'"{etiqueta}"' in fila
    assert "guardados.includes(nombre) || intacto" in fila
    # CA9: subir y eliminar fotos cambian solo las fotos.
    assert "aplicarFotos(id, p)" in admin_js and "cargarTodo" not in funcion_js(admin_js, "eliminarFoto")
    assert "cargarTodo" not in funcion_js(admin_js, "aplicarFotos")
    # Un PUT de orden que responde después de guardar no devuelve el nombre ni el stock viejos.
    assert "Object.assign(p, actualizado)" not in funcion_js(admin_js, "guardarOrdenes")
    # CA10: X, fondo, Escape y "cancel" pasan por la confirmación.
    cerrar = funcion_js(admin_js, "intentarCerrarEdicion")
    assert cerrar.index("camposModificados().length") < cerrar.index("confirm(") < cerrar.index(".close()")
    assert 'fondo || e.target.closest("[data-cerrar-fotos]")) return intentarCerrarEdicion()' in admin_js
    assert admin_js.count("intentarCerrarEdicion()") == 4  # la definición, Escape, "cancel" y los clics
    # CA7: la fila guarda precio, stock y categoría, pero solo envía lo modificado: un stock intacto
    # puede ser viejo y pisaría el devuelto por un pedido cancelado o caducado (RF-26).
    assert "body: JSON.stringify(cambiosDeFila(fila))" in funcion_js(admin_js, "guardarProducto")
    cambios = funcion_js(admin_js, "cambiosDeFila")
    assert 'for (const nombre of ["precio", "stock"])' in cambios
    assert "if (campo.value !== campo.defaultValue) cambios[nombre] = Number(campo.value)" in cambios
    assert "?.defaultSelected) cambios.categoria_id = Number(categoria.value)" in cambios


def test_rf22_fila_no_envia_precio_ni_stock_vacios(client):
    admin_js = client.get("/static/js/admin.js").text.replace("\r\n", "\n")
    filas = funcion_js(admin_js, "renderInventario")

    # CA12: un campo vacío no pasa reportValidity(), así que cambiosDeFila nunca recibe "" (Number("") es 0).
    for nombre, minimo in (("precio", "1"), ("stock", "0")):
        campo = re.search(rf'<input name="{nombre}"[^>]*>', filas)
        assert campo, nombre
        assert " required " in campo.group(0) and f'min="{minimo}"' in campo.group(0)
    guardar = funcion_js(admin_js, "guardarProducto")
    assert "if (!precio.reportValidity() || !stock.reportValidity()) return;" in guardar
    # Al fallar la validación no se envía nada y "Guardar" sigue activo (se vuelve a pulsar tras corregir).
    assert guardar.index("reportValidity()) return;") < guardar.index("boton.disabled = true") < guardar.index("adminApi(")


def test_rf22_editar_nombre_y_descripcion_conserva_stock_y_fotos(client):
    producto = un_producto(client)
    fotos = subir_varias(client, producto["id"], [jpg(), jpg()]).json()
    # Un pedido mientras el diálogo está abierto: como el PATCH no lleva el stock, el descuento se mantiene.
    pedido = {"cliente": "Ana Pérez", "telefono": "3001234567", "autoriza_datos": True, "items": [{"producto_id": producto["id"], "cantidad": 1}]}
    assert client.post("/api/pedidos", json=pedido).status_code == 201

    resp = client.patch(
        f"/api/productos/{producto['id']}", json={"nombre": "Nombre nuevo", "descripcion": "Descripción nueva."},
        headers=ADMIN,
    )

    assert resp.status_code == 200
    guardado = client.get(f"/api/productos/{producto['id']}").json()
    assert (guardado["nombre"], guardado["descripcion"]) == ("Nombre nuevo", "Descripción nueva.")
    assert guardado["stock"] == producto["stock"] - 1
    assert guardado["precio"] == producto["precio"]
    assert guardado["imagenes"] == fotos["imagenes"] and guardado["imagen_url"] == fotos["imagen_url"]


def test_rf22_nombre_repetido_da_409_sin_cambiar_nada(client):
    uno, otro = client.get("/api/productos").json()[:2]

    resp = client.patch(f"/api/productos/{uno['id']}", json={"nombre": otro["nombre"], "descripcion": "No debe quedar."}, headers=ADMIN)

    assert resp.status_code == 409
    assert resp.json()["detail"] == "Ya existe un producto con ese nombre"
    assert client.get(f"/api/productos/{uno['id']}").json() == uno
