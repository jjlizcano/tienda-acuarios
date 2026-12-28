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


def test_la_caja_y_la_foto_llevan_el_mismo_nombre_en_los_dos_extremos(js):
    tarjeta, ficha = funcion(js, "piezasDeTarjeta"), funcion(js, "piezasDeFicha")
    for nombre in ("ficha-caja", "foto-fondo", "foto-producto"):
        assert f'"{nombre}":' in tarjeta and f'"{nombre}":' in ficha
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


def test_los_textos_no_viajan_van_dentro_de_la_caja(js, css):
    """Pieza a pieza se cruzaban entre sí y con los botones: van en la imagen de la caja, que los recorta."""
    piezas = funcion(js, "piezasDeTarjeta") + funcion(js, "piezasDeFicha")
    for texto_suelto in (".meta", "h3", ".descripcion-tarjeta", ".precio", ".stock", "data-dato"):
        assert texto_suelto not in piezas
    inicio = css.index("::view-transition-image-pair(ficha-caja)")
    assert "overflow: hidden;" in css[inicio:css.index("}", inicio)]
    # A lo ancho y con su alto natural: no se estiran.
    inicio = css.index("::view-transition-old(ficha-caja), ::view-transition-new(ficha-caja) {")
    contenido = css[inicio:css.index("}", inicio)]
    assert "width: 100%;" in contenido and "height: auto;" in contenido


def test_un_contenido_deja_su_sitio_al_otro_sin_verse_los_dos_ni_quedar_vacia(js):
    def lista(nombre):
        return [v.strip() for v in re.search(rf"const {nombre} = \[(.+)\];", js).group(1).split(",")]

    tarjeta, ficha = lista("OPACIDAD_TARJETA"), lista("OPACIDAD_FICHA")
    assert len(lista("PASOS")) == len(tarjeta) == len(ficha)
    assert all("0" in par for par in zip(tarjeta, ficha))  # nunca dobles
    # Tampoco queda la caja solo con la foto: el cambio es de golpe y a media opacidad.
    relevo = lista("PASOS").index("RELEVO")
    assert lista("PASOS")[relevo + 1] == "RELEVO"
    assert (ficha[relevo], tarjeta[relevo + 1]) == ("0", "0")
    assert tarjeta[relevo] == ficha[relevo + 1] and 0.3 <= float(tarjeta[relevo]) <= 0.5
    assert (tarjeta[0], tarjeta[-1], ficha[0], ficha[-1]) == ("1", "0", "0", "1")


def test_la_foto_no_tapa_los_textos_de_la_ficha(js):
    """En línea recta crecía más deprisa que la ficha y, en escritorio, tapaba el borde de los textos."""
    mover = funcion(js, "moverPiezas")
    assert "llevarCon(ficha.cajas.get(nombre), cajaFicha, cajaEn(p))" in mover
    assert "enFicha(nombre, RELEVO), p / RELEVO) : enFicha(nombre, p));" in mover


def test_si_se_cierra_viendo_otra_foto_no_se_ven_las_dos(js):
    """La nueva va encima de la anterior: con otra proporción, la de debajo asomaba."""
    assert 'foto: piezas["foto-producto"]?.src,' in funcion(js, "marcarPiezas")
    mover = funcion(js, "moverPiezas")
    relevo = mover[mover.index("if (tarjeta.foto !== ficha.foto) {"):]
    assert "`::view-transition-${deFicha}(foto-producto)`, (p, i) => ({ opacity: OPACIDAD_FICHA[i] })" in relevo
    assert "`::view-transition-${deTarjeta}(foto-producto)`, (p, i) => ({ opacity: OPACIDAD_TARJETA[i] })" in relevo


def test_no_se_ve_otra_copia_de_la_tarjeta(js, css):
    """Su sitio queda vacío mientras es la ficha, y vuelve a verse siempre que se cierra."""
    assert ".tarjeta[data-en-ficha] { visibility: hidden; }" in css
    assert 'tarjeta.dataset.enFicha = "";' in funcion(js, "mostrarDetalle")
    cerrar = funcion(js, "ocultarDetalle")
    assert cerrar.index('tarjeta.dataset.enFicha = "";') < cerrar.index("soltarTarjeta();")
    assert cerrar.index("soltarTarjeta();") < cerrar.index("if (!animado || !tarjeta) return;")


