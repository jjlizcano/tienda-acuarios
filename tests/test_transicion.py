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
    for cuerpo in (abrir, cerrar):
        assert "if (!tarjeta) return fundirFicha(" in cuerpo
        assert "moverPiezas(desde, hasta);" in cuerpo
    fundir = funcion(js, "fundirFicha")
    assert "fichaAbierta ? [0, 1] : [1, 0]" in fundir
    assert "copiaInerte(detalle)" in fundir and "capa.remove()" in fundir


def test_los_textos_no_viajan_van_dentro_de_la_caja(js, css):
    """Pieza a pieza se cruzaban entre sí y con los botones: van en la imagen de la caja, que los recorta."""
    piezas = funcion(js, "piezasDeTarjeta") + funcion(js, "piezasDeFicha")
    for texto_suelto in (".meta", "h3", ".descripcion-tarjeta", ".precio", ".stock", "data-dato"):
        assert texto_suelto not in piezas
    inicio = css.index("[data-viaje-ficha] {")
    assert "overflow: hidden;" in css[inicio:css.index("}", inicio)]
    mover = funcion(js, "moverCaja")
    assert "copiaInerte(extremo.elemento)" in mover
    assert "escala = sitio.width / origen.width" in mover
    assert "scale(${escala / sx}, ${escala / sy})" in mover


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
    mover = funcion(js, "moverCaja")
    assert "const mismaFoto = tarjeta.foto === ficha.foto;" in mover
    assert "if (mismaFoto && extremo === tarjeta) continue;" in mover
    assert "opacidad.map((valor) => Number(mismaFoto || valor > 0))" in mover
    assert "foto.replaceChildren(imagen)" in mover and "reserva.replaceWith(imagen)" in mover


def test_no_se_ve_otra_copia_de_la_tarjeta(js, css):
    """Su sitio queda vacío mientras es la ficha, y vuelve a verse siempre que se cierra."""
    assert ".tarjeta[data-en-ficha] { visibility: hidden; }" in css
    assert 'tarjeta.dataset.enFicha = "";' in funcion(js, "mostrarDetalle")
    cerrar = funcion(js, "ocultarDetalle")
    assert cerrar.index('tarjeta.dataset.enFicha = "";') < cerrar.index("soltarTarjeta();")
    assert cerrar.index("soltarTarjeta();") < cerrar.index("if (!animado) return;")


def test_los_controles_van_con_su_contenido_por_encima_de_la_foto(js, css):
    mover = funcion(js, "moverCaja")
    assert "caja.prepend(foto)" in mover and "caja.append(copia)" in mover
    assert "extremo === tarjeta ? OPACIDAD_TARJETA : OPACIDAD_FICHA" in mover
    assert "elemento.cloneNode(true)" in funcion(js, "copiaInerte")
    for control in ("data-agregar", "data-galeria", "galeria-indicador", "data-cerrar-detalle"):
        assert control in js
    assert 'e.target.closest("[data-en-viaje]")' in js and "e.stopImmediatePropagation();" in js


def test_todas_las_piezas_se_mueven_por_la_misma_via(js, css):
    reproducir = funcion(js, "reproducirViaje")
    assert reproducir.index("animacion.pause()") < reproducir.index("requestAnimationFrame(")
    assert "for (const animacion of animaciones) animacion.startTime = ahora;" in reproducir
    assert "Promise.all(animaciones.map((a) => a.finished))" in reproducir
    assert "cuadro.offset = 1 - cuadro.offset" in funcion(js, "moverCaja")


def test_cada_cuadro_cuesta_poco(js, css):
    mover = funcion(js, "moverCaja")
    assert "requestAnimationFrame" not in mover and "getBoundingClientRect" not in mover
    assert "outlineOffset" not in mover and "::view-transition" not in css
    assert "offset: p, opacity, transform:" in mover
    assert "nodo.style.width" in mover and "nodo.style.height" in mover
    assert "transform-origin: top left;" in css


def test_la_ficha_se_prepara_con_el_primer_catalogo(js):
    """Tailwind crea los estilos al ver las clases: al abrirla, saldría tarde y a medio maquetar."""
    cargar = funcion(js, "cargarProductos")
    assert cargar.index("renderCatalogo();") < cargar.index("prepararFicha();")
    preparar = funcion(js, "prepararFicha")
    assert "if (fichaPreparada || productoEnDetalle" in preparar and "productoEnDetalle = null;" in preparar


