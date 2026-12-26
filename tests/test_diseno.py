"""RF-15 · Rediseño visual. Lo visual (maquetación y flujos) se recorre además en el navegador."""

import re

HOJAS = ("/static/css/tokens.css", "/static/css/app.css")


def texto(client, ruta):
    return client.get(ruta).text.replace("\r\n", "\n")


# CA1


def test_paginas_enlazan_las_hojas_de_estilo(client):
    for ruta in ("/", "/admin"):
        pagina = texto(client, ruta)
        assert "<style" not in pagina
        enlaces = [re.search(rf'<link rel="stylesheet" href="{re.escape(hoja)}\?v=[0-9a-f]{{12}}">', pagina) for hoja in HOJAS]
        posiciones = [enlace.start() for enlace in enlaces]
        assert posiciones == sorted(posiciones)  # primero las variables

    for hoja in HOJAS:
        resp = client.get(hoja)
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/css")


def test_hoja_inexistente_da_404(client):
    assert client.get("/static/css/no-existe.css").status_code == 404


# CA2


def test_paleta_tipografia_y_cifras_tabulares(client):
    tokens = texto(client, HOJAS[0])
    app = texto(client, HOJAS[1])

    for color in ("#F8FAFC", "#FFFFFF", "#E2E8F0", "#0F172A", "#475569", "#0369A1", "#075985", "#0F766E", "#B91C1C"):
        assert color in tokens
    assert "Plus Jakarta Sans" in tokens and "Inter" in tokens
    assert "font-variant-numeric: tabular-nums" in app
    assert "gradient" not in tokens + app


def test_sin_emojis_decorativos_ni_colores_del_tema_anterior(client):
    # Desde RF-16 CA3 tampoco quedan emojis en los chips: ninguno en la interfaz.
    for ruta in ("/", "/admin", "/static/js/admin.js", "/static/js/tienda.js", "/producto/999999"):
        assert not re.search("[☀-➿\U0001F000-\U0001FAFF]", texto(client, ruta)), ruta

    assert "iconoCategoria" not in texto(client, "/static/js/tienda.js")

    for ruta in ("/", "/admin", "/static/js/tienda.js", "/static/js/admin.js"):
        assert not re.search(r"(bg|text|border|from|to)-(slate|cyan-[1-7]00|emerald|teal|amber)", texto(client, ruta)), ruta


# CA3 y CA4


def test_tienda_sin_hero_con_grid_y_fotos_cuadradas(client):
    index = texto(client, "/")
    app = texto(client, HOJAS[1])

    assert "Hero" not in index and "lleno de vida" not in index
    assert 'id="catalogo" class="grid grid-cols-2' in index and "lg:grid-cols-4" in index
    assert "aspect-ratio: 1 / 1" in app and "object-fit: contain" in app  # RF-16 CA1
    assert 'class="cantidad"' in texto(client, "/static/js/tienda.js")


# CA5


def test_admin_organizado_en_pestanas(client):
    admin = texto(client, "/admin")

    paneles = re.findall(r'data-pestana="([^"]+)"', admin)
    assert paneles == ["panel-inventario", "panel-pedidos", "panel-nuevo", "panel-categorias", "panel-configuracion"]
    for panel in paneles:
        assert f'id="{panel}" role="tabpanel"' in admin
    assert "function activarPestana" in texto(client, "/static/js/admin.js")
    assert "position: sticky" in texto(client, HOJAS[1])


# CA6


def test_pagina_de_producto_no_disponible_usa_el_sistema_visual(client):
    resp = client.get("/producto/999999")

    assert resp.status_code == 404
    for hoja in HOJAS:
        assert hoja in resp.text
    assert "style=" not in resp.text


# RF-16


def regla(css, selector):
    """Cuerpo de la regla CSS cuyo selector es exactamente `selector`."""
    coincidencia = re.search(r"(?:^|\n)\s*" + re.escape(selector) + r"\s*\{([^}]*)\}", css)
    assert coincidencia, selector
    return coincidencia.group(1)


def test_rf16_fotos_cuadradas_sin_recorte_sobre_fondo_neutro(client):
    app = texto(client, HOJAS[1])

    contenedor = regla(app, ".imagen-producto")
    assert "aspect-ratio: 1 / 1" in contenedor and "padding:" in contenedor
    assert "background: var(--color-fondo-imagen)" in contenedor
    assert "object-fit: contain" in regla(app, ".imagen-producto > img")
    # Fila y columna acotadas, en la tarjeta y en la ficha: sin ellas, una foto vertical se sale del marco.
    for marco in (".imagen-producto", ".foto-capa"):
        assert "grid-template: minmax(0, 1fr) / minmax(0, 1fr);" in regla(app, marco)
    assert "--color-fondo-imagen: #F1F5F9" in texto(client, HOJAS[0])
    assert "object-fit: cover" not in app


