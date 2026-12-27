"""RF-34 · Comprar ahora. Los flujos, los pedidos y el stock se comprueban además en el navegador."""

import re

import pytest

from app.schemas import MAX_POR_PRODUCTO


def funcion(js: str, nombre: str) -> str:
    """Cuerpo de una función de primer nivel de tienda.js."""
    inicio = js.index(f"function {nombre}(")
    return js[inicio:js.index("\n}", inicio)]


@pytest.fixture
def js(client) -> str:
    return client.get("/static/js/tienda.js").text.replace("\r\n", "\n")


# ---------- CA1 ----------


def test_comprar_ahora_va_encima_y_ninguno_se_pulsa_agotado(js):
    ficha = funcion(js, "renderDetalle")
    comprar = re.search(r"<button [^\n]*data-comprar-ahora [^\n]*", ficha)
    agregar = re.search(r"<button [^\n]*data-agregar-detalle [^\n]*", ficha)
    assert comprar.start() < agregar.start() < ficha.index('class="acciones-ficha"')
    assert comprar.group().endswith('class="btn btn-primario btn-lg">Comprar ahora</button>')  # sin icono
    assert 'class="btn btn-suave btn-lg"' in agregar.group()
    for boton in (comprar, agregar):
        assert '${agotado ? "disabled" : ""}' in boton.group()
        assert "data-dato=" in boton.group()  # se pone al día si el stock cambia con la ficha abierta


def luminancia(color: str) -> float:
    canales = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in canales)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def test_contraste_de_los_dos_botones(client):
    tokens = client.get("/static/css/tokens.css").text
    app = client.get("/static/css/app.css").text
    colores = dict(re.findall(r"--color-([\w-]+): (#[0-9A-Fa-f]{6});", tokens))
    for clase in (".btn-primario", ".btn-primario:hover", ".btn-suave", ".btn-suave:hover"):
        regla = re.search(rf"^  {re.escape(clase)} {{(.*)}}", app, re.M).group(1)
        fondo = re.search(r"background: var\(--color-([\w-]+)\)", regla).group(1)
        letra = re.search(r"(?<![\w-])color: var\(--color-([\w-]+)\)", regla)
        a, b = sorted((luminancia(colores[fondo]), luminancia(colores[letra.group(1) if letra else "superficie"])))
        assert (b + 0.05) / (a + 0.05) >= 4.5, clase


# ---------- CA2 ----------


def test_un_solo_formulario_para_el_carrito_y_la_compra_directa(client, js):
    assert client.get("/producto/1").text.count("<form") == 1
    assert js.count('api("/api/pedidos"') == 1
    assert "if (!estado.panelDirecta) return itemsCarrito();" in funcion(js, "itemsPanel")
    finalizar = funcion(js, "finalizarPedido")
    assert "itemsPanel()" in finalizar and "itemsCarrito()" not in finalizar
    # Qué se pide se decide antes de enviar: mientras tanto se puede abrir el carrito.
    assert finalizar.index("const directa = estado.panelDirecta;") < finalizar.index("await api(")
    assert "{ ...producto, cantidad: 1 };" in funcion(js, "comprarAhora")


def test_el_tope_es_el_del_servidor(js):
    assert f"const MAX_POR_PRODUCTO = {MAX_POR_PRODUCTO};" in js
    assert "Math.min(item.stock, MAX_POR_PRODUCTO)" in funcion(js, "topeDirecta")


def test_con_un_pedido_en_camino_no_empieza_otra_compra(js):
    comprar = funcion(js, "comprarAhora")
    assert comprar.index("if (estado.enviando) {") < comprar.index("return;") < comprar.index("estado.directa = ")


