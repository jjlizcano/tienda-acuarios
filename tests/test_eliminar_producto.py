"""RF-10 · Eliminar (desactivar) productos: borrado lógico con la columna `activo`."""

from alembic import command
from sqlalchemy import select, text

from app.database import SessionLocal, engine
from app.migraciones import configuracion_alembic
from app.models import PedidoItem, Producto

TOKEN = "token-de-prueba"


def producto_por_nombre(client, nombre: str) -> dict:
    return next(p for p in client.get("/api/productos").json() if p["nombre"] == nombre)


def nombres_catalogo(client, **params) -> set[str]:
    return {p["nombre"] for p in client.get("/api/productos", params=params).json()}


def crear_pedido(client, producto_id: int, cantidad: int = 1):
    return client.post("/api/pedidos", json={
        "cliente": "Ana Pérez",
        "telefono": "3001234567",
        "items": [{"producto_id": producto_id, "cantidad": cantidad}],
    })


# CA1


def test_eliminar_desactiva_sin_borrar_la_fila(client):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")
    assert prime["activo"] is True

    resp = client.delete(f"/api/productos/{prime['id']}")

    assert resp.status_code == 204
    assert resp.content == b""
    with SessionLocal() as db:
        producto = db.get(Producto, prime["id"])
        assert producto is not None
        assert producto.activo is False


def test_eliminar_dos_veces_sigue_dando_204(client):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")

    assert client.delete(f"/api/productos/{prime['id']}").status_code == 204
    assert client.delete(f"/api/productos/{prime['id']}").status_code == 204


# CA2


def test_eliminar_inexistente_da_404(client):
    assert client.delete("/api/productos/99999").status_code == 404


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
    client.delete(f"/api/productos/{prime['id']}")

    assert "Seachem Prime 250 ml" not in nombres_catalogo(client)
    assert nombres_catalogo(client, categoria="Acondicionadores") == set()
    assert nombres_catalogo(client, q="prime") == set()
    assert len(nombres_catalogo(client)) == 7


# CA4


def test_pedido_con_producto_inactivo_da_400(client):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")
    client.delete(f"/api/productos/{prime['id']}")

    resp = crear_pedido(client, prime["id"])

    assert resp.status_code == 400
    assert resp.json()["detail"] == "Productos no disponibles: Seachem Prime 250 ml"
    with SessionLocal() as db:
        assert db.get(Producto, prime["id"]).stock == prime["stock"]  # no se descontó stock


# CA5


def test_pedidos_anteriores_conservan_sus_lineas(client):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")
    pedido = crear_pedido(client, prime["id"], cantidad=2).json()

    client.delete(f"/api/productos/{prime['id']}")

    with SessionLocal() as db:
        items = db.scalars(select(PedidoItem).where(PedidoItem.pedido_id == pedido["id"])).all()
    assert [(i.producto_id, i.nombre, i.precio_unitario, i.cantidad) for i in items] == [
        (prime["id"], "Seachem Prime 250 ml", prime["precio"], 2)
    ]


# CA6


def test_admin_lista_inactivos_marcados(client):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")
    client.delete(f"/api/productos/{prime['id']}")

    productos = client.get("/api/productos", params={"incluir_inactivos": True}).json()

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
    client.delete(f"/api/productos/{prime['id']}")

    resp = client.patch(f"/api/productos/{prime['id']}", json={"activo": True})

    assert resp.status_code == 200
    assert resp.json()["activo"] is True
    assert "Seachem Prime 250 ml" in nombres_catalogo(client)
    assert crear_pedido(client, prime["id"]).status_code == 201


# CA7 (confirmación en /admin): la llamada DELETE solo ocurre tras `confirm()` en static/js/admin.js.


def test_admin_js_pide_confirmacion_antes_de_eliminar(client):
    js = client.get("/static/js/admin.js").text.replace("\r\n", "\n")

    inicio = js.index("async function eliminarProducto")
    funcion = js[inicio:js.index("\n}\n", inicio)]
    assert "if (!confirm(" in funcion
    assert funcion.index("confirm(") < funcion.index('method: "DELETE"')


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
