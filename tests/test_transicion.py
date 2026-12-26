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


def test_la_caja_la_foto_y_los_textos_llevan_el_mismo_nombre_en_los_dos_extremos(js):
    tarjeta, ficha = funcion(js, "piezasDeTarjeta"), funcion(js, "piezasDeFicha")
    for nombre in ("ficha-caja", "foto-fondo", "foto-producto", "texto-categoria", "texto-descripcion",
                   "texto-precio", "texto-stock"):
        assert f'"{nombre}":' in tarjeta and f'"{nombre}":' in ficha
    assert "`nombre-${i}`" in tarjeta and "`nombre-${i}`" in ficha
    # La caja se nombra entera: es la tarjeta en un extremo y el panel de la ficha en el otro.
    assert '"ficha-caja": tarjeta,' in tarjeta
    assert '"ficha-caja": $("detalle-contenido"),' in ficha
    abrir, cerrar = funcion(js, "mostrarDetalle"), funcion(js, "ocultarDetalle")
    assert abrir.index("marcarTarjeta(") < abrir.index("marcarFicha()")
    assert cerrar.index("marcarFicha()") < cerrar.index("marcarTarjeta(")
    # Antes de nombrar el otro extremo se quita el anterior: dos iguales anulan la transición.
    for cuerpo in (abrir, cerrar):
        assert cuerpo.index("quitarNombres();") < cuerpo.rindex("classList.replace(")
        assert "if (!animado || !tarjeta) return;" in cuerpo  # tarjeta fuera de la vista: solo se desvanece


def test_no_se_ve_otra_copia_de_la_tarjeta(js, css):
    """Su sitio queda vacío mientras es la ficha, y vuelve a verse siempre que se cierra."""
    assert ".tarjeta[data-en-ficha] { visibility: hidden; }" in css
    assert 'tarjeta.dataset.enFicha = "";' in funcion(js, "mostrarDetalle")
    cerrar = funcion(js, "ocultarDetalle")
    assert cerrar.index('tarjeta.dataset.enFicha = "";') < cerrar.index("soltarTarjeta();")
    assert cerrar.index("soltarTarjeta();") < cerrar.index("if (!animado || !tarjeta) return;")


def test_lo_que_solo_esta_en_un_extremo_viaja_con_la_caja_o_con_la_foto(js):
    inicio = js.index("const ANCLAS = {")
    anclas = js[inicio:js.index("};", inicio)]
    for nombre in ("tarjeta-boton", "ficha-anterior", "ficha-siguiente", "ficha-indicador", "ficha-cerrar"):
        assert f'"{nombre}": [' in anclas


def test_lo_que_no_cabe_del_nombre_en_la_tarjeta_viaja_con_el_nombre(js):
    """Anclado a la esquina de la caja pisaba el precio y se salía de ella."""
    colocar = funcion(js, "colocarSinPareja")
    assert "const escala = destino.height / primero.height;" in colocar
    assert colocar.index("soloFicha.add(nombre);") < colocar.index("ANCLAS[nombre]")
    # Solo se ve con la ficha casi a su tamaño, y el paso de cambio de línea no lo vuelve a mostrar.
    desviar = funcion(js, "desviarTextos")
    assert "[[0, 0], [0.85, 0], [0.97, 1], [1, 1]]" in desviar and "[[0, 1], [0.1, 0], [1, 0]]" in desviar
    assert "!soloFicha.has(trozo)" in desviar


def test_todas_las_piezas_se_mueven_por_la_misma_via(js, css):
    """Unas en el compositor y otras en el hilo principal se separaban: la X salía de la caja."""
    assert "::view-transition-group(*) { animation-name: none; }" in css
    mover = funcion(js, "moverPiezas")
    assert mover.count(".animate(") == 1 and js.count("pseudoElement:") == 1
    # outline-offset no se puede animar en el compositor y va en todos los cuadros de todas las piezas.
    assert "const cuadro = { offset: p, outlineOffset: `${p}px` };" in mover


def test_los_textos_pasan_por_detras_de_la_foto(css):
    assert "::view-transition-group(foto-fondo), ::view-transition-group(foto-producto) { z-index: 1; }" in css


def test_la_ficha_se_prepara_con_el_primer_catalogo(js):
    """Tailwind crea los estilos al ver las clases: al abrirla, saldría tarde y a medio maquetar."""
    cargar = funcion(js, "cargarProductos")
    assert cargar.index("renderCatalogo();") < cargar.index("prepararFicha();")
    preparar = funcion(js, "prepararFicha")
    assert "if (fichaPreparada || productoEnDetalle" in preparar and "productoEnDetalle = null;" in preparar


def test_al_terminar_no_quedan_nombres_ni_movimientos(js):
    """Un movimiento sin cancelar se sumaba al de la siguiente transición."""
    terminar = funcion(js, "terminarTransicion")
    assert "movimiento.cancel();" in terminar and "quitarNombres();" in terminar and "unirNombres();" in terminar
    assert "nombre.textContent = nombre.textContent;" in funcion(js, "unirNombres")
    # La respuesta que llega a media animación no quita los nombres ni repinta el nombre en trozos.
    actualizar = funcion(js, "actualizarDetalle")
    assert 'name === "style" || name === "data-transicion" || name === "data-partido"' in actualizar
    assert '"partido" in actual.dataset ? "textContent" : "innerHTML"' in actualizar


def test_dura_entre_200_y_300_ms(js, css):
    inicio = css.index("::view-transition-group(*)")
    bloque = css[inicio:css.index("/* Confirmación de la eliminación", inicio)]
    duraciones = [int(ms) for ms in re.findall(r"(\d+)ms", bloque)]
    assert duraciones and all(200 <= ms <= 300 for ms in duraciones)
    # El navegador tarda algo más de lo nominal: con 280 ms pasaba de 300.
    nominal = int(re.search(r"const DURACION_MS = (\d+);", js).group(1))
    assert 200 <= nominal <= 250 and max(duraciones) == nominal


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
