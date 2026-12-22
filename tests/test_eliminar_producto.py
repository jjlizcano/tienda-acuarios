"""RF-10 · Desactivar productos (borrado lógico con `activo`). RF-20 · Eliminarlos definitivamente."""

import io

from alembic import command
from PIL import Image
from sqlalchemy import select, text

from app.config import MEDIA_DIR
from app.database import SessionLocal, engine
from app.migraciones import configuracion_alembic
from app.models import PedidoItem, Producto, ProductoImagen

ADMIN = {"X-Admin-Token": "token-de-prueba"}  # el token ficticio de conftest.py (RF-5 CA2)

TOKEN = "token-de-prueba"
DIR_FOTOS = MEDIA_DIR / "productos"


def producto_por_nombre(client, nombre: str) -> dict:
    return next(p for p in client.get("/api/productos").json() if p["nombre"] == nombre)


def nombres_catalogo(client, **params) -> set[str]:
    return {p["nombre"] for p in client.get("/api/productos", params=params).json()}


def crear_pedido(client, producto_id: int, cantidad: int = 1):
    return client.post("/api/pedidos", json={
        "cliente": "Ana Pérez",
        "telefono": "3001234567", "autoriza_datos": True,
        "items": [{"producto_id": producto_id, "cantidad": cantidad}],
    })


# CA1


def test_eliminar_desactiva_sin_borrar_la_fila(client):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")
    assert prime["activo"] is True

    resp = client.delete(f"/api/productos/{prime['id']}", headers=ADMIN)

    assert resp.status_code == 204
    assert resp.content == b""
    with SessionLocal() as db:
        producto = db.get(Producto, prime["id"])
        assert producto is not None
        assert producto.activo is False


def test_eliminar_dos_veces_sigue_dando_204(client):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")

    assert client.delete(f"/api/productos/{prime['id']}", headers=ADMIN).status_code == 204
    assert client.delete(f"/api/productos/{prime['id']}", headers=ADMIN).status_code == 204


# CA2


def test_eliminar_inexistente_da_404(client):
    assert client.delete("/api/productos/99999", headers=ADMIN).status_code == 404


def test_eliminar_exige_token_si_esta_configurado(client, monkeypatch):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")
    monkeypatch.setattr("app.main.ADMIN_TOKEN", TOKEN)

    sin_token = client.delete(f"/api/productos/{prime['id']}")
    token_malo = client.delete(f"/api/productos/{prime['id']}", headers={"X-Admin-Token": "otro"})
    assert (sin_token.status_code, token_malo.status_code) == (401, 401)
    assert "Seachem Prime 250 ml" in nombres_catalogo(client)

    con_token = client.delete(f"/api/productos/{prime['id']}", headers={"X-Admin-Token": TOKEN})
    assert con_token.status_code == 204


# CA3


def test_catalogo_publico_oculta_inactivos_tambien_al_filtrar_y_buscar(client):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")
    client.delete(f"/api/productos/{prime['id']}", headers=ADMIN)

    assert "Seachem Prime 250 ml" not in nombres_catalogo(client)
    assert nombres_catalogo(client, categoria="Acondicionadores") == set()
    assert nombres_catalogo(client, q="prime") == set()
    assert len(nombres_catalogo(client)) == 7


# CA4


def test_pedido_con_producto_inactivo_da_400(client):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")
    client.delete(f"/api/productos/{prime['id']}", headers=ADMIN)

    resp = crear_pedido(client, prime["id"])

    assert resp.status_code == 400
    assert resp.json()["detail"] == "Productos no disponibles: Seachem Prime 250 ml"
    with SessionLocal() as db:
        assert db.get(Producto, prime["id"]).stock == prime["stock"]  # no se descontó stock


# CA5


def test_pedidos_anteriores_conservan_sus_lineas(client):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")
    pedido = crear_pedido(client, prime["id"], cantidad=2).json()

    client.delete(f"/api/productos/{prime['id']}", headers=ADMIN)

    with SessionLocal() as db:
        items = db.scalars(select(PedidoItem).where(PedidoItem.pedido_id == pedido["id"])).all()
    assert [(i.producto_id, i.nombre, i.precio_unitario, i.cantidad) for i in items] == [
        (prime["id"], "Seachem Prime 250 ml", prime["precio"], 2)
    ]


# CA6