def test_rf16_placeholder_neutro_para_productos_sin_foto(client):
    comun = texto(client, "/static/js/comun.js")  # una sola copia, compartida por la tienda y /admin
    tienda = texto(client, "/static/js/tienda.js")

    # Las URL de placehold.co guardadas en la BD no se pintan: se usa el placeholder en línea.
    # Se compara el host ya parseado (no un prefijo de texto), con o sin subdominio.
    inicio = comun.index("function esPlaceholder")
    detector = comun[inicio:comun.index("\n}\n", inicio)]
    assert "new URL(url, window.location.origin).hostname.toLowerCase()" in detector
    assert 'host === "placehold.co" || host.endsWith(".placehold.co")' in detector
    assert "if (!url) return true;" in detector
    assert "if (esPlaceholder(p.imagen_url)) return htmlSinFoto(clase);" in comun
    assert 'class="sin-foto' in comun and "<svg" in comun
    assert ".sin-foto" in texto(client, HOJAS[1])
    # Si una foto no carga, el listener de "error" (en captura) la cambia por el placeholder.
    assert 'addEventListener("error"' in comun and "htmlSinFoto(img.className)" in comun
    # Sin copias: tienda.js y admin.js solo usan las funciones de comun.js.
    for ruta in ("/static/js/tienda.js", "/static/js/admin.js"):
        js = texto(client, ruta)
        assert "function htmlFoto" not in js and "function esPlaceholder" not in js, ruta
    # Tarjeta, detalle y carrito pasan por htmlFoto: ningún <img> pinta imagen_url directamente.
    assert tienda.count("htmlFoto(") == 3  # la tarjeta, el detalle y el carrito
    assert "imagen_url)" not in tienda


def test_rf16_inventario_de_admin_usa_el_placeholder(client):
    admin_html = texto(client, "/admin")
    admin = texto(client, "/static/js/admin.js")

    # comun.js se carga antes que admin.js, así que htmlFoto está disponible.
    assert admin_html.index('src="/static/js/comun.js?v=') < admin_html.index('src="/static/js/admin.js?v=')
    assert 'htmlFoto(p, { clase: `miniatura w-14' in admin
    assert "escaparHTML(p.imagen_url)" not in admin and "<img" not in admin
    # La miniatura comparte el contenedor 1:1 sin recorte sobre fondo neutro.
    miniatura = regla(texto(client, HOJAS[1]), ".miniatura")
    assert "aspect-ratio: 1 / 1" in miniatura and "object-fit: contain" in miniatura
    assert "background: var(--color-fondo-imagen)" in miniatura


def test_rf16_los_productos_sembrados_usan_placehold_co(client):
    # El frontend reconoce estas URL; si la semilla cambia de servicio, este test avisa.
    for producto in client.get("/api/productos").json():
        assert producto["imagen_url"].startswith("https://placehold.co/")


def test_rf16_jerarquia_de_la_tarjeta(client):
    tienda = texto(client, "/static/js/tienda.js")
    app = texto(client, HOJAS[1])

    assert '<p class="precio text-xl' in tienda  # 20 px
    assert '<p class="descripcion-tarjeta mt-1">' in tienda  # sin "hidden": visible en móvil
    # Un solo botón, el del carrito (RF-16 CA4), después de los seis elementos en este orden.
    tarjeta = tienda[tienda.index('<article class="tarjeta') : tienda.index("</article>")]
    assert tarjeta.count("<button") == 1 and 'data-agregar="${p.id}" ${agotado ? "disabled" : ""}' in tarjeta
    assert ".btn-contorno" not in app
    orden = ["htmlFoto(p", "p.categoria", "p.nombre", "p.descripcion", "cop(p.precio)", "textoStock(p)", "<button"]
    posiciones = [tarjeta.index(parte) for parte in orden]
    assert posiciones == sorted(posiciones)
    assert '"Agotado"' in tarjeta
    assert "font-size: 0.8125rem" in regla(app, ".stock")  # 13 px
    assert "background: currentColor" in regla(app, ".stock::before")


