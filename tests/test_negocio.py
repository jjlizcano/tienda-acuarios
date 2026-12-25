"""RF-24 · Datos del negocio y pie de página. Todos los datos son ficticios."""

import re

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select

from app.database import SessionLocal, engine
from app.main import app
from app.migraciones import configuracion_alembic
from app.models import Configuracion, PedidoItem, Producto

TOKEN = "token-de-prueba"
ADMIN = {"X-Admin-Token": TOKEN}  # el token ficticio de conftest.py (RF-5 CA2)
NUMERO = "573000000000"  # el que fija conftest.py en WHATSAPP_NUMBER
NEGOCIO = {
    "direccion": "Calle Ejemplo 123, Ciudad Ficticia",
    "horario": "Lunes a sábado, 9:00 a 18:00",
    "instagram_url": "https://instagram.com/tienda_ejemplo",
    "maps_url": "https://maps.example.com/?q=tienda+de+ejemplo&zoom=17",
    "correo": "contacto@example.com",
    "medios_pago": "Efectivo y transferencia",
}


def configuracion(client) -> dict:
    return client.get("/api/configuracion").json()


def guardar(client, datos: dict, **kwargs):
    kwargs.setdefault("headers", ADMIN)
    return client.patch("/api/configuracion", json=datos, **kwargs)


# CA1


def test_get_trae_todos_los_datos_vacios_al_empezar(client):
    respuesta = client.get("/api/configuracion")

    assert respuesta.status_code == 200
    assert respuesta.json() == {"whatsapp_numero": NUMERO, **dict.fromkeys(NEGOCIO, "")}


def test_guardar_y_leer_los_datos_del_negocio(client):
    respuesta = guardar(client, {**NEGOCIO, "direccion": f"  {NEGOCIO['direccion']}  "})

    assert respuesta.status_code == 200
    assert respuesta.json() == configuracion(client) == {"whatsapp_numero": NUMERO, **NEGOCIO}


# CA2


def test_patch_solo_del_whatsapp_conserva_los_datos(client):
    guardar(client, NEGOCIO)

    assert guardar(client, {"whatsapp_numero": "571234567890"}).status_code == 200

    assert configuracion(client) == {"whatsapp_numero": "571234567890", **NEGOCIO}


def test_patch_parcial_conserva_lo_demas_y_vacio_borra(client):
    guardar(client, NEGOCIO)

    assert guardar(client, {"horario": "Domingos, 10:00 a 14:00", "correo": ""}).status_code == 200

    assert configuracion(client) == {
        "whatsapp_numero": NUMERO, **NEGOCIO, "horario": "Domingos, 10:00 a 14:00", "correo": "",
    }


@pytest.mark.parametrize("cuerpo", [{}, {"direccion": None}, {"whatsapp_numero": None}, {"otro": "x"}])
def test_patch_sin_datos_o_con_null_da_422(client, cuerpo):
    guardar(client, NEGOCIO)

    assert guardar(client, cuerpo).status_code == 422
    assert configuracion(client) == {"whatsapp_numero": NUMERO, **NEGOCIO}


def test_patch_de_datos_exige_token_si_esta_configurado(client, monkeypatch):
    monkeypatch.setattr("app.main.ADMIN_TOKEN", TOKEN)

    assert guardar(client, NEGOCIO, headers={}).status_code == 401  # sin cabecera
    assert configuracion(client)["direccion"] == ""
    assert guardar(client, NEGOCIO, headers={"X-Admin-Token": TOKEN}).status_code == 200


# CA3


@pytest.mark.parametrize(
    ("campo", "valor"),
    [
        ("instagram_url", "http://instagram.com/tienda_ejemplo"),
        ("instagram_url", "javascript:alert(1)"),
        ("instagram_url", "instagram.com/tienda_ejemplo"),
        ("instagram_url", "https://"),
        ("maps_url", "data:text/html,hola"),
        ("maps_url", "https://example.com/con espacio"),
        ("maps_url", "https://example.com\\@otro.example.com"),
        ("maps_url", "https://[mal"),
        ("maps_url", "https://example.com/" + "a" * 500),
        ("correo", "sin-arroba.example.com"),
        ("correo", "dos palabras@example.com"),
        ("direccion", "a" * 201),
    ],
)
def test_dato_invalido_da_422_en_espanol_sin_cambiar_nada(client, campo, valor):
    guardar(client, NEGOCIO)

    respuesta = guardar(client, {"horario": "otro horario", campo: valor})

    assert respuesta.status_code == 422
    mensaje = respuesta.json()["detail"][0]["msg"].removeprefix("Value error, ")
    assert mensaje.startswith(("El ", "La ", "Los "))
    assert configuracion(client) == {"whatsapp_numero": NUMERO, **NEGOCIO}


