"""RF-9 CA4 · Confirmación en el panel del carrito tras guardar un pedido. Datos ficticios."""

import re

import pytest


def seccion(pagina: str) -> str:
    inicio = pagina.index('<section id="confirmacion"')
    return pagina[inicio:pagina.index("</section>", inicio)]


def funcion(js: str, nombre: str) -> str:
    """Cuerpo de una función de primer nivel de tienda.js."""
    inicio = js.index(f"function {nombre}(")
    return js[inicio:js.index("\n}", inicio)]


@pytest.fixture
def js(client) -> str:
    return client.get("/static/js/tienda.js").text.replace("\r\n", "\n")


@pytest.mark.parametrize("ruta", ("/", "/producto/1"))
def test_textos_de_la_confirmacion(client, ruta):
    pagina = client.get(ruta).text
    html = seccion(pagina)
    assert '<section id="confirmacion" class="confirmacion hidden"' in html  # oculta hasta que haya pedido
    assert "Falta un paso: envía el mensaje en WhatsApp para que podamos confirmarlo." in html
    assert re.search(r'<a id="confirmacion-whatsapp" target="_blank" rel="noopener" class="btn btn-primario[^>]*>Abrir WhatsApp</a>', html)
    assert re.search(r'<button id="confirmacion-seguir" type="button" class="btn btn-secundario[^>]*>Seguir viendo productos</button>', html)
    # Dentro del panel del carrito y fuera del formulario.
    assert pagina.index("</form>") < pagina.index('id="confirmacion"') < pagina.index("</aside>")


def test_la_confirmacion_muestra_numero_productos_y_total(js):
    cuerpo = funcion(js, "mostrarConfirmacion")
    assert "`Pedido #${pedido.id} guardado`" in cuerpo
    assert "escaparHTML(i.nombre)" in cuerpo and "${i.cantidad}" in cuerpo
    assert "cop(pedido.total)" in cuerpo
    assert '$("confirmacion-whatsapp").href = pedido.whatsapp_url;' in cuerpo
    assert '$("confirmacion-titulo").focus(' in cuerpo


def test_con_la_pestana_bloqueada_la_tienda_no_navega(js):
    cuerpo = funcion(js, "finalizarPedido")
    assert "if (ventana) ventana.location.href = pedido.whatsapp_url;" in cuerpo
    # La única navegación es la de la pestaña nueva, nunca la de la tienda.
    assert re.findall(r"[\w.]*location(?:\.href)?\s*=[^=]", js) == ["ventana.location.href = "]
    assert not re.search(r"location\.(assign|replace)\(", js)
    # La pestaña se abre antes de la petición, o el navegador la bloquearía siempre.
    assert cuerpo.index('window.open("", "_blank")') < cuerpo.index('api("/api/pedidos"')


def test_si_el_servidor_rechaza_el_pedido_no_hay_confirmacion(js):
    exito, error = funcion(js, "finalizarPedido").split("} catch (err) {")
    assert "mostrarConfirmacion(pedido);" in exito
    assert "ventana?.close();" in error and "error.textContent = err.message;" in error
    for cambio in ("onfirmacion(", "form.reset()", "estado.carrito = {}", "abrirCarrito("):
        assert cambio not in error


def test_solo_se_quita_al_descartarla_o_agregar_un_producto(js):
    assert js.count("verConfirmacion(false)") == 2
    agregar = funcion(js, "agregarAlCarrito")
    assert agregar.index("return;") < agregar.index("verConfirmacion(false)")  # sin stock no se agrega nada
    descartar = js[js.index('$("confirmacion-seguir").addEventListener'):]
    assert "verConfirmacion(false)" in descartar[:descartar.index("});")]
    # Ni el repintado del carrito tras cargarProductos() ni cerrar el panel la tocan.
    for nombre in ("renderCarrito", "guardarCarrito", "sincronizarCarrito", "abrirCarrito"):
        assert "onfirmacion" not in funcion(js, nombre)


def test_la_confirmacion_no_se_guarda_en_el_navegador(js):
    """whatsapp_url lleva el nombre y el teléfono del cliente."""
    assert re.findall(r"(?:local|session)Storage\.setItem\([^;]*;", js) == [
        "localStorage.setItem(CLAVE_CARRITO, JSON.stringify(estado.carrito));"
    ]
