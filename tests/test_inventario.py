"""Tests de caracterización del comportamiento ya implementado (inventario de docs/REQUERIMIENTOS.md).

No cambian el comportamiento: fijan lo que la app ya hace para poder marcar los RF como [x].
"""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.seed import PRODUCTOS_INICIALES

ADMIN = {"X-Admin-Token": "token-de-prueba"}  # el token ficticio de conftest.py (RF-5 CA2)


def id_categoria(client, nombre: str) -> int:
    return next(c["id"] for c in client.get("/api/categorias").json() if c["nombre"] == nombre)


@pytest.fixture
def producto_nuevo(client) -> dict:
    return {
        "nombre": "Termómetro Digital",
        "categoria_id": id_categoria(client, "Accesorios"),
        "descripcion": "Termómetro con sonda sumergible.",
        "precio": 45_000,
        "stock": 10,
    }


def producto_por_nombre(client, nombre: str) -> dict:
    return next(p for p in client.get("/api/productos").json() if p["nombre"] == nombre)


# ---------- RF-1 y RF-2 · Catálogo y búsqueda ----------


def test_listado_ordenado_por_categoria_y_nombre(client):
    productos = client.get("/api/productos").json()

    claves = [(p["categoria"], p["nombre"]) for p in productos]
    assert claves == sorted(claves)


def test_listar_categorias(client):
    resp = client.get("/api/categorias")

    assert resp.status_code == 200
    nombres = {c["nombre"] for c in resp.json()}
    assert {p["categoria"] for p in PRODUCTOS_INICIALES} <= nombres


def test_busqueda_en_nombre_y_descripcion(client):
    por_nombre = client.get("/api/productos", params={"q": "fluval"}).json()
    por_descripcion = client.get("/api/productos", params={"q": "cloraminas"}).json()
    sin_resultados = client.get("/api/productos", params={"q": "zzz-no-existe"}).json()

    assert [p["nombre"] for p in por_nombre] == ["Fluval 307 Filtro Canister"]
    assert [p["nombre"] for p in por_descripcion] == ["Seachem Prime 250 ml"]
    assert sin_resultados == []


# ---------- RF-3 · Crear producto ----------


def test_crear_producto(client, producto_nuevo):
    resp = client.post("/api/productos", json=producto_nuevo, headers=ADMIN)

    assert resp.status_code == 201
    creado = resp.json()
    assert creado["id"] > 0
    assert {k: creado[k] for k in producto_nuevo} == producto_nuevo
    assert creado["categoria"] == "Accesorios"
    assert creado["imagen_url"].startswith("https://placehold.co/")
    assert producto_por_nombre(client, "Termómetro Digital")["id"] == creado["id"]


def test_crear_producto_con_nombre_repetido_da_409(client, producto_nuevo):
    resp = client.post("/api/productos", json={**producto_nuevo, "nombre": "Seachem Prime 250 ml"}, headers=ADMIN)

    assert resp.status_code == 409


def test_crear_producto_invalido_da_422(client, producto_nuevo):
    for invalido in (
        {**producto_nuevo, "precio": 0},
        {**producto_nuevo, "stock": -1},
        {**producto_nuevo, "categoria_id": 99999},
    ):
        assert client.post("/api/productos", json=invalido, headers=ADMIN).status_code == 422


# ---------- RF-4 · Editar producto ----------


def test_editar_producto_parcial(client):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")

    resp = client.patch(f"/api/productos/{prime['id']}", json={"precio": 80_000, "stock": 3}, headers=ADMIN)

    assert resp.status_code == 200
    editado = resp.json()
    assert (editado["precio"], editado["stock"]) == (80_000, 3)
    assert editado["nombre"] == prime["nombre"]
    assert editado["descripcion"] == prime["descripcion"]


def test_editar_producto_inexistente_da_404(client):
    assert client.patch("/api/productos/99999", json={"stock": 1}, headers=ADMIN).status_code == 404


def test_editar_producto_con_nombre_repetido_da_409(client):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")

    resp = client.patch(f"/api/productos/{prime['id']}", json={"nombre": "Fluval 307 Filtro Canister"}, headers=ADMIN)

    assert resp.status_code == 409


# ---------- RF-5 · Token de administración ----------