def test_rf16_la_tarjeta_entera_es_un_solo_enlace(client):
    tienda = texto(client, "/static/js/tienda.js")
    app = texto(client, HOJAS[1])
    tarjeta = tienda[tienda.index('<article class="tarjeta') : tienda.index("</article>")]

    # Un solo enlace, el del nombre: una parada de teclado y el texto no se lee entero.
    assert tarjeta.count("<a ") == 1 and "tabindex" not in tarjeta
    assert 'data-detalle="${p.id}" class="nombre-producto">${escaparHTML(p.nombre)}</a>' in tarjeta
    assert "position: relative" in regla(app, ".tarjeta")
    capa = regla(app, ".nombre-producto::after")
    assert 'content: ""' in capa and "position: absolute" in capa and "inset: -1px" in capa
    assert "outline: 2px solid var(--color-acento)" in regla(app, ".nombre-producto:focus-visible::after")
    # Ctrl, Cmd, Mayús y el botón central los resuelve el navegador, como en cualquier enlace.
    assert "e.button === 0 && !e.ctrlKey && !e.metaKey && !e.shiftKey" in tienda


def test_rf16_el_hover_del_nombre_no_se_queda_pegado_en_tactil(client):
    app = texto(client, HOJAS[1])

    for selector, estilo in (
        (".nombre-producto:hover", "color: var(--color-acento)"),
        (".btn-agregar:hover", "background: var(--color-fondo)"),
    ):
        assert app.count(selector) == 1
        assert estilo in hover_con_raton(app, selector)
    # El foco de teclado no depende de esa consulta.
    assert "outline: 2px solid var(--color-acento)" in regla(app, ".nombre-producto:focus-visible::after")


def test_rf16_boton_de_carrito_en_la_tarjeta(client):
    tienda = texto(client, "/static/js/tienda.js")
    app = texto(client, HOJAS[1])
    tarjeta = tienda[tienda.index('<article class="tarjeta') : tienda.index("</article>")]

    assert 'aria-label="Agregar ${escaparHTML(p.nombre)} al carrito"' in tarjeta
    assert '${SVG_CARRITO}<span class="insignia-carrito" aria-hidden="true" hidden></span>' in tarjeta  # icono y número
    assert 'closest("[data-agregar]")' in tienda and "agregarAlCarrito(producto)" in tienda
    boton = regla(app, ".btn-agregar")
    assert "--lado: 2.75rem" in boton and "width: var(--lado)" in boton and "height: var(--lado)" in boton  # 44 px
    escritorio = app[app.index("@media (min-width: 1024px)") :]
    assert "display: none" in regla(escritorio, ".btn-agregar")  # desde lg no se ve ni recibe el foco
    assert app.index("@media (min-width: 1024px)") > app.index("display: grid", app.index("  .btn-agregar {"))
    assert "--lado: 3.25rem" not in app
    assert "z-index: 1" in boton
    assert "cursor: not-allowed" in regla(app, ".btn-agregar:disabled")
    # Circular, sobre la esquina de la foto, blanco con el icono de color (CA4).
    assert "position: absolute" in boton and "top: calc(100cqw - 2 * var(--esp-2) - var(--lado))" in boton
    assert "border-radius: var(--radio-full)" in boton and "background: var(--color-superficie)" in boton
    assert "color: var(--color-acento)" in boton and "box-shadow: 0 2px 8px color-mix(" in boton
    assert "box-shadow: none" in regla(app, ".btn-agregar:disabled")


def test_rf16_el_boton_muestra_las_unidades_del_carrito(client):
    tienda = texto(client, "/static/js/tienda.js")
    insignia = regla(texto(client, HOJAS[1]), ".insignia-carrito")

    # Se repinta con cada cambio del carrito y al redibujar el catálogo; en 0 se oculta.
    assert tienda.count("pintarInsignias();") == 2
    assert "insignia.hidden = cantidad === 0;" in tienda
    assert "`${nombre}, ${cantidad} en el carrito`" in tienda
    assert "background: var(--color-acento)" in insignia and "color: var(--color-superficie)" in insignia


def test_rf16_solo_el_nombre_de_dos_lineas_deja_dos_de_descripcion(client):
    tienda = texto(client, "/static/js/tienda.js")

    # La suite no ejecuta JavaScript: se fija la medida entera, para que invertirla o cambiar el umbral falle.
    assert (
        "    const linea = parseFloat(getComputedStyle(target).lineHeight);\n"
        '    target.classList.toggle("dos-lineas", target.offsetHeight > linea * 1.5);\n'
    ) in tienda


