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
        posiciones = [pagina.index(f'<link rel="stylesheet" href="{hoja}">') for hoja in HOJAS]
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
    for ruta in ("/", "/admin", "/static/js/admin.js", "/producto/999999"):
        assert not re.search("[\U0001F000-\U0001FAFF]", texto(client, ruta)), ruta

    tienda = texto(client, "/static/js/tienda.js")
    assert "🫧" not in tienda
    assert tienda.count("iconoCategoria(") == 2  # la definición y los chips

    for ruta in ("/", "/admin", "/static/js/tienda.js", "/static/js/admin.js"):
        assert not re.search(r"(bg|text|border|from|to)-(slate|cyan-[1-7]00|emerald|teal|amber)", texto(client, ruta)), ruta


# CA3 y CA4


def test_tienda_sin_hero_con_grid_y_fotos_4_3(client):
    index = texto(client, "/")
    app = texto(client, HOJAS[1])

    assert "Hero" not in index and "lleno de vida" not in index
    assert 'id="catalogo" class="grid grid-cols-2' in index and "lg:grid-cols-4" in index
    assert "aspect-ratio: 4 / 3" in app and "object-fit: cover" in app
    assert 'class="cantidad"' in texto(client, "/static/js/tienda.js")


# CA5


def test_admin_organizado_en_pestanas(client):
    admin = texto(client, "/admin")

    paneles = re.findall(r'data-pestana="([^"]+)"', admin)
    assert paneles == ["panel-inventario", "panel-nuevo", "panel-categorias", "panel-configuracion"]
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
