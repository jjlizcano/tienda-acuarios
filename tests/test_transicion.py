"""RF-30 · Transición de la tarjeta a la ficha.

Los tests no ejecutan JavaScript: fijan cómo está escrito. El comportamiento se comprueba en el navegador.
"""

import re

import pytest


def texto(client, ruta: str) -> str:
    return client.get(ruta).text.replace("\r\n", "\n")


@pytest.fixture
def js(client) -> str:
    return texto(client, "/static/js/tienda.js")


@pytest.fixture
def css(client) -> str:
    return texto(client, "/static/css/app.css")


def funcion(js: str, nombre: str) -> str:
    inicio = js.index(f"function {nombre}(")
    return js[inicio:js.index("\n}\n", inicio)]


def test_la_foto_lleva_el_mismo_nombre_en_la_tarjeta_y_en_la_ficha(js):
    abrir, cerrar = funcion(js, "mostrarDetalle"), funcion(js, "ocultarDetalle")
    assert 'nombrar(tarjeta.foto, "foto-producto")' in abrir
    assert 'nombrar($("galeria-foto"), "foto-producto")' in abrir
    assert 'nombrar($("galeria-foto"), "foto-producto")' in cerrar
    assert 'nombrar(tarjeta.foto, "foto-producto")' in cerrar
    # Antes de nombrar el otro extremo se quita el anterior: dos iguales anulan la transición.
    for cuerpo in (abrir, cerrar):
        assert cuerpo.index("quitarNombres();") < cuerpo.index("classList.replace(")
    # Sin la tarjeta a la vista (o sin la foto de la ficha) no se nombra nada: solo se desvanece.
    assert "if (tarjeta.tapada === null) return;" in abrir and "if (tarjeta.tapada === null) return;" in cerrar


def test_dura_entre_200_y_300_ms(css):
    inicio = css.index("::view-transition-group(*)")
    bloque = css[inicio:css.index("@keyframes", inicio)]
    duraciones = [int(ms) for ms in re.findall(r"(\d+)ms", bloque[:bloque.index(".transicion-ficha")])]
    assert duraciones and all(200 <= ms <= 300 for ms in duraciones)


def test_sin_soporte_con_menos_movimiento_o_entrada_directa_no_se_anima(js):
    puede = funcion(js, "puedeAnimar")
    assert "document.startViewTransition" in puede
    assert "(prefers-reduced-motion: reduce)" in puede
    assert '&& $("carrito").classList.contains("translate-x-full");' in puede
    assert "if (!animar || !puedeAnimar()) {\n    cambiar(false);" in funcion(js, "conTransicion")
    assert "abrirDetalle(idProductoEnRuta(), false, false)" in js


def test_el_toque_no_espera_a_la_animacion_ni_a_la_respuesta(js):
    limite = int(re.search(r"const LIMITE_TRANSICION_MS = (\d+);", js).group(1))
    assert limite < 100
    transicion = funcion(js, "conTransicion")
    assert "aplicar();\n    actual.skipTransition();\n  }, LIMITE_TRANSICION_MS);" in transicion
    assert "actual.ready.catch(" in transicion  # saltarla no deja un error en consola
    abrir = funcion(js, "abrirDetalle")
    assert abrir.index("mostrarDetalle(animar);") < abrir.index("await api(")
    assert abrir.index("history.pushState") < abrir.index("await api(")


def test_un_segundo_toque_o_atras_no_deja_la_ficha_a_medias(js):
    assert "if (desdeCatalogo && fichaAbierta) return;" in funcion(js, "abrirDetalle")
    assert "if (!volviendo) history.back();" in funcion(js, "cerrarDetalle")
    assert "terminarTransicion();" in funcion(js, "ocultarDetalle")
    assert "cambioPendiente?.();" in funcion(js, "terminarTransicion")
    # La ficha cuenta como abierta desde que se pide, antes de que la transición toque el DOM.
    abrir = funcion(js, "mostrarDetalle")
    assert abrir.index("fichaAbierta = true;") < abrir.index("conTransicion(")
    # El segundo clic de un doble clic cae en el fondo y no cierra lo recién abierto.
    assert "const fondo = e.target === e.currentTarget && e.detail < 2;" in js


def test_ver_carrito_abre_el_carrito_antes_de_cerrar_la_ficha(js):
    """Al revés, en la entrada directa el cierre animaba la foto por encima del carrito."""
    inicio = js.index('if (e.target.closest("[data-ver-carrito]"))')
    bloque = js[inicio:js.index("}", inicio)]
    assert bloque.index("abrirCarrito(true);") < bloque.index("cerrarDetalle();")


def test_la_foto_nueva_de_la_respuesta_entra_con_el_fundido(js):
    """Asignar el HTML dejaba el marco vacío mientras cargaba la foto."""
    actualizar = funcion(js, "actualizarDetalle")
    assert "if (fotoDetalleHTML() !== fotoAnterior) fundirFoto(fotoDetalleHTML());" in actualizar
    assert '$("galeria-foto").innerHTML' not in actualizar


def test_si_lo_enfocado_desaparece_o_se_deshabilita_el_foco_va_a_la_x(js):
    actualizar = funcion(js, "actualizarDetalle")
    assert "(!enfocado.isConnected || enfocado.disabled)" in actualizar
    assert 'querySelector("[data-cerrar-detalle]").focus({ preventScroll: true })' in actualizar


def test_si_el_producto_ya_no_existe_la_ficha_abierta_se_cierra_con_el_aviso(js):
    error = funcion(js, "abrirDetalle").split("} catch (err) {")[1]
    assert error.index("mostrarToast(`Producto no disponible: ${err.message}`") < error.index("cerrarDetalle()")


def test_la_respuesta_pone_al_dia_sin_repintar_la_ficha(js):
    actualizar = funcion(js, "actualizarDetalle")
    assert "innerHTML = borrador" not in actualizar and ".focus()" not in actualizar
    ficha = funcion(js, "renderDetalle")
    for dato in ("categoria", "nombre", "descripcion", "precio", "stock", "agregar", "whatsapp", "pie"):
        assert f'data-dato="{dato}"' in ficha
    assert "renderDetalle()" not in funcion(js, "cargarConfiguracion")


def test_el_boton_de_carrito_de_la_tarjeta_no_abre_la_ficha(js):
    inicio = js.index('$("catalogo").addEventListener("click"')
    clic = js[inicio:js.index("\n});", inicio)]
    assert clic.count("abrirDetalle(") == 1
    assert clic.index("abrirDetalle(") < clic.index('closest("[data-agregar]")')