def test_si_baja_el_stock_se_ajusta_y_se_avisa(js):
    ajustar = funcion(js, "sincronizarDirecta")
    assert "if (!item || estado.enviando) return;" in ajustar
    assert "item.cantidad = Math.min(Math.max(antes, 1), topeDirecta(item));" in ajustar
    assert "mostrarToast(" in ajustar
    assert "sincronizarDirecta(productos, catalogoCompleto);" in funcion(js, "sincronizarCarrito")
    assert "sincronizarDirecta([producto], false);" in funcion(js, "abrirDetalle")


def test_la_compra_directa_no_se_guarda_en_el_navegador(js):
    assert re.findall(r"(?:local|session)Storage\.\w+\([^;]*;", js) == [
        "localStorage.getItem(CLAVE_CARRITO)) || {};",
        "localStorage.setItem(CLAVE_CARRITO, JSON.stringify(estado.carrito));",
    ]


def test_cerrar_el_panel_no_pierde_la_confirmacion(client, js):
    """Perderla invitaba a repetir la compra: dos pedidos y el doble de stock reservado."""
    comprar = funcion(js, "comprarAhora")
    assert "const guardada = estado.confirmaciones[producto.id] || (usaV1 && intentos.directaGuardada(producto.id));" in comprar
    assert "estado.directa = guardada && !otraVez ? null : {" in comprar
    # Nada la descarta: solo otro pedido guardado del mismo producto ocupa su lugar.
    assert re.findall(r"estado\.confirmaciones\[?[^;\n]* = [^;\n]*;", js) == ["estado.confirmaciones[cual] = pedido;"]
    assert re.findall(r"ponerConfirmacion\((.*), null\)", js) == ['"carrito"', '"carrito"']
    assert "delete estado.confirmaciones" not in js
    # Otra compra se pide a propósito.
    assert js.count("comprarAhora(productoEnDetalle, true)") == 1
    assert '<button id="confirmacion-otra" type="button" class="btn btn-secundario hidden w-full">Comprar otra vez</button>' in client.get("/producto/1").text
    # Con el producto agotado, «Comprar ahora» no se puede pulsar: queda «Ver pedido #N».
    enlace = re.search(r"<button [^\n]*data-ver-pedido [^\n]*", funcion(js, "renderDetalle")).group()
    assert "agotado" not in enlace and "Ver pedido #${pedido.id}" in enlace and 'data-dato="pedido"' in enlace


# ---------- CA3 ----------


def test_el_carrito_no_se_toca(js):
    for nombre in ("comprarAhora", "mostrarEnPanel", "sincronizarDirecta"):
        cuerpo = funcion(js, nombre)
        assert "estado.carrito" not in cuerpo and "guardarCarrito" not in cuerpo, nombre
    # La rama directa termina antes de llegar al carrito.
    cambiar = funcion(js, "cambiarCantidad")
    assert "return;" in cambiar[cambiar.index("if (estado.panelDirecta) {"):cambiar.index("estado.carrito")]
    assert "if (directa) estado.directa = null;\n    else quitarEnviado(items);" in funcion(js, "finalizarPedido")
    assert '$("contador-carrito").textContent = contarUnidades(itemsCarrito());' in funcion(js, "renderCarrito")


def test_al_cerrar_se_vuelve_a_la_ficha(client, js):
    pagina = client.get("/producto/1").text
    capa = {i: int(re.search(rf'id="{i}"[^>]*?\sz-\[?(\d+)', pagina, re.S).group(1)) for i in ("detalle", "overlay", "carrito")}
    assert capa["detalle"] < capa["overlay"] < capa["carrito"]  # el fondo tapa también la ficha
    assert '$("detalle").inert = abrir;' in funcion(js, "abrirCarrito")
    assert "enfocarFicha();" in funcion(js, "abrirCarrito")
    # Abrir el carrito muestra el carrito, y «Atrás» no deja la compra directa sin su ficha.
    assert js.count("mostrarEnPanel(false);\n") == 2
    assert "if (estado.panelDirecta && panelAbierto()) abrirCarrito(false);" in funcion(js, "ocultarDetalle")
