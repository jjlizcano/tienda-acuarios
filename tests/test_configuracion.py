"""RF-14 · Número de WhatsApp de la tienda configurable desde /admin."""

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select

from app.database import SessionLocal, engine
from app.main import app
from app.migraciones import configuracion_alembic
from app.models import Configuracion, PedidoItem, Producto

ADMIN = {"X-Admin-Token": "token-de-prueba"}  # el token ficticio de conftest.py (RF-5 CA2)

TOKEN = "token-de-prueba"
NUMERO = "573000000000"  # ficticio: el mismo que fija conftest.py en WHATSAPP_NUMBER
# Datos del negocio (RF-24), sin configurar.
SIN_DATOS = dict.fromkeys(
    ["direccion", "horario", "instagram_url", "maps_url", "correo", "medios_pago"],
    "",
)


def numero(client) -> str:
    return client.get("/api/configuracion").json()["whatsapp_numero"]


def crear_pedido(client) -> dict:
    producto = client.get("/api/productos").json()[0]
    respuesta = client.post(
        "/api/pedidos",
        json={"cliente": "Ana", "telefono": "3001234567", "autoriza_datos": True, "items": [{"producto_id": producto["id"], "cantidad": 1}]},
    )
    assert respuesta.status_code == 201
    return respuesta.json()


# CA1 y CA2


def test_configuracion_publica_parte_de_whatsapp_number(client):
    respuesta = client.get("/api/configuracion")

    assert respuesta.status_code == 200
    assert respuesta.json() == {"whatsapp_numero": NUMERO, **SIN_DATOS}


def test_sin_whatsapp_number_el_numero_queda_vacio(bd_vacia, monkeypatch):
    monkeypatch.setattr("app.main.WHATSAPP_NUMBER", "")

    with TestClient(app) as client:
        assert numero(client) == ""
        # Sin número, wa.me deja que el cliente elija el contacto (comportamiento previo).
        assert crear_pedido(client)["whatsapp_url"].startswith("https://wa.me/?text=")


# CA3


def test_reiniciar_no_pisa_el_numero_guardado(client, monkeypatch):
    assert client.patch("/api/configuracion", json={"whatsapp_numero": "571234567890"}, headers=ADMIN).status_code == 200
    monkeypatch.setattr("app.main.WHATSAPP_NUMBER", "579999999999")

    with TestClient(app) as reiniciado:  # vuelve a ejecutar el lifespan sobre la misma BD
        assert numero(reiniciado) == "571234567890"


# CA4


def test_editar_numero_lo_normaliza(client):
    respuesta = client.patch("/api/configuracion", json={"whatsapp_numero": " +57 300 000-0001 "}, headers=ADMIN)

    assert respuesta.status_code == 200
    assert respuesta.json() == {"whatsapp_numero": "573000000001", **SIN_DATOS}
    assert numero(client) == "573000000001"


@pytest.mark.parametrize("valor", ["", "   ", "57300abc0000", "123456", "1234567890123456", "(57) 3000000000"])
def test_numero_invalido_da_422_sin_cambiar_nada(client, valor):
    respuesta = client.patch("/api/configuracion", json={"whatsapp_numero": valor}, headers=ADMIN)

    assert respuesta.status_code == 422
    assert numero(client) == NUMERO


# CA5


def test_editar_configuracion_exige_token_si_esta_configurado(client, monkeypatch):
    monkeypatch.setattr("app.main.ADMIN_TOKEN", TOKEN)
    nuevo = {"whatsapp_numero": "571234567890"}

    assert client.patch("/api/configuracion", json=nuevo).status_code == 401
    assert client.patch("/api/configuracion", json=nuevo, headers={"X-Admin-Token": "otro"}).status_code == 401
    assert numero(client) == NUMERO  # leer sigue siendo público

    assert client.patch("/api/configuracion", json=nuevo, headers={"X-Admin-Token": TOKEN}).status_code == 200
    assert numero(client) == "571234567890"


# CA6


def test_pedido_usa_el_numero_recien_guardado(client):
    assert crear_pedido(client)["whatsapp_url"].startswith(f"https://wa.me/{NUMERO}?text=")

    client.patch("/api/configuracion", json={"whatsapp_numero": "571234567890"}, headers=ADMIN)

    assert crear_pedido(client)["whatsapp_url"].startswith("https://wa.me/571234567890?text=")


# CA7 y CA8 (interfaz; recorridas también en el navegador)


def test_interfaz_de_whatsapp_en_tienda_y_admin(client):
    tienda = client.get("/static/js/tienda.js").text
    admin = client.get("/static/js/admin.js").text
    admin_html = client.get("/admin").text

    # Detalle: el enlace usa el número de /api/configuracion y el mensaje acordado.
    assert 'api("/api/configuracion")' in tienda
    assert "https://wa.me/${estado.whatsapp}?text=" in tienda
    assert "Hola, me interesa: ${p.nombre} · ${cop(p.precio)}" in tienda
    assert "Preguntar por WhatsApp" in tienda

    # Admin: sección de configuración que lee y guarda con el token.
    assert 'id="form-configuracion"' in admin_html and 'id="whatsapp-numero"' in admin_html
    assert 'adminApi("/api/configuracion"' in admin and 'method: "PATCH"' in admin


# CA9


def test_migracion_0004_crea_configuracion_sin_tocar_datos(bd_vacia):
    config = configuracion_alembic()
    command.upgrade(config, "0003")
    with engine.begin() as conn:
        categoria = conn.exec_driver_sql("SELECT id FROM categorias WHERE nombre = 'Filtros'").scalar()
        conn.exec_driver_sql(
            "INSERT INTO productos (id, nombre, categoria_id, descripcion, precio, stock, imagen_url, activo) "
            f"VALUES (1, 'Filtro previo', {categoria}, 'x', 10000, 4, 'https://example.com/1.png', 1)"
        )
        conn.exec_driver_sql(
            "INSERT INTO pedidos (id, cliente, telefono, total, creado_en) "
            "VALUES (1, 'Ana', '3001234567', 20000, '2026-01-01 00:00:00')"
        )
        conn.exec_driver_sql(
            "INSERT INTO pedido_items (pedido_id, producto_id, nombre, precio_unitario, cantidad, subtotal) "
            "VALUES (1, 1, 'Filtro previo', 10000, 2, 20000)"
        )

    command.upgrade(config, "head")

    assert "configuracion" in inspect(engine).get_table_names()
    with SessionLocal() as db:
        assert db.scalars(select(Configuracion)).all() == []  # la siembra la hace el arranque
        producto = db.scalar(select(Producto))
        assert (producto.nombre, producto.stock, producto.categoria.nombre) == ("Filtro previo", 4, "Filtros")
        item = db.scalar(select(PedidoItem))
        assert (item.producto_id, item.cantidad, item.subtotal) == (1, 2, 20_000)