def test_el_filtro_espera_al_viaje_y_conserva_la_tarjeta_oculta(js):
    pintar = funcion(js, "renderCatalogo")
    assert pintar.index("movimientoCaja.actualizarCatalogo = true") < pintar.index('.innerHTML =')
    assert 'tarjeta.dataset.enFicha = "";' in pintar
    viaje = funcion(js, "reproducirViaje")
    assert viaje.index("movimientoCaja = null;") < viaje.index("if (viaje.actualizarCatalogo) renderCatalogo();")


def test_la_barra_compensa_el_desplazamiento_de_la_copia(js, css):
    mover = funcion(js, "moverCaja")
    assert mover.index("panel.scrollTop = ficha.desplazamiento") < mover.index('`${panel.scrollTop}px`')
    assert "bottom: calc(-3px - var(--desplazamiento-ficha, 0px))" in css


def test_al_terminar_no_quedan_nombres_ni_movimientos(js):
    """Un movimiento sin cancelar se sumaba al de la siguiente transición."""
    assert "movimientoCaja?.cancel();" in funcion(js, "terminarTransicion")
    reproducir = funcion(js, "reproducirViaje")
    assert "if (movimientoCaja !== viaje) return;" in reproducir
    assert "cancelAnimationFrame(inicio);" in reproducir and "animacion.cancel();" in reproducir
    assert "movimientoCaja = null;" in reproducir
    for limpieza in ("caja.remove();", "velo.remove();", "delete elemento.dataset.enViaje;"):
        assert limpieza in funcion(js, "moverCaja")
    assert "viewTransitionName" not in js


def test_dura_entre_200_y_300_ms(js, css):
    assert "const APERTURA_MS = 300;" in js and "const CIERRE_MS = 200;" in js
    assert 'const CURVA = "cubic-bezier(0.05, 0.7, 0.1, 1)";' in js
    assert "duration: fichaAbierta ? APERTURA_MS : CIERRE_MS, easing: CURVA" in funcion(js, "reproducirViaje")
    assert "::view-transition" not in css


def test_sin_soporte_con_menos_movimiento_o_entrada_directa_no_se_anima(js):
    puede = funcion(js, "puedeAnimar")
    assert "Element.prototype.animate" in puede
    assert "(prefers-reduced-motion: reduce)" in puede
    assert '&& $("carrito").classList.contains("translate-x-full");' in puede
    assert "if (!animar || !puedeAnimar()) {\n    cambiar(false);" in funcion(js, "conTransicion")
    assert "abrirDetalle(idProductoEnRuta(), false, false)" in js


def test_si_vence_la_captura_se_mueve_la_caja_al_abrir_y_al_cerrar(js):
    # Una captura lenta o cancelada no debe participar en ningún extremo.
    assert "startViewTransition" not in js and "skipTransition" not in js
    for nombre in ("mostrarDetalle", "ocultarDetalle"):
        assert "moverPiezas(desde, hasta);" in funcion(js, nombre)
    assert "moverCaja(hasta.elemento" in funcion(js, "moverPiezas")
    assert "reproducirViaje(piezas," in funcion(js, "moverCaja")


def test_el_toque_no_espera_a_la_animacion_ni_a_la_respuesta(js):
    transicion = funcion(js, "conTransicion")
    assert "medir();\n  cambiar(true);" in transicion
    for espera in ("setTimeout", "await ", ".ready", "requestAnimationFrame"):
        assert espera not in transicion
    abrir = funcion(js, "abrirDetalle")
    assert abrir.index("mostrarDetalle(animar);") < abrir.index("await api(")
    assert abrir.index("history.pushState") < abrir.index("await api(")


def test_un_segundo_toque_o_atras_no_deja_la_ficha_a_medias(js):
    assert "if (desdeCatalogo && fichaAbierta) return;" in funcion(js, "abrirDetalle")
    assert "if (!volviendo) history.back();" in funcion(js, "cerrarDetalle")
    assert "terminarTransicion();" in funcion(js, "ocultarDetalle")
    assert "movimientoCaja?.cancel();" in funcion(js, "terminarTransicion")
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
