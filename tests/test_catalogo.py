"""RF-31 · Catálogo sin saltos y con salida (el comportamiento se verifica en el navegador)."""


def texto(client, ruta: str) -> str:
    resp = client.get(ruta)
    assert resp.status_code == 200
    return resp.text


def test_rf31_tarjetas_vacias_solo_en_la_primera_carga(client):
    tienda = texto(client, "/static/js/tienda.js")
    css = texto(client, "/static/css/app.css")

    esqueleto = tienda[tienda.index("const HTML_ESQUELETO") : tienda.index("function textoStock")]
    assert 'aria-hidden="true"' in esqueleto and "<a " not in esqueleto and "<button" not in esqueleto
    assert 'if (!estado.cargado) $("catalogo").innerHTML = HTML_ESQUELETO' in tienda
    assert ".contenido-tienda { min-height: 100vh; }" in css
    assert "@keyframes" not in css[css.index(".tarjeta.esqueleto") : css.index(".galeria {")]


def test_rf31_salidas_fuera_del_aviso_y_error_de_red_en_espanol(client):
    html = texto(client, "/")
    comun = texto(client, "/static/js/comun.js")
    tienda = texto(client, "/static/js/tienda.js")

    aviso = html.index('id="estado"')
    cierre = html.index("</p>", aviso)
    for boton in ('id="reintentar"', 'id="ver-todos"'):
        assert html.index(boton) > cierre
    assert "No hay conexión con la tienda. Revisa tu internet." in comun
    # Una respuesta vieja, buena o fallida, no reemplaza a la nueva.
    assert tienda.count("if (id !== peticionActual) return;") == 2


def test_rf31_solo_categorias_con_productos_y_singular(client):
    tienda = texto(client, "/static/js/tienda.js")

    assert "categorias.filter((nombre) => conProductos.has(nombre))" in tienda
    assert "if (completa && !estado.conProductos)" in tienda
    assert '`${p.stock} disponible${p.stock === 1 ? "" : "s"}`' in tienda
    assert tienda.count('agotado ? "Agotado" : textoStock(p)') == 2  # tarjeta y ficha


def test_rf31_los_botones_de_salida_tienen_manejador(client):
    tienda = texto(client, "/static/js/tienda.js")

    reintentar = tienda[tienda.index('$("reintentar").addEventListener("click"') :]
    assert "cargarProductos();" in reintentar[: reintentar.index("\n});")]
    ver_todos = tienda[tienda.index('$("ver-todos").addEventListener("click"') :]
    ver_todos = ver_todos[: ver_todos.index("\n});")]
    for paso in ('$("buscador").value = "";', 'estado.busqueda = "";', 'estado.categoria = "";', "cargarProductos();"):
        assert paso in ver_todos


def test_rf31_la_barra_reserva_su_alto_y_se_vuelve_a_pedir(client):
    tienda = texto(client, "/static/js/tienda.js")
    css = texto(client, "/static/css/app.css")

    assert "min-height: 4.1875rem" in css[css.index(".barra-categorias {") :].split("}")[0]
    carga = tienda[tienda.index("async function cargarProductos") : tienda.index("function mostrarSalida")]
    assert "if (!estado.categorias) cargarCategorias();" in carga
    assert 'if (!completa && !estado.conProductos && !completasEnCurso) pedirProductos("")' in carga