def test_admin_lista_inactivos_marcados(client):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")
    client.delete(f"/api/productos/{prime['id']}", headers=ADMIN)

    productos = client.get("/api/productos", params={"incluir_inactivos": True}, headers=ADMIN).json()

    assert len(productos) == 8
    estados = {p["nombre"]: p["activo"] for p in productos}
    assert estados["Seachem Prime 250 ml"] is False
    assert sum(estados.values()) == 7


def test_listar_inactivos_exige_token_si_esta_configurado(client, monkeypatch):
    monkeypatch.setattr("app.main.ADMIN_TOKEN", TOKEN)
    params = {"incluir_inactivos": True}

    assert client.get("/api/productos", params=params).status_code == 401
    assert client.get("/api/productos", params=params, headers={"X-Admin-Token": TOKEN}).status_code == 200
    assert client.get("/api/productos").status_code == 200  # el catálogo público sigue abierto


def test_reactivar_producto(client):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")
    client.delete(f"/api/productos/{prime['id']}", headers=ADMIN)

    resp = client.patch(f"/api/productos/{prime['id']}", json={"activo": True}, headers=ADMIN)

    assert resp.status_code == 200
    assert resp.json()["activo"] is True
    assert "Seachem Prime 250 ml" in nombres_catalogo(client)
    assert crear_pedido(client, prime["id"]).status_code == 201


# CA7: en /admin, "Desactivar" llama al DELETE directamente, sin confirmación.


def test_admin_js_desactiva_sin_confirmacion(client):
    js = client.get("/static/js/admin.js").text.replace("\r\n", "\n")

    # El botón de las filas activas (antes de la rama de las inactivas) dice "Desactivar".
    activas = js[js.index("${p.activo\n"):js.index("data-reactivar class")]
    assert "data-desactivar" in activas and ">Desactivar</button>" in activas
    inicio = js.index("async function desactivarProducto")
    funcion = js[inicio:js.index("\n}\n", inicio)]
    assert "confirm(" not in funcion and "showModal" not in funcion
    assert 'method: "DELETE"' in funcion
    assert "return desactivarProducto(fila, desactivar)" in js


# CA8


def test_migracion_0002_deja_activos_los_productos_existentes(bd_vacia):
    config = configuracion_alembic()
    command.upgrade(config, "0001")
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO productos (nombre, categoria, descripcion, precio, stock, imagen_url) "
            "VALUES ('Producto previo', 'Filtros', 'Ya existía.', 10000, 4, 'https://example.com/x.png')"
        ))

    command.upgrade(config, "head")

    with SessionLocal() as db:
        producto = db.scalar(select(Producto).where(Producto.nombre == "Producto previo"))
    assert (producto.activo, producto.stock, producto.precio) == (True, 4, 10_000)


# ---------- RF-20 · Eliminación definitiva ----------


def subir_fotos(client, producto_id: int, cantidad: int = 2) -> list[str]:
    salida = io.BytesIO()
    Image.new("RGB", (40, 40), (10, 120, 200)).save(salida, "JPEG")
    archivos = [("archivos", (f"{n}.jpg", salida.getvalue(), "image/jpeg")) for n in range(cantidad)]
    resp = client.post(f"/api/productos/{producto_id}/imagenes", files=archivos, headers=ADMIN)
    assert resp.status_code == 200
    return [f["url"] for f in resp.json()["imagenes"]]


def archivo(url: str):
    return DIR_FOTOS / url.removeprefix("/media/productos/")


def filas_de_fotos(producto_id: int) -> list[ProductoImagen]:
    with SessionLocal() as db:
        return db.scalars(select(ProductoImagen).where(ProductoImagen.producto_id == producto_id)).all()


def eliminar_definitivo(client, producto_id: int, **kwargs):
    kwargs.setdefault("headers", ADMIN)
    return client.delete(f"/api/productos/{producto_id}/definitivo", **kwargs)


def test_definitivo_borra_producto_fotos_y_archivos(client):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")
    urls = subir_fotos(client, prime["id"])
    assert all(archivo(u).is_file() for u in urls)
    client.delete(f"/api/productos/{prime['id']}", headers=ADMIN)  # desde /admin se llega con el producto inactivo

    resp = eliminar_definitivo(client, prime["id"])

    assert resp.status_code == 204
    assert resp.content == b""
    with SessionLocal() as db:
        assert db.get(Producto, prime["id"]) is None
    todos = client.get("/api/productos", params={"incluir_inactivos": True}, headers=ADMIN).json()
    assert prime["id"] not in {p["id"] for p in todos}
    assert len(todos) == 7
    assert filas_de_fotos(prime["id"]) == []
    assert not any(archivo(u).exists() for u in urls)


