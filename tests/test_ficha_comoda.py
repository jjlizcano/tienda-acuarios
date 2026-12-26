"""RF-32 · Ficha cómoda en el celular.

Los tests no ejecutan JavaScript: fijan cómo está escrito. El comportamiento se comprueba en el navegador.
"""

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


def celular(css: str) -> str:
    inicio = css.index("/* En el celular, barra fija al fondo")
    return css[inicio:css.index("\n  }\n", inicio)]


# ---------- CA1 ----------


def test_deslizar_cambia_de_foto_con_el_mismo_fundido_que_las_flechas(js):
    fin = funcion(js, "terminarDeslizamiento")
    assert "moverGaleria(dx < 0 ? 1 : -1)" in fin
    assert "Math.abs(dx) >= DESLIZAR_MIN_PX && Math.abs(dx) > Math.abs(dy) * 1.5" in fin  # no un toque ni lo vertical
    for evento in ('"pointerdown", empezarDeslizamiento', '"pointerup", terminarDeslizamiento', '"pointercancel"'):
        assert f'$("detalle").addEventListener({evento}' in js


def test_deslizar_no_estorba_al_raton_al_pellizco_ni_a_atras_del_iphone(js):
    inicio = funcion(js, "empezarDeslizamiento")
    assert 'e.isPrimary && e.pointerType !== "mouse" && e.clientX > BORDE_ATRAS_PX && !ampliada()' in inicio
    assert 'e.target.closest(".galeria")' in inicio
    assert "preventDefault" not in inicio + funcion(js, "terminarDeslizamiento")


def test_lo_vertical_y_ampliar_quedan_para_el_navegador(js, css):
    assert ".galeria:has(.galeria-flecha) { touch-action: pan-y pinch-zoom; }" in css  # solo con 2 o más fotos
    assert "[data-ampliada] .galeria:has(.galeria-flecha) { touch-action: auto; }" in css
    assert 'toggleAttribute("data-ampliada", ampliada())' in js


# ---------- CA2 ----------


def test_la_ficha_dice_cuantas_hay_y_ver_carrito_pasa_a_boton_con_el_total(js):
    pintar = funcion(js, "pintarEnCarrito")
    assert "estado.carrito[productoEnDetalle.id]?.cantidad ?? 0" in pintar
    assert "`${cantidad} en el carrito`" in pintar
    assert "`Ver carrito (${contarUnidades(itemsCarrito())})`" in pintar
    assert 'cantidad ? "btn btn-secundario" : "enlace' in pintar


def test_se_pone_al_dia_sin_repintar_la_ficha_ni_perder_el_foco(js):
    assert "pintarEnCarrito();" in funcion(js, "renderCarrito")  # agregar, cambiar o quitar pasan por aquí
    assert "pintarEnCarrito(destino);" in funcion(js, "renderDetalle")  # al abrir un producto que ya estaba
    pintar = funcion(js, "pintarEnCarrito")
    assert "innerHTML" not in pintar and "galeria" not in pintar
    assert "if (enfocado) ver.focus({ preventScroll: true });" in pintar


# ---------- CA3 ----------


def test_precio_y_botones_estan_una_sola_vez_y_juntos_en_la_barra(js):
    ficha = funcion(js, "renderDetalle")
    barra = ficha[ficha.index('<div class="barra-compra">'):ficha.index('<div class="ficha-stock">')]
    for pieza in ('data-dato="precio"', "data-comprar-ahora", "data-agregar-detalle"):
        assert pieza in barra and ficha.count(pieza) == 1
    assert barra.index('data-dato="precio"') < barra.index('<div class="barra-botones">')


def test_la_barra_es_fija_solo_en_el_celular_y_no_tapa_el_contenido(js, css):
    assert 'matchMedia("(max-width: 639px)")' in js
    antes = css[:css.index("/* En el celular, barra fija al fondo")]
    assert ".barra-compra, .barra-botones { display: contents; }" in antes  # escritorio, como estaba
    movil = celular(css)
    assert "@media (max-width: 639px)" in movil
    assert "position: fixed;" in movil and "env(safe-area-inset-bottom)" in movil
    assert "padding-bottom: var(--alto-barra, 0); scroll-padding-bottom: var(--alto-barra, 0);" in movil
    assert 'setProperty("--alto-barra", `${target.offsetHeight}px`)' in js  # su alto cambia
    assert "medirBarra();" in funcion(js, "renderDetalle")
