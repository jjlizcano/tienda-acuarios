"""RF-5 CA2 · Sin ADMIN_TOKEN en el servidor, toda la administración responde 403 sin cambiar nada.

Todos los datos son ficticios.
"""

import io
import os

import pytest
from PIL import Image
from sqlalchemy import inspect, text

from app.database import engine
from app.limites import TOKEN_FALLIDO
from app.main import SIN_ADMIN_TOKEN, app, requiere_admin

TOKEN = "token-de-prueba"
ADMIN = {"X-Admin-Token": TOKEN}


def jpg() -> bytes:
    salida = io.BytesIO()
    Image.new("RGB", (40, 30), (10, 120, 200)).save(salida, "JPEG")
    return salida.getvalue()


def foto():
    return {"archivo": ("foto.jpg", jpg(), "image/jpeg")}


def fotos():
    return [("archivos", ("foto.jpg", jpg(), "image/jpeg"))]


PRODUCTO = {"nombre": "Producto de Prueba", "categoria_id": 1, "descripcion": "Ficticio", "precio": 1000, "stock": 3}

# Una petición válida por cada ruta de administración: con el token correcto, todas cambiarían o leerían algo.
# {producto_id}: un producto inactivo con una foto ({imagen_id}); {categoria_id}: una categoría vacía.
PETICIONES = [
    ("POST", "/api/categorias", {"json": {"nombre": "Categoría de Prueba"}}),
    ("PATCH", "/api/categorias/{categoria_id}", {"json": {"nombre": "Otro Nombre"}}),
    ("DELETE", "/api/categorias/{categoria_id}", {}),
    ("POST", "/api/productos", {"json": PRODUCTO}),
    ("PATCH", "/api/productos/{producto_id}", {"json": {"stock": 99, "activo": True}}),
    ("POST", "/api/productos/{producto_id}/imagen", {"files": foto}),
    ("POST", "/api/productos/{producto_id}/imagenes", {"files": fotos}),
    ("PUT", "/api/productos/{producto_id}/imagenes/orden", {"json": {"imagen_ids": []}}),
    ("DELETE", "/api/productos/{producto_id}/imagenes/{imagen_id}", {}),
    ("DELETE", "/api/productos/{activo_id}", {}),
    ("DELETE", "/api/productos/{producto_id}/definitivo", {}),
    ("GET", "/api/configuracion/vendedor", {}),
    ("PATCH", "/api/configuracion", {"json": {"whatsapp_numero": "571234567890", "horario": "de prueba"}}),
    ("PATCH", "/api/configuracion", {"json": {"vendedor_nombre": "Vendedor de Ejemplo"}}),
    ("GET", "/api/pedidos", {}),
    ("GET", "/api/pedidos/{pedido_id}", {}),
    ("PATCH", "/api/pedidos/{pedido_id}", {"json": {"estado": "cancelado"}}),
    ("POST", "/api/pedidos/{pedido_id}/anonimizar", {}),
    ("GET", "/api/productos?incluir_inactivos=true", {}),
]
IDS = [f"{m} {r}" + (" (vendedor)" if "vendedor_nombre" in str(o) else "") for m, r, o in PETICIONES]

@pytest.fixture
def datos(client, monkeypatch) -> dict:
    """Prepara con el token lo que las peticiones tocan, y luego quita ADMIN_TOKEN del servidor."""
    monkeypatch.setattr("app.main.ADMIN_TOKEN", TOKEN)
    p = client.post("/api/productos", json={**PRODUCTO, "nombre": "Producto con Foto"}, headers=ADMIN).json()["id"]
    (imagen,) = client.post(f"/api/productos/{p}/imagenes", files=fotos(), headers=ADMIN).json()["imagenes"]
    assert client.delete(f"/api/productos/{p}", headers=ADMIN).status_code == 204  # inactivo: se puede borrar
    c = client.post("/api/categorias", json={"nombre": "Categoría Vacía"}, headers=ADMIN).json()["id"]
    pedido = client.post("/api/pedidos", json={
        "cliente": "Cliente de Prueba", "telefono": "3000000000", "autoriza_datos": True,
        "items": [{"producto_id": 1, "cantidad": 1}],
    })
    assert pedido.status_code == 201
    monkeypatch.setattr("app.main.ADMIN_TOKEN", "")
    return {"producto_id": p, "imagen_id": imagen["id"], "categoria_id": c, "pedido_id": pedido.json()["id"], "activo_id": 1}


def foto_de_la_bd() -> dict:
    """Todas las filas de todas las tablas y los archivos de MEDIA_DIR."""
    with engine.connect() as conn:
        tablas = {
            t: conn.execute(text(f'SELECT * FROM "{t}" ORDER BY 1')).fetchall()
            for t in inspect(conn).get_table_names()
        }
    media = os.environ["MEDIA_DIR"]
    archivos = sorted(os.path.join(r, a) for r, _, ns in os.walk(media) for a in ns) if os.path.isdir(media) else []
    return {"tablas": tablas, "archivos": archivos}