def test_los_controles_van_con_su_contenido_por_encima_de_la_foto(js, css):
    tarjeta, ficha = funcion(js, "piezasDeTarjeta"), funcion(js, "piezasDeFicha")
    assert '"tarjeta-boton":' in tarjeta
    for nombre in ("ficha-anterior", "ficha-siguiente", "ficha-indicador", "ficha-cerrar"):
        assert f'"{nombre}":' in ficha and f"::view-transition-group({nombre})" in css
    assert "(enUna ? OPACIDAD_TARJETA : OPACIDAD_FICHA)[i]" in funcion(js, "moverPiezas")


def test_todas_las_piezas_se_mueven_por_la_misma_via(js, css):
    """Unas en el compositor y otras en el hilo principal se separaban: la X salía de la caja."""
    mover = funcion(js, "moverPiezas")
    assert mover.count("new KeyframeEffect(") == 1 and js.count("pseudoElement,\n") == 1
    # outline-offset no se puede animar en el compositor y va en todos los cuadros de todas las piezas.
    assert "return { offset, outlineOffset: `${offset}px`, ...cuadroEn(p, i, offset === 1) };" in mover


def test_cada_cuadro_cuesta_poco(js, css):
    """Con la CPU frenada, animate() recalculaba los estilos por cada pieza y las imágenes heredaban de su grupo."""
    mover = funcion(js, "moverPiezas")
    assert ".animate(" not in mover
    assert mover.index("new Animation(efecto)") < mover.index("movimiento.play()")
    assert ("::view-transition-group(*), ::view-transition-image-pair(*), ::view-transition-old(*), "
            "::view-transition-new(*) { animation: none; }") in css


def test_la_ficha_se_prepara_con_el_primer_catalogo(js):
    """Tailwind crea los estilos al ver las clases: al abrirla, saldría tarde y a medio maquetar."""
    cargar = funcion(js, "cargarProductos")
    assert cargar.index("renderCatalogo();") < cargar.index("prepararFicha();")
    preparar = funcion(js, "prepararFicha")
    assert "if (fichaPreparada || productoEnDetalle" in preparar and "productoEnDetalle = null;" in preparar


def test_al_terminar_no_quedan_nombres_ni_movimientos(js):
    """Un movimiento sin cancelar se sumaba al de la siguiente transición."""
    terminar = funcion(js, "terminarTransicion")
    assert "movimiento.cancel();" in terminar and "quitarNombres();" in terminar


def test_dura_entre_200_y_300_ms(js, css):
    inicio = css.index("::view-transition-group(*)")
    bloque = css[inicio:css.index("/* Confirmación de la eliminación", inicio)]
    duraciones = [int(ms) for ms in re.findall(r"(\d+)ms", bloque)]
    assert duraciones and all(200 <= ms <= 300 for ms in duraciones)
    # El navegador tarda algo más de lo nominal: con 280 ms pasaba de 300.
    nominal = int(re.search(r"const DURACION_MS = (\d+);", js).group(1))
    assert 200 <= nominal <= 250 and max(duraciones) <= nominal


def test_sin_soporte_con_menos_movimiento_o_entrada_directa_no_se_anima(js):
    puede = funcion(js, "puedeAnimar")
    assert "document.startViewTransition" in puede
    assert "(prefers-reduced-motion: reduce)" in puede
    assert '&& $("carrito").classList.contains("translate-x-full");' in puede
    assert "if (!animar || !puedeAnimar()) {\n    cambiar(false);" in funcion(js, "conTransicion")
    assert "abrirDetalle(idProductoEnRuta(), false, false)" in js


def test_si_vence_la_captura_se_mueve_la_caja_al_abrir_y_al_cerrar(js):
    transicion = funcion(js, "conTransicion")
    assert "let vencido = false;" in transicion
    assert "return cambiar(true, vencido);" in transicion
    assert "vencido = true;\n    aplicar();\n    actual.skipTransition();" in transicion
    for nombre in ("mostrarDetalle", "ocultarDetalle"):
        assert "if (vencido) return moverPiezas(desde, hasta, true);" in funcion(js, nombre)
    assert "if (sinCaptura) return moverCaja(hasta.elemento" in funcion(js, "moverPiezas")
    mover = funcion(js, "moverCaja")
    assert mover.index("if (!puedeAnimar()) return;") < mover.index("nodo.animate(")
    assert "sitio.width / origen.width" in mover
    assert "duration: DURACION_MS" in mover
    assert "movimientoCaja?.cancel();" in funcion(js, "terminarTransicion")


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