def test_rf9_agregar_al_carrito_respeta_el_stock(client):
    tienda = texto(client, "/static/js/tienda.js")
    inicio = tienda.index("function agregarAlCarrito(")
    agregar = tienda[inicio : tienda.index("\n}", inicio)]

    assert "  const actual = item?.cantidad ?? 0;\n" in agregar
    # Sin un pedido en camino no se descuenta nada: `actual` se compara entero (RF-9 CA8).
    assert "  const enviado = estado.enviando?.[producto.id];\n  const descontado = enviado && " in agregar
    # Solo una compra directa en camino cuenta aparte: no está en el carrito (RF-34).
    assert "  const aparte = enviado && estado.directa ? enviado.cantidad : 0;" in agregar
    # Con el stock completo en el carrito avisa y sale, justo antes de sumar la unidad (RF-9 CA2).
    assert (
        "  if (actual + aparte - (descontado ? enviado.cantidad : 0) >= producto.stock) {\n"
        '    mostrarToast(`Solo hay ${producto.stock} unidades de ${producto.nombre}`, "error");\n'
        "    return;\n"
        "  }\n"
        "  estado.carrito[producto.id] = { ...producto, cantidad: actual + 1 };\n"
    ) in agregar
    assert agregar.count("estado.carrito[producto.id] =") == 1


def test_rf16_textos_parejos_y_sin_letras_apretadas(client):
    tienda = texto(client, "/static/js/tienda.js")
    app = texto(client, HOJAS[1])

    assert "-webkit-line-clamp: 3" in regla(app, ".descripcion-tarjeta")
    assert "-webkit-line-clamp: 2" in regla(app, "h3.dos-lineas + .descripcion-tarjeta")
    assert "new ResizeObserver" in tienda and 'classList.toggle("dos-lineas"' in tienda
    assert "letter-spacing: 0;" in regla(app, ".tarjeta h3, .tarjeta .precio")
    assert "letter-spacing: -0.01em" in regla(app, "h1, h2, h3, .titulo")  # el resto no cambia


def test_rf16_marca_acuaviver(client):
    for ruta in ("/", "/admin", "/producto/1", "/producto/999999", "/static/js/tienda.js"):
        pagina = texto(client, ruta)
        assert "Arrecife" not in pagina, ruta
        assert "Acuaviver" in pagina, ruta
    assert 'class="marca shrink-0">Acuaviver</a>' in texto(client, "/")
    assert '<meta property="og:site_name" content="Acuaviver">' in texto(client, "/producto/1")


# RF-18 CA1 · Hover en las tarjetas


def hover_con_raton(app, selector):
    condicion = r"@media \(hover: hover\) and \(pointer: fine\) \{\s*"
    hover = re.search(condicion + re.escape(selector) + r" \{([^}]*)\}", app)
    assert hover, f"falta {selector} dentro de la consulta de ratón"
    return hover.group(1)


def test_rf18_hover_de_tarjeta(client):
    app = texto(client, HOJAS[1])

    # La transición amplía la del borde (no la reemplaza).
    assert "transition: border-color 0.15s, transform 0.2s ease-out, box-shadow 0.2s ease-out" in regla(app, ".tarjeta")
    hover = hover_con_raton(app, ".tarjeta:hover")
    assert "border-color: var(--color-borde-fuerte)" in hover
    assert "transform: scale(1.02)" in hover
    assert "box-shadow: var(--sombra-tarjeta)" in hover
    assert app.count(".tarjeta:hover") == 2  # Solo ratón y movimiento reducido.
    # Sin escala con movimiento reducido.
    reducido = re.search(r"@media \(prefers-reduced-motion: reduce\) \{(.*?)\n  \}", app, re.S)
    assert reducido and ".tarjeta:hover { transform: none; }" in reducido.group(1)
    assert app.index(reducido.group()) > app.index(hover)
    esqueleto = regla(app, ".tarjeta.esqueleto:hover")
    assert "transform: none" in esqueleto and "box-shadow: none" in esqueleto
    assert "border-color: var(--color-borde)" in esqueleto
    assert "--sombra-tarjeta:" in texto(client, HOJAS[0])


# RF-18 CA6 · Transición entre fotos de la galería


def test_rf18_estilos_de_la_transicion_de_la_galeria(client):
    app = texto(client, HOJAS[1])

    capa = regla(app, ".foto-capa")
    assert "transition: opacity 250ms ease" in capa and "grid-area: 1 / 1" in capa
    assert "grid-template: minmax(0, 1fr) / minmax(0, 1fr)" in regla(app, ".foto-capa")
    assert "object-fit: contain" in regla(app, ".foto-capa > img")
    assert "opacity: 0" in regla(app, ".foto-entrante, .foto-saliente")
    assert re.search(r"@media \(prefers-reduced-motion: reduce\) \{\s*\.foto-capa \{ transition: none; \}", app)


# RF-19 · Fotos ordenables en /admin