def pedir(client, metodo, ruta, opciones, datos, **extra):
    opciones = {k: (v() if callable(v) else v) for k, v in opciones.items()}
    return client.request(metodo, ruta.format(**datos), **opciones, **extra)


def test_la_lista_cubre_todas_las_rutas_de_administracion():
    protegidas = set()
    for ruta in app.routes:
        dependant = getattr(ruta, "dependant", None)
        if dependant and any(d.call is requiere_admin for d in dependant.dependencies):
            protegidas |= {(m, ruta.path) for m in ruta.methods}
    probadas = {(m, r.split("?")[0].replace("{activo_id}", "{producto_id}")) for m, r, _ in PETICIONES}
    assert protegidas <= probadas


@pytest.mark.parametrize(("metodo", "ruta", "opciones"), PETICIONES, ids=IDS)
@pytest.mark.parametrize("cabecera", [{}, ADMIN, {"X-Admin-Token": "otro"}], ids=["sin cabecera", "token", "otro"])
def test_sin_admin_token_da_403_y_no_cambia_nada(client, datos, metodo, ruta, opciones, cabecera):
    antes = foto_de_la_bd()

    respuesta = pedir(client, metodo, ruta, opciones, datos, headers=cabecera)

    assert respuesta.status_code == 403
    assert respuesta.json()["detail"] == SIN_ADMIN_TOKEN
    assert foto_de_la_bd() == antes


def test_el_mensaje_dice_que_definir_y_que_se_protege():
    assert "ADMIN_TOKEN" in SIN_ADMIN_TOKEN and "servidor" in SIN_ADMIN_TOKEN
    for parte in ("productos", "categorías", "configuración", "pedidos", "vendedor"):
        assert parte in SIN_ADMIN_TOKEN


def test_sin_admin_token_lo_publico_sigue_abierto(client, datos):
    for url in ("/", "/admin", "/api/productos", "/api/productos/1", "/producto/1", "/api/categorias",
                "/api/configuracion", "/terminos", "/sitemap.xml"):
        assert client.get(url).status_code == 200, url
    pedido = client.post("/api/pedidos", json={
        "cliente": "Cliente de Prueba", "telefono": "3000000000", "autoriza_datos": True,
        "items": [{"producto_id": 2, "cantidad": 1}],
    })
    assert pedido.status_code == 201
    assert pedido.json()["whatsapp_url"].startswith("https://wa.me/")


def test_sin_admin_token_los_intentos_no_cuentan_como_tokens_fallidos(client, datos, monkeypatch):
    """RF-27 CA2: el 403 no anota fallos; al definir el token, el correcto entra sin 429."""
    for _ in range(TOKEN_FALLIDO.maximo * 2):
        assert client.get("/api/pedidos", headers={"X-Admin-Token": "otro"}).status_code == 403
    assert not TOKEN_FALLIDO._marcas

    monkeypatch.setattr("app.main.ADMIN_TOKEN", TOKEN)
    assert client.get("/api/pedidos", headers=ADMIN).status_code == 200


def test_con_admin_token_las_mismas_rutas_funcionan(client, datos, monkeypatch):
    """La misma lista con el token correcto: ninguna da 401 ni 403."""
    monkeypatch.setattr("app.main.ADMIN_TOKEN", TOKEN)
    for metodo, ruta, opciones in PETICIONES:
        respuesta = pedir(client, metodo, ruta, opciones, datos, headers=ADMIN)
        assert respuesta.status_code not in (401, 403), (metodo, ruta, respuesta.text)


def test_admin_muestra_el_403_en_un_aviso_fijo(client):
    """RF-5 CA3 (interfaz): el 403 va a un aviso que no se va solo; la verificación en navegador está en el PR."""
    admin_html = client.get("/admin").text
    admin = client.get("/static/js/admin.js").text

    assert 'id="aviso-admin" role="alert"' in admin_html
    assert "ADMIN_TOKEN (opcional)" not in admin_html  # el token ya no es opcional
    assert "err.status === 403" in admin and "avisarAdminCerrada(err.message)" in admin
    # El 403 no se repite en un toast encima del aviso, y ningún error del panel usa el toast directamente.
    assert 'if (err.status !== 403) mostrarToast(err.message, "error")' in admin
    assert admin.count('mostrarToast(err.message, "error")') == 1 and 'mostrarToast(e.message, "error")' not in admin
    # Las categorías (públicas) se pintan antes de pedir el inventario: "Nuevo producto" se puede rellenar.
    assert admin.index("renderSelectNuevo();") < admin.index('adminApi("/api/productos?incluir_inactivos=true")')
