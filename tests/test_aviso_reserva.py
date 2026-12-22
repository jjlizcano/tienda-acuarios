"""RF-26 CA9 y RF-25 CA12 · Aviso de la reserva de 12 horas y la caducidad del pedido. Datos ficticios."""

import re
from datetime import timedelta

import pytest

from app import pedidos
from app.config import STATIC_DIR
from app.legal import plazo_reserva

AVISO_CARRITO = (
    "Reservamos tus productos durante <span data-plazo-reserva>{plazo}</span>. Si en ese tiempo no confirmamos "
    "el pedido contigo por WhatsApp, caduca y los productos vuelven a estar disponibles."
)
TIENDA = ("/", "/producto/1")  # las dos rutas que sirven static/index.html (plantilla_tienda)


def formulario(pagina: str) -> str:
    return pagina[pagina.index('id="form-pedido"'):pagina.index("</form>")]


@pytest.mark.parametrize("ruta", TIENDA)
def test_el_carrito_avisa_de_la_reserva_y_la_caducidad(client, ruta):
    respuesta = client.get(ruta)
    assert respuesta.status_code == 200
    form = formulario(respuesta.text)

    assert AVISO_CARRITO.format(plazo="12 horas") in form
    # Antes del botón de enviar, fuera de la casilla de autorización y sin cambiar su texto (RF-25 CA4).
    assert form.index('id="aviso-reserva"') < form.index('id="btn-finalizar"')
    casilla = form[form.index('<label class="autorizacion">'):]
    casilla = casilla[:casilla.index("</label>")]
    assert "Reservamos" not in casilla
    assert "Autorizo el tratamiento de mi nombre y teléfono para gestionar mi pedido" in casilla
    assert "se cancela solo" not in respuesta.text


def test_el_aviso_esta_escrito_en_el_html_sin_marcadores(client):
    """Sin JS ni /api/configuracion el aviso ya está en el HTML, y con el plazo vigente (no un marcador)."""
    crudo = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    assert AVISO_CARRITO.format(plazo=plazo_reserva()) in crudo
    for ruta in TIENDA:
        pagina = client.get(ruta).text
        assert re.findall(r"<span data-plazo-reserva>([^<]*)</span>", pagina) == ["12 horas"]
        assert "{" not in formulario(pagina)


def test_terminos_explica_la_reserva_y_la_caducidad(client):
    pagina = client.get("/terminos").text
    seccion = pagina[pagina.index("<h2>Cómo se hace un pedido</h2>"):pagina.index("<h2>Local y recogida</h2>")]

    assert "reservamos los productos durante 12 horas" in seccion
    assert "el pedido caduca y los productos vuelven a estar disponibles" in seccion
    assert "se cancela" not in seccion


@pytest.mark.parametrize(("plazo", "texto"), [
    (timedelta(hours=24), "24 horas"),
    (timedelta(hours=1), "1 hora"),
    (timedelta(minutes=90), "90 minutos"),
])
def test_los_textos_salen_del_plazo_de_caducidad(client, monkeypatch, plazo, texto):
    monkeypatch.setattr(pedidos, "PLAZO_PENDIENTE", plazo)

    assert plazo_reserva() == texto
    for ruta in TIENDA:
        form = formulario(client.get(ruta).text)
        assert AVISO_CARRITO.format(plazo=texto) in form
        assert "12 horas" not in form
    terminos = client.get("/terminos").text
    assert f"reservamos los productos durante {texto}." in terminos
    assert "12 horas" not in terminos


def test_el_plazo_vigente_es_de_12_horas():
    assert pedidos.PLAZO_PENDIENTE == timedelta(hours=12)
    assert plazo_reserva() == "12 horas"