def test_definitivo_tolera_archivos_que_ya_no_existen(client):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")
    perdida, presente = subir_fotos(client, prime["id"])
    archivo(perdida).unlink()
    client.delete(f"/api/productos/{prime['id']}", headers=ADMIN)

    assert eliminar_definitivo(client, prime["id"]).status_code == 204
    assert not archivo(presente).exists()


def test_definitivo_no_borra_archivos_que_usa_otro_producto(client):
    prime, otro = client.get("/api/productos").json()[:2]
    compartida, propia = subir_fotos(client, prime["id"])
    assert client.patch(f"/api/productos/{otro['id']}", json={"imagen_url": compartida}, headers=ADMIN).status_code == 200
    client.delete(f"/api/productos/{prime['id']}", headers=ADMIN)

    assert eliminar_definitivo(client, prime["id"]).status_code == 204

    assert archivo(compartida).is_file()
    assert not archivo(propia).exists()


def test_definitivo_con_pedidos_da_409_sin_borrar_nada(client):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")
    urls = subir_fotos(client, prime["id"])
    pedido = crear_pedido(client, prime["id"]).json()
    client.delete(f"/api/productos/{prime['id']}", headers=ADMIN)

    resp = eliminar_definitivo(client, prime["id"])

    assert resp.status_code == 409
    assert "aparece en pedidos" in resp.json()["detail"]
    with SessionLocal() as db:
        assert db.get(Producto, prime["id"]) is not None
        items = db.scalars(select(PedidoItem).where(PedidoItem.pedido_id == pedido["id"])).all()
    assert [i.producto_id for i in items] == [prime["id"]]
    assert len(filas_de_fotos(prime["id"])) == 2
    assert all(archivo(u).is_file() for u in urls)


def test_definitivo_inexistente_da_404(client):
    resp = eliminar_definitivo(client, 99999)

    assert resp.status_code == 404
    assert resp.json()["detail"] == "Producto no encontrado"


def test_definitivo_exige_token_si_esta_configurado(client, monkeypatch):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")
    urls = subir_fotos(client, prime["id"])
    client.delete(f"/api/productos/{prime['id']}", headers=ADMIN)
    monkeypatch.setattr("app.main.ADMIN_TOKEN", TOKEN)

    sin_token = eliminar_definitivo(client, prime["id"], headers={})  # sin cabecera
    token_malo = eliminar_definitivo(client, prime["id"], headers={"X-Admin-Token": "otro"})
    assert (sin_token.status_code, token_malo.status_code) == (401, 401)
    with SessionLocal() as db:
        assert db.get(Producto, prime["id"]) is not None
    assert all(archivo(u).is_file() for u in urls)

    con_token = eliminar_definitivo(client, prime["id"], headers={"X-Admin-Token": TOKEN})
    assert con_token.status_code == 204


def test_definitivo_libera_el_nombre(client):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")
    client.delete(f"/api/productos/{prime['id']}", headers=ADMIN)
    assert eliminar_definitivo(client, prime["id"]).status_code == 204

    resp = client.post("/api/productos", json={
        "nombre": prime["nombre"],
        "categoria_id": prime["categoria_id"],
        "descripcion": "Otra vez en catálogo.",
        "precio": 1000,
        "stock": 1,
    }, headers=ADMIN)

    assert resp.status_code == 201


def test_admin_confirma_antes_de_eliminar_definitivamente(client):
    js = client.get("/static/js/admin.js").text.replace("\r\n", "\n")
    pagina = client.get("/admin").text

    # La fila solo abre el diálogo; la API se llama desde su botón de confirmación.
    inicio = js.index("function abrirEliminarDefinitivo")
    abrir = js[inicio:js.index("\n}\n", inicio)]
    assert "showModal()" in abrir and "adminApi" not in abrir
    assert '$("confirmar-eliminar").addEventListener("click", eliminarDefinitivo)' in js
    assert js.count("/definitivo`") == 1
    # El botón está en la rama de las filas inactivas, junto a "Reactivar".
    assert js.index("data-reactivar class") < js.index("data-eliminar-definitivo class")
    assert 'id="dialogo-eliminar"' in pagina
    assert "irreversible" in pagina and "sus fotos" in pagina


# RF-10 CA7 y RF-20 CA6: "Guardar" y un menú (⋮) en cada fila. El comportamiento (posición, Escape,
# teclado, ancho) se verificó en el navegador; aquí se fija lo que lo sostiene.


