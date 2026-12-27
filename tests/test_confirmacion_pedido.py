"""RF-9 CA4 y CA8 · Confirmación tras guardar un pedido, y el carrito mientras se guarda. Datos ficticios."""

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
    cuerpo = funcion(js, "pintarConfirmacion")
    assert "`Pedido #${pedido.id} guardado`" in cuerpo
    assert "escaparHTML(i.nombre)" in cuerpo and "${i.cantidad}" in cuerpo
    assert "cop(pedido.total)" in cuerpo
    assert '$("confirmacion-whatsapp").href = pedido.whatsapp_url;' in cuerpo
    mostrar = funcion(js, "mostrarConfirmacion")
    assert mostrar.index("ponerConfirmacion(") < mostrar.index("abrirCarrito(true);") < mostrar.index('$("confirmacion-titulo").focus(')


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
    assert "mostrarConfirmacion(pedido, directa);" in exito
    assert "ventana?.close();" in error and "error.textContent = err.message;" in error
    # CA8: tampoco se quita nada del carrito, y este se abre para que se vea el error.
    assert "abrirCarrito(true);" in error
    for cambio in ("onfirmacion(", "form.reset()", "estado.carrito", "quitarEnviado("):
        assert cambio not in error


def test_solo_se_quita_al_descartarla_o_agregar_un_producto(js):
    assert js.count('ponerConfirmacion("carrito", null)') == 2
    assert "estado.confirmaciones.carrito" not in js
    agregar = funcion(js, "agregarAlCarrito")
    assert agregar.index("return;") < agregar.index('ponerConfirmacion("carrito", null)')  # sin stock no se agrega nada
    descartar = js[js.index('$("confirmacion-seguir").addEventListener'):]
    assert 'ponerConfirmacion("carrito", null)' in descartar[:descartar.index("});")]
    # Ni el repintado del carrito tras cargarProductos() ni cerrar el panel la tocan.
    for nombre in ("renderCarrito", "guardarCarrito", "sincronizarCarrito", "abrirCarrito"):
        assert "onfirmacion" not in funcion(js, nombre)


def test_la_confirmacion_no_se_guarda_en_el_navegador(js):
    """whatsapp_url lleva el nombre y el teléfono del cliente."""
    assert re.findall(r"(?:local|session)Storage\.setItem\([^;]*;", js) == [
        "localStorage.setItem(CLAVE_CARRITO, JSON.stringify(estado.carrito));"
    ]


# ---------- CA8: mientras se guarda ----------


def test_un_segundo_envio_se_descarta_antes_de_abrir_otra_pestana(js):
    cuerpo = funcion(js, "finalizarPedido")
    guarda = cuerpo.index("if (estado.enviando) return;")
    marca = cuerpo.index("estado.enviando = Object.fromEntries(")
    assert guarda < cuerpo.index("window.open(") < marca < cuerpo.index('api("/api/pedidos"')
    # Se restablece siempre, también si falla la red, y antes de volver a sincronizar el carrito.
    final = cuerpo.split("} finally {")[1]
    assert final.index("estado.enviando = null;") < final.index("renderCarrito();") < final.index("refrescarTrasPedido();")
    assert js.count("estado.enviando = ") == 2


def test_repintar_el_carrito_no_reactiva_el_envio_ni_las_cantidades(js):
    cuerpo = funcion(js, "renderCarrito")
    assert '$("btn-finalizar").disabled = estado.enviando || contarUnidades(items) === 0;' in cuerpo
    assert '"Guardando pedido…"' in cuerpo
    assert "const bloquearCantidad = estado.enviando && (!usaV1 || directa);" in cuerpo
    assert '${bloquearCantidad || (directa && i.cantidad <= 1) ? "disabled" : ""}>−' in cuerpo
    assert '${bloquearCantidad || i.cantidad >= (directa ? topeDirecta(i) : i.stock) ? "disabled" : ""}>+' in cuerpo
    assert "if (estado.enviando && (!usaV1 || estado.panelDirecta)) return;" in funcion(js, "cambiarCantidad")
    assert "if (estado.enviando) return;" in funcion(js, "sincronizarCarrito")


@pytest.mark.parametrize("ruta", ("/", "/producto/1"))
def test_el_texto_del_boton_se_puede_cambiar_sin_perder_el_icono(client, ruta):
    assert '<span id="texto-finalizar">Finalizar pedido por WhatsApp</span>' in client.get(ruta).text


def test_con_el_stock_ya_descontado_lo_enviado_no_cuenta_dos_veces(js):
    cuerpo = funcion(js, "agregarAlCarrito")
    assert "producto.stock <= enviado.stock - enviado.cantidad" in cuerpo
    assert "if (actual + aparte - (descontado ? enviado.cantidad : 0) >= producto.stock) {" in cuerpo
    assert "const aparte = enviado && estado.directa ? enviado.cantidad : 0;" in cuerpo  # RF-34: no está en el carrito


def test_al_guardarse_solo_se_quita_lo_enviado(js):
    assert "quitarEnviado(items);" in funcion(js, "finalizarPedido")
    assert "item.cantidad -= cantidad;" in funcion(js, "quitarEnviado")
    assert "estado.carrito = " not in js  # nada vacía el carrito entero
    # El sobrante se ajusta con el catálogo completo, aunque haya un filtro puesto.
    refresco = funcion(js, "refrescarTrasPedido")
    assert refresco.index('pedirProductos("").then(') < refresco.index("sincronizarCarrito(productos, true);")