def test_admin_exige_token_si_esta_configurado(client, monkeypatch, producto_nuevo):
    monkeypatch.setattr("app.main.ADMIN_TOKEN", "token-de-prueba")
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")

    sin_token = client.post("/api/productos", json=producto_nuevo)
    token_malo = client.patch(
        f"/api/productos/{prime['id']}", json={"stock": 1}, headers={"X-Admin-Token": "otro"}
    )
    con_token = client.post(
        "/api/productos", json=producto_nuevo, headers={"X-Admin-Token": "token-de-prueba"}
    )

    assert sin_token.status_code == 401
    assert token_malo.status_code == 401
    assert con_token.status_code == 201


# ---------- RF-6 y RF-7 · Pedidos y mensaje de WhatsApp ----------


def test_pedido_fusiona_lineas_repetidas(client):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")

    resp = client.post("/api/pedidos", json={
        "cliente": "Ana Pérez",
        "telefono": "3001234567", "autoriza_datos": True,
        "items": [
            {"producto_id": prime["id"], "cantidad": 1},
            {"producto_id": prime["id"], "cantidad": 2},
        ],
    })

    assert resp.status_code == 201
    items = resp.json()["items"]
    assert len(items) == 1
    assert items[0]["cantidad"] == 3
    assert items[0]["subtotal"] == prime["precio"] * 3


def test_pedido_con_producto_inexistente_da_400(client):
    resp = client.post("/api/pedidos", json={
        "cliente": "Ana Pérez",
        "telefono": "3001234567", "autoriza_datos": True,
        "items": [{"producto_id": 99999, "cantidad": 1}],
    })

    assert resp.status_code == 400
    assert "Productos inexistentes" in resp.json()["detail"]


def test_pedido_invalido_da_422(client):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")
    base = {"cliente": "Ana Pérez", "telefono": "3001234567", "autoriza_datos": True,
            "items": [{"producto_id": prime["id"], "cantidad": 1}]}

    for invalido in (
        {**base, "telefono": "abc"},
        {**base, "telefono": "123"},
        {**base, "items": []},
        {**base, "items": [{"producto_id": prime["id"], "cantidad": 0}]},
    ):
        assert client.post("/api/pedidos", json=invalido).status_code == 422


def test_pedido_ignora_precio_enviado_por_el_cliente(client):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")

    resp = client.post("/api/pedidos", json={
        "cliente": "Ana Pérez",
        "telefono": "3001234567", "autoriza_datos": True,
        "items": [{"producto_id": prime["id"], "cantidad": 1, "precio": 1}],
    })

    assert resp.status_code == 201
    assert resp.json()["total"] == prime["precio"]


def test_mensaje_whatsapp_incluye_cliente_lineas_y_total(client):
    from urllib.parse import unquote

    prime = producto_por_nombre(client, "Seachem Prime 250 ml")
    pedido = client.post("/api/pedidos", json={
        "cliente": "Ana Pérez",
        "telefono": "3001234567", "autoriza_datos": True,
        "items": [{"producto_id": prime["id"], "cantidad": 2}],
    }).json()

    mensaje = unquote(pedido["whatsapp_url"])
    assert "Cliente: Ana Pérez" in mensaje
    assert "2 x Seachem Prime 250 ml — $150.000" in mensaje
    assert "*Total: $150.000 COP*" in mensaje


def test_mensaje_whatsapp_sin_caracteres_de_4_bytes(client):
    """RF-7 CA3: la redirección de wa.me convierte los emojis (4 bytes en UTF-8) en "�"."""
    from urllib.parse import unquote

    prime = producto_por_nombre(client, "Seachem Prime 250 ml")
    pedido = client.post("/api/pedidos", json={
        "cliente": "Ana Pérez",
        "telefono": "3001234567", "autoriza_datos": True,
        "items": [{"producto_id": prime["id"], "cantidad": 1}],
    }).json()

    mensaje = unquote(pedido["whatsapp_url"].split("?text=", 1)[1])
    assert mensaje.startswith(f"*Nuevo pedido #{pedido['id']}*\n")
    assert [c for c in mensaje if ord(c) > 0xFFFF] == []


# ---------- RF-8 · Semilla y páginas ----------


def test_semilla_no_se_repite_ni_pisa_cambios(client):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")
    client.patch(f"/api/productos/{prime['id']}", json={"stock": 1}, headers=ADMIN)

    with TestClient(app) as otro_arranque:
        productos = otro_arranque.get("/api/productos").json()

    assert len(productos) == len(PRODUCTOS_INICIALES)
    assert producto_por_nombre(client, "Seachem Prime 250 ml")["stock"] == 1


def test_paginas_tienda_y_admin(client):
    for ruta in ("/", "/admin"):
        resp = client.get(ruta)
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/html")
