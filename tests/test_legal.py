"""RF-25 · Páginas legales y autorización de datos. Todos los datos son ficticios."""

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import func, select

from app.database import Base, SessionLocal, engine
from app.legal import ENLACES_PIE, TITULOS, URL_SIC, VERSION_PRIVACIDAD, VIGENCIA_PRIVACIDAD
from app.migraciones import configuracion_alembic, migrar_bd
from app.models import Pedido, PedidoItem

ADMIN = {"X-Admin-Token": "token-de-prueba"}  # el token ficticio de conftest.py (RF-5 CA2)

RUTAS = ("/cambios-devoluciones-garantia", "/privacidad", "/terminos")
VENDEDOR = {
    "vendedor_nombre": "Persona de Ejemplo",
    "vendedor_nit": "900.000.000-5",  # ficticio
    "direccion": "Calle Ejemplo 123, Ciudad Ficticia",
    "correo": "contacto@example.com",
}


def guardar_vendedor(client, monkeypatch, datos: dict) -> None:
    """Los datos del vendedor solo se escriben con ADMIN_TOKEN (RF-24 CA9)."""
    monkeypatch.setattr("app.main.ADMIN_TOKEN", "token-de-prueba")
    respuesta = client.patch("/api/configuracion", json=datos, headers={"X-Admin-Token": "token-de-prueba"})
    assert respuesta.status_code == 200


def pedido(client, **cambios) -> dict:
    producto = client.get("/api/productos").json()[0]
    cuerpo = {
        "cliente": "Cliente de Prueba",
        "telefono": "3000000000",
        "items": [{"producto_id": producto["id"], "cantidad": 1}],
        "autoriza_datos": True,
        **cambios,
    }
    return {clave: valor for clave, valor in cuerpo.items() if valor is not ...}


def total_pedidos() -> int:
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(Pedido))


# CA1


@pytest.mark.parametrize("ruta", RUTAS)
def test_pagina_legal_muestra_los_datos_del_vendedor(client, monkeypatch, ruta):
    guardar_vendedor(client, monkeypatch, VENDEDOR)

    respuesta = client.get(ruta)

    assert respuesta.status_code == 200
    assert respuesta.headers["content-type"].startswith("text/html")
    assert f"<h1>{TITULOS[ruta]}</h1>" in respuesta.text
    assert VENDEDOR["correo"] in respuesta.text and VENDEDOR["direccion"] in respuesta.text
    assert "https://wa.me/573000000000" in respuesta.text
    assert "pendiente" not in respuesta.text.lower()


def test_privacidad_y_terminos_identifican_a_quien_vende(client, monkeypatch):
    guardar_vendedor(client, monkeypatch, VENDEDOR)

    for ruta in ("/privacidad", "/terminos"):
        assert VENDEDOR["vendedor_nombre"] in client.get(ruta).text
    assert VENDEDOR["vendedor_nit"] in client.get("/terminos").text
    assert VENDEDOR["vendedor_nit"] not in client.get("/privacidad").text


@pytest.mark.parametrize("ruta", RUTAS)
def test_pagina_legal_escapa_los_datos_y_omite_los_vacios(client, ruta):
    client.patch("/api/configuracion", json={"direccion": "<script>alert(1)</script>"}, headers=ADMIN)

    pagina = client.get(ruta).text

    assert "<script>alert(1)</script>" not in pagina
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in pagina
    for rotulo in ("Nombre completo:", "Razón social:", "NIT:", "Correo:", "Horario:"):
        assert rotulo not in pagina


def test_pagina_legal_inexistente_da_404(client):
    assert client.get("/envios").status_code == 404


# CA2


@pytest.mark.parametrize("ruta", ("/", "/producto/1", "/producto/999999", *RUTAS))
def test_el_pie_enlaza_las_paginas_legales_sin_configuracion(client, ruta):
    pagina = client.get(ruta).text

    assert f'<footer id="pie" class="pie"><div id="pie-datos"></div>{ENLACES_PIE}</footer>' in pagina
    for enlace in (*RUTAS, URL_SIC):
        assert f'href="{enlace}"' in ENLACES_PIE


def test_el_detalle_copia_los_enlaces_legales(client):
    assert 'document.querySelector("#pie .pie-legal").outerHTML' in client.get("/static/js/tienda.js").text


# CA3


def test_sitemap_incluye_las_paginas_legales(client, monkeypatch):
    monkeypatch.setattr("app.main.URL_PUBLICA", "https://tienda.example.com")

    sitemap = client.get("/sitemap.xml").text

    for ruta in ("/cambios-devoluciones-garantia", "/privacidad"):
        assert f"<loc>https://tienda.example.com{ruta}</loc>" in sitemap
    assert "/terminos" not in sitemap  # RF-25 CA11


# CA4


def test_casilla_de_autorizacion_sin_marcar_y_con_enlace(client):
    pagina = client.get("/").text
    formulario = pagina[pagina.index('id="form-pedido"'):pagina.index("</form>")]

    assert '<input name="autoriza_datos" type="checkbox" required>' in formulario
    assert "checked" not in formulario
    assert '<a href="/privacidad" target="_blank" rel="noopener">' in formulario
    assert "autoriza_datos: form.autoriza_datos.checked" in client.get("/static/js/tienda.js").text