def test_rf19_estilos_de_la_lista_ordenable(client):
    app = texto(client, HOJAS[1])

    asa = regla(app, ".asa-arrastre")
    # Solo el asa desactiva el gesto táctil: la lista se sigue desplazando con el dedo.
    assert "touch-action: none" in asa and "cursor: grab" in asa
    assert app.count("touch-action: none") == 1
    assert "outline: 2px dashed var(--color-acento)" in regla(app, ".hueco-destino")
    fantasma = regla(app, ".fantasma-arrastre")
    assert "position: fixed" in fantasma and "pointer-events: none" in fantasma
    assert "transition" not in fantasma and "animation" not in fantasma  # sin animaciones (movimiento reducido)
    assert "opacity" in regla(app, ".btn-mover:disabled")


# RF-21 · Detalle de producto en pantallas bajas


def test_rf21_detalle_en_pantallas_bajas(client):
    app = texto(client, HOJAS[1])
    index = texto(client, "/")
    tienda = texto(client, "/static/js/tienda.js")

    panel = regla(app, ".panel-detalle")
    assert panel.index("height: 100vh") < panel.index("height: 100dvh")  # toda la pantalla; respaldo primero
    assert "overscroll-behavior: contain" in panel
    assert re.search(r"@media \(min-width: 640px\) \{\s*\.panel-detalle \{ height: auto; max-height: 100%; \}", app)
    assert "max-h-[92vh]" not in index and "dialogo panel-detalle" in index
    assert "rounded-t-[14px]" not in index  # sin esquinas redondeadas en el celular
    # La X va en una envoltura sticky de alto 0, así que no se desplaza con el contenido.
    assert re.search(r'<div class="sticky top-0 z-10 h-0">\s*<button type="button" data-cerrar-detalle', tienda)
    # Un único bloqueo del fondo, en <html>, para el carrito y el detalle.
    assert "function actualizarBloqueoFondo" in tienda
    assert tienda.count("actualizarBloqueoFondo();") == 3
    # Con estilo propio y no con una clase de Tailwind, que rehacía sus estilos en la primera apertura (RF-30).
    assert 'document.documentElement.style.overflow = carritoAbierto || detalleAbierto() ? "hidden" : "";' in tienda
    assert '"overflow-hidden"' not in tienda
    assert "document.body.classList" not in tienda
    # Cada apertura empieza arriba (sin esto, el panel conserva el desplazamiento anterior).
    assert '$("detalle-contenido").scrollTop = 0;' in tienda


def test_rf13_los_botones_de_la_ficha_llevan_icono(client):
    tienda = texto(client, "/static/js/tienda.js")
    ficha = tienda[tienda.index("function renderDetalle(") : tienda.index("async function compartirProducto(")]

    assert '${agotado ? "Agotado" : `${SVG_CARRITO}Agregar al carrito`}' in ficha  # agotado, sin icono
    # En el HTML, WhatsApp va antes que Compartir: el teclado sigue el orden que se ve.
    whatsapp = ficha.index("${SVG_WHATSAPP}<span>Preguntar por WhatsApp</span>")
    assert ficha.index('class="acciones-ficha"') < whatsapp < ficha.index("${SVG_COMPARTIR}Compartir</button>")
    # Ningún icono se anuncia a los lectores de pantalla.
    for nombre in ("SVG_CARRITO", "SVG_COMPARTIR", "SVG_WHATSAPP"):
        icono = re.search(rf"const {nombre} = `(<svg[^>]*>)", tienda).group(1)
        assert 'aria-hidden="true"' in icono, nombre
    app = texto(client, HOJAS[1])
    assert "flex: none" in regla(app, ".btn > svg")
    # A 320 px, "Preguntar por WhatsApp" cabe en 2 líneas y el texto no separa el icono.
    assert "max-width: 7em; text-align: left" in regla(app, ".acciones-ficha > .btn > span")
    assert "@media (max-width: 359px) {\n    .acciones-ficha > .btn { flex-basis: 6.5rem; }" in app
    assert ".acciones-ficha > .btn:first-child { flex-basis: 8.25rem; }" in app
    # Con la letra al 200 % el ancho de partida (en rem) no cabe dos veces y se apilan, sin salirse.
    assert "flex-wrap: wrap" in regla(app, ".acciones-ficha")
    assert "flex: 1 1 7.25rem" in regla(app, ".acciones-ficha > .btn")
    # Icono de 20 px y 8 px de separación, los de cualquier botón.
    assert "width: 1.25rem; height: 1.25rem" in regla(app, ".btn > svg") and "gap: var(--esp-2)" in regla(app, ".btn")
    assert ".acciones-ficha > .btn > svg" not in app