def test_url_larga_de_maps_se_guarda_entera(client):
    url = "https://maps.example.com/lugar/" + "a" * 400

    assert guardar(client, {"maps_url": url}).status_code == 200
    assert configuracion(client)["maps_url"] == url


def test_reiniciar_conserva_los_datos(client):
    guardar(client, NEGOCIO)

    with TestClient(app) as reiniciado:
        assert configuracion(reiniciado) == {"whatsapp_numero": NUMERO, **NEGOCIO}


# CA4 y CA5 (interfaz; recorridas también en el navegador)


def test_pie_en_tienda_detalle_y_pagina_no_disponible(client):
    comun = client.get("/static/js/comun.js").text
    tienda = client.get("/static/js/tienda.js").text

    for ruta in ("/", "/producto/1"):
        assert '<footer id="pie" class="pie"><div id="pie-datos"></div>' in client.get(ruta).text
    no_disponible = client.get("/producto/999999")
    assert no_disponible.status_code == 404
    assert '<footer id="pie" class="pie"><div id="pie-datos"></div>' in no_disponible.text
    assert re.search(r'<script src="/static/js/comun\.js\?v=[0-9a-f]{12}"></script>', no_disponible.text)
    assert "cargarPie()" in no_disponible.text

    assert "function htmlPie(" in comun and 'querySelector("#pie-datos")' in comun
    assert 'pintarPie($("pie"), config)' in tienda
    assert "pie-detalle" in tienda and "htmlPie(estado.configuracion)" in tienda


def test_pie_solo_enlaza_https_y_escapa_los_datos(client):
    comun = client.get("/static/js/comun.js").text
    pie = comun[comun.index("function htmlPie("):comun.index("function pintarPie(")]

    assert r"/^https:\/\//i.test(url)" in pie
    assert "mailto:" not in comun
    assert 'href="${escaparHTML(url)}"' in pie
    assert "const dato = (clave) => escaparHTML(c[clave] ?? \"\");" in pie


# CA6


def test_admin_tiene_el_formulario_y_avisa_que_es_publico(client):
    pagina = client.get("/admin").text
    admin = client.get("/static/js/admin.js").text

    assert 'id="form-negocio"' in pagina
    for campo in NEGOCIO:
        assert f'name="{campo}"' in pagina
    aviso = pagina[pagina.index('id="aviso-publico"'):pagina.index('id="form-negocio"')]
    assert "se publica" in aviso and "NIT" in aviso and "/api/configuracion" in aviso
    assert "negocioGuardado" in admin


# CA7


def test_migracion_0007_amplia_valor_sin_perder_datos(bd_vacia):
    config = configuracion_alembic()
    command.upgrade(config, "0006")
    with engine.begin() as conn:
        categoria = conn.exec_driver_sql("SELECT id FROM categorias WHERE nombre = 'Filtros'").scalar()
        conn.exec_driver_sql("INSERT INTO configuracion (clave, valor) VALUES ('whatsapp_numero', '571234567890')")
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

    columnas = {c["name"]: c for c in inspect(engine).get_columns("configuracion")}
    assert columnas["valor"]["type"].length == 500
    with SessionLocal() as db:
        assert [(a.clave, a.valor) for a in db.scalars(select(Configuracion))] == [
            ("whatsapp_numero", "571234567890")
        ]
        producto = db.scalar(select(Producto))
        assert (producto.nombre, producto.stock) == ("Filtro previo", 4)
        item = db.scalar(select(PedidoItem))
        assert (item.producto_id, item.cantidad, item.subtotal) == (1, 2, 20_000)