# CA5


@pytest.mark.parametrize("valor", [..., False, None, "true", 1, "sí"])
def test_pedido_sin_autorizacion_da_422_en_espanol_sin_cambiar_nada(client, valor):
    cuerpo = pedido(client, autoriza_datos=valor)
    antes = client.get("/api/productos").json()

    respuesta = client.post("/api/pedidos", json=cuerpo)

    assert respuesta.status_code == 422
    assert [e["msg"] for e in respuesta.json()["detail"]] == [
        "Value error, Para hacer el pedido debes autorizar el tratamiento de tus datos"
    ]
    assert total_pedidos() == 0
    assert client.get("/api/productos").json() == antes


# CA6


def test_pedido_guarda_fecha_y_version_de_la_autorizacion(client):
    respuesta = client.post("/api/pedidos", json=pedido(client))

    assert respuesta.status_code == 201
    with SessionLocal() as db:
        guardado = db.get(Pedido, respuesta.json()["id"])
        assert guardado.autorizacion_version == VERSION_PRIVACIDAD
        assert abs((guardado.autorizacion_en - guardado.creado_en).total_seconds()) < 5
    assert f"Versión {VERSION_PRIVACIDAD} de esta política" in client.get("/privacidad").text


# CA7


def test_migracion_0008_deja_sin_autorizacion_los_pedidos_anteriores(bd_vacia):
    command.upgrade(configuracion_alembic(), "0007")
    with engine.begin() as conn:
        categoria = conn.exec_driver_sql("SELECT id FROM categorias WHERE nombre = 'Filtros'").scalar()
        conn.exec_driver_sql(
            "INSERT INTO productos (id, nombre, categoria_id, descripcion, precio, stock, imagen_url, activo) "
            f"VALUES (1, 'Filtro previo', {categoria}, 'x', 10000, 4, 'https://example.com/1.png', 1)"
        )
        conn.exec_driver_sql(
            "INSERT INTO pedidos (id, cliente, telefono, total, creado_en) "
            "VALUES (1, 'Cliente anterior', '3000000000', 20000, '2026-01-01 00:00:00')"
        )
        conn.exec_driver_sql(
            "INSERT INTO pedido_items (pedido_id, producto_id, nombre, precio_unitario, cantidad, subtotal) "
            "VALUES (1, 1, 'Filtro previo', 10000, 2, 20000)"
        )

    migrar_bd()

    with SessionLocal() as db:
        anterior = db.get(Pedido, 1)
        assert (anterior.cliente, anterior.total) == ("Cliente anterior", 20_000)
        assert (anterior.autorizacion_en, anterior.autorizacion_version) == (None, None)
        item = db.scalar(select(PedidoItem))
        assert (item.pedido_id, item.cantidad, item.subtotal) == (1, 2, 20_000)
    with engine.connect() as conn:
        assert compare_metadata(MigrationContext.configure(conn), Base.metadata) == []


def test_privacidad_muestra_la_fecha_de_vigencia(client):
    pagina = client.get("/privacidad").text

    assert f"Versión {VERSION_PRIVACIDAD} de esta política, en vigencia desde el {VIGENCIA_PRIVACIDAD}." in pagina


def test_revocar_y_entrega_sin_plazo_pactado_siguen_la_norma(client):
    privacidad = " ".join(client.get("/privacidad").text.split())
    cambios = " ".join(client.get("/cambios-devoluciones-garantia").text.split())

    assert "No procede cuando tengas un deber legal o contractual de permanecer en la base de datos." in privacidad
    assert (
        "supera el plazo pactado o, si no se pactó, treinta (30) días calendario desde el día siguiente a tu pedido"
        in cambios
    )


# CA8, CA9 y CA10: lo que cada texto debe decir (y lo que no)


@pytest.mark.parametrize(
    ("ruta", "frases"),
    [
        ("/cambios-devoluciones-garantia", [
            "cinco (5) días hábiles", "los pagas tú", "quince (15) días calendario", "Los bienes perecederos",
            "un año para productos nuevos", "quince (15) días hábiles", "No ofrecemos cambios ni garantías distintos",
            URL_SIC,
        ]),
        ("/privacidad", [
            "tu <strong>nombre</strong> y tu <strong>teléfono</strong>", "solo los ve la persona dueña", "WhatsApp",
            "Google Fonts", "jsDelivr", "Oracle Cloud", "Plazos propuestos, que pueden cambiar", "6 meses",
            "diez (10) días hábiles", "quince (15) días\n  hábiles", "https://www.sic.gov.co/",
        ]),
        ("/terminos", [
            "Vende una persona natural", "recoger allí tu pedido", "también los festivos", "Nequi o llave",
        ]),
    ],
)
def test_contenido_de_las_paginas_legales(client, ruta, frases):
    pagina = client.get(ruta).text

    for frase in frases:
        assert frase in pagina
    texto = pagina.lower()
    for prohibida in ("transportadora", "costo de envío", "automátic", "planta", "animal"):
        assert prohibida not in texto
