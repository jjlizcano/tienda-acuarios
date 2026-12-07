"""RF-12 · Foto de producto subida desde /admin, convertida a WebP. RF-17 · También AVIF."""

import io
import re

from PIL import ExifTags, Image

from app.config import MEDIA_DIR

TOKEN = "token-de-prueba"
DIR_FOTOS = MEDIA_DIR / "productos"


def imagen(formato: str = "JPEG", tamano=(3000, 2000), modo: str = "RGB", color=(10, 120, 200), **opciones) -> bytes:
    salida = io.BytesIO()
    Image.new(modo, tamano, color).save(salida, formato, **opciones)
    return salida.getvalue()


def un_producto(client) -> dict:
    return client.get("/api/productos").json()[0]


def subir(client, producto_id: int, datos: bytes, nombre: str = "foto.jpg", tipo: str = "image/jpeg", **kwargs):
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
    client.patch(f"/api/productos/{producto['id']}", json={"imagen_url": "/media/productos/../ajeno.txt"})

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

    assert subir(client, producto["id"], imagen()).status_code == 401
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
    assert 'data-foto accept="image/jpeg,image/png,image/webp,image/avif"' in admin_js  # en cada fila
    assert "/imagen`" in admin_js and 'datos.append("archivo"' in admin_js
    assert "instanceof FormData" in comun_js  # no fuerza Content-Type JSON en la subida

    # Al crear: primero el producto y después la foto; si la foto falla, se avisa sin perder el producto.
    inicio = admin_js.index('$("form-nuevo").addEventListener')
    manejador = admin_js[inicio:admin_js.index("\n});\n", inicio)]
    assert manejador.index('"/api/productos"') < manejador.index("subirFoto(p.id")
    assert "la foto no se subió" in manejador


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