def test_admin_cada_fila_tiene_guardar_y_un_menu_de_acciones(client):
    js = client.get("/static/js/admin.js").text.replace("\r\n", "\n")
    css = client.get("/static/css/app.css").text.replace("\r\n", "\n")
    inicio = js.index("function renderInventario")
    fila = js[inicio:js.index("\n}\n", inicio)]

    assert fila.count("data-guardar") == 1
    assert fila.count("popovertarget=") == 1 and 'popover="auto"' in fila
    # El menú queda dentro del <tr>, que es lo que usa el handler de la tabla.
    assert fila.index("<tr ") < fila.index('popover="auto"') < fila.index("</tr>")
    # `display` solo con el menú abierto: si no, anularía el ocultado del popover.
    base = css[css.index(".menu-acciones {"):]
    assert "display" not in base[:base.index("}")]
    assert ".menu-acciones:popover-open { display: flex;" in css
    assert 'window.addEventListener("scroll", cerrarMenuAcciones, true)' in js
    assert 'window.addEventListener("resize", cerrarMenuAcciones)' in js


def test_admin_el_menu_dice_eliminar_y_el_dialogo_no_cambia(client):
    js = client.get("/static/js/admin.js").text.replace("\r\n", "\n")
    pagina = client.get("/admin").text
    activas = js[js.index("${p.activo\n"):js.index("data-reactivar class")]

    assert "data-eliminar-definitivo" not in activas and "Reactivar" not in activas
    assert js.count(">Eliminar</button>`}") == 1  # cierra la rama de las inactivas
    assert "Eliminar definitivamente</button>" not in js
    assert '>Eliminar definitivamente</h2>' in pagina
    assert '>Eliminar definitivamente</button>' in pagina


# RF-22 CA1 a CA3: el nombre lleva a la tienda y "Editar" encabeza el menú.


def test_rf22_nombre_enlazado_y_editar_primero_en_el_menu(client):
    js = client.get("/static/js/admin.js").text.replace("\r\n", "\n")
    css = client.get("/static/css/app.css").text.replace("\r\n", "\n")
    inicio = js.index("function renderInventario")
    fila = js[inicio:js.index("\n}\n", inicio)]

    # "Editar" va antes de la rama que separa activas e inactivas: es la primera opción de ambas.
    menu = fila[fila.index('popover="auto"'):]
    assert menu.index("<button") < menu.index("data-editar") < menu.index("${p.activo\n")
    assert ">Editar</button>" in menu and js.count("data-editar class") == 1
    assert "return abrirEdicion(Number(fila.dataset.id));" in js

    inicio = js.index("function htmlNombre")
    nombre = js[inicio:js.index("\n}\n", inicio)]
    inactiva = nombre[nombre.index("if (!p.activo) return"):nombre.index("return `<a ")]
    assert "<span data-nombre-producto" in inactiva and "href" not in inactiva
    enlace = nombre[nombre.index("return `<a "):]
    assert 'href="/producto/${p.id}" target="_blank" rel="noopener"' in enlace
    assert 'aria-label="${nombre} (se abre en otra pestaña)"' in enlace
    assert "const nombre = escaparHTML(p.nombre);" in nombre
    assert "${htmlNombre(p)}" in fila and fila.index("${htmlBotonFotos(p)}") < fila.index("${htmlNombre(p)}")
    assert ".enlace-nombre:hover, .enlace-nombre:focus-visible" in css


def test_definitivo_de_un_producto_activo_da_409_sin_borrar_nada(client):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")
    urls = subir_fotos(client, prime["id"])

    resp = eliminar_definitivo(client, prime["id"])

    assert resp.status_code == 409
    assert "Desactívalo" in resp.json()["detail"]
    with SessionLocal() as db:
        assert db.get(Producto, prime["id"]).activo is True
    assert len(filas_de_fotos(prime["id"])) == 2
    assert all(archivo(u).is_file() for u in urls)


def test_definitivo_no_reutiliza_el_id(client):
    def crear(nombre: str) -> int:
        resp = client.post("/api/productos", json={
            "nombre": nombre,
            "categoria_id": client.get("/api/categorias").json()[0]["id"],
            "descripcion": "De prueba.",
            "precio": 1000,
            "stock": 1,
        }, headers=ADMIN)
        assert resp.status_code == 201
        return resp.json()["id"]

    primero = crear("Producto efímero")  # el id más alto: el que SQLite reutilizaría
    client.delete(f"/api/productos/{primero}", headers=ADMIN)
    assert eliminar_definitivo(client, primero).status_code == 204

    assert crear("Producto siguiente") > primero
