"""RF-24 CA8 y CA9, RF-25 CA1 y CA11: el vendedor y su NIT. Todos los datos son ficticios."""

import re

import pytest

from app.config import STATIC_DIR
from app.main import app

TOKEN = "token-de-prueba"
CABECERA = {"X-Admin-Token": TOKEN}
NOMBRE = "Vendedor de Ejemplo"
NIT = "900.000.000-5"  # ficticio
NUMERO_NIT = "900000000"
VACIO = {"vendedor_tipo": "natural", "vendedor_nombre": "", "vendedor_nit": ""}


@pytest.fixture
def con_token(monkeypatch):
    monkeypatch.setattr("app.main.ADMIN_TOKEN", TOKEN)


def guardar(client, datos: dict):
    return client.patch("/api/configuracion", json=datos, headers=CABECERA)


def vendedor(client) -> dict:
    respuesta = client.get("/api/configuracion/vendedor", headers=CABECERA)
    assert respuesta.status_code == 200
    return respuesta.json()


def error(respuesta) -> str:
    assert respuesta.status_code == 422
    detalle = respuesta.json()["detail"]
    return detalle if isinstance(detalle, str) else detalle[0]["msg"].removeprefix("Value error, ")


def contiene_nit(texto: str) -> bool:
    return NUMERO_NIT in re.sub(r"[.\s-]", "", texto)


# RF-24 CA8


@pytest.mark.parametrize(
    ("tipo", "enviado", "mostrado"),
    [
        ("natural", "900.000.000-5", "900.000.000-5"),
        ("natural", " 900000000-5 ", "900.000.000-5"),
        ("natural", "100000-1", "100.000-1"),  # 6 dígitos, el mínimo
        ("natural", "1000000000-1", "1.000.000.000-1"),  # 10, el máximo
        ("empresa", "900000000 - 5", "900.000.000-5"),
        ("natural", "012345-8", "012.345-8"),  # no se pierde el cero inicial
    ],
)
def test_nit_valido_se_normaliza_y_se_muestra_con_puntos_y_guion(client, con_token, tipo, enviado, mostrado):
    assert guardar(client, {"vendedor_tipo": tipo, "vendedor_nit": enviado}).status_code == 200

    assert vendedor(client)["vendedor_nit"] == mostrado
    assert mostrado in client.get("/terminos").text


@pytest.mark.parametrize(
    ("tipo", "nit", "parte"),
    [
        ("natural", "900000000", "guion y el dígito de verificación"),  # falta el dígito
        ("natural", "9000000005", "guion y el dígito de verificación"),  # sin guion
        ("natural", "90.00.00.000-5", "guion y el dígito de verificación"),  # puntos mal puestos
        ("natural", "CC 900000000-5", "guion y el dígito de verificación"),
        ("natural", "٩٠٠٠٠٠٠٠٠-5", "guion y el dígito de verificación"),
        ("natural", "900.000.000-4", "no coincide"),
        ("natural", "10000-4", "de 6 a 10 dígitos"),
        ("natural", "10000000000-4", "de 6 a 10 dígitos"),
        ("empresa", "100000-1", "9 dígitos"),
        ("empresa", "1000000000-1", "9 dígitos"),
    ],
)
def test_nit_invalido_da_422_sin_cambiar_nada(client, con_token, tipo, nit, parte):
    previo = {"vendedor_nombre": NOMBRE, "vendedor_nit": NIT, "horario": "de prueba"}
    guardar(client, previo)

    respuesta = guardar(client, {"vendedor_tipo": tipo, "vendedor_nit": nit, "horario": "otro"})

    assert parte in error(respuesta)
    assert vendedor(client) == {"vendedor_tipo": "natural", "vendedor_nombre": NOMBRE, "vendedor_nit": NIT}
    assert client.get("/api/configuracion").json()["horario"] == "de prueba"


def test_digito_incorrecto_no_sugiere_el_correcto(client, con_token):
    mensaje = error(guardar(client, {"vendedor_nit": "900000000-4"}))

    assert not re.search(r"\d", mensaje)


def test_cambiar_solo_el_tipo_valida_el_nit_guardado(client, con_token):
    guardar(client, {"vendedor_nit": "1000000000-1"})

    mensaje = error(guardar(client, {"vendedor_tipo": "empresa"}))

    assert mensaje.startswith("Corrige o borra el NIT guardado")
    assert "1000000000" not in mensaje and "1.000.000.000" not in mensaje
    assert vendedor(client)["vendedor_tipo"] == "natural"
    assert guardar(client, {"vendedor_tipo": "empresa", "vendedor_nit": NIT}).status_code == 200
    assert guardar(client, {"vendedor_tipo": "natural"}).status_code == 200


def test_el_nit_se_valida_contra_el_tipo_guardado(client, con_token):
    guardar(client, {"vendedor_tipo": "empresa"})

    assert "9 dígitos" in error(guardar(client, {"vendedor_nit": "100000-1"}))


def test_vacio_se_permite_y_borra(client, con_token):
    guardar(client, {"vendedor_tipo": "empresa", "vendedor_nombre": NOMBRE, "vendedor_nit": NIT})

    assert guardar(client, {"vendedor_nit": "", "vendedor_nombre": ""}).status_code == 200
    assert vendedor(client) == {**VACIO, "vendedor_tipo": "empresa"}
    assert guardar(client, {"vendedor_tipo": "natural"}).status_code == 200
    pagina = client.get("/terminos").text
    for rotulo in ("NIT", "Nombre completo", "Razón social"):
        assert rotulo not in pagina


def test_tipo_desconocido_da_422_en_espanol(client, con_token):
    assert error(guardar(client, {"vendedor_tipo": "otra"})).startswith("El tipo de vendedor")
    assert vendedor(client) == VACIO


# RF-24 CA9


def test_la_ruta_privada_exige_el_token(client, con_token):
    assert vendedor(client) == VACIO
    assert client.get("/api/configuracion/vendedor").status_code == 401
    assert client.get("/api/configuracion/vendedor", headers={"X-Admin-Token": "otro"}).status_code == 401


def test_sin_admin_token_la_ruta_privada_da_403_y_lo_publico_funciona(client, monkeypatch):
    monkeypatch.setattr("app.main.ADMIN_TOKEN", "")
    respuesta = client.get("/api/configuracion/vendedor")

    assert respuesta.status_code == 403
    assert "ADMIN_TOKEN" in respuesta.json()["detail"] and "vendedor" in respuesta.json()["detail"]
    # RF-5 CA2: sin ADMIN_TOKEN tampoco se cambia el resto de la configuración; leerla sigue siendo público.
    assert client.patch("/api/configuracion", json={"horario": "de prueba"}).status_code == 403
    assert client.get("/api/configuracion").json()["horario"] == ""


@pytest.mark.parametrize(
    "cuerpo",
    [
        {"vendedor_tipo": "empresa"},
        {"vendedor_nombre": "Otro de Ejemplo"},
        {"vendedor_nit": ""},  # borrar también es escribir
        {"vendedor_nit": "900000000-4"},  # 403 antes de validar el NIT
        {"vendedor_nombre": "", "horario": "otro"},
    ],
)
def test_sin_admin_token_no_se_escriben_los_datos_del_vendedor(client, monkeypatch, cuerpo):
    monkeypatch.setattr("app.main.ADMIN_TOKEN", TOKEN)
    datos = {"vendedor_tipo": "natural", "vendedor_nombre": NOMBRE, "vendedor_nit": NIT}
    assert guardar(client, {**datos, "horario": "de prueba"}).status_code == 200
    monkeypatch.setattr("app.main.ADMIN_TOKEN", "")

    for respuesta in (client.patch("/api/configuracion", json=cuerpo), guardar(client, cuerpo)):
        assert respuesta.status_code == 403
        assert "ADMIN_TOKEN" in respuesta.json()["detail"] and "vendedor" in respuesta.json()["detail"]
    assert client.get("/api/configuracion").json()["horario"] == "de prueba"
    monkeypatch.setattr("app.main.ADMIN_TOKEN", TOKEN)
    assert vendedor(client) == datos


def test_guardar_otros_datos_conserva_los_del_vendedor(client, con_token):
    datos = {"vendedor_tipo": "empresa", "vendedor_nombre": NOMBRE, "vendedor_nit": NIT}
    guardar(client, datos)

    assert guardar(client, {"horario": "de prueba", "whatsapp_numero": "571234567890"}).status_code == 200

    assert vendedor(client) == datos


# RF-25 CA1


def urls_de_la_app() -> list[str]:
    """Todas las rutas GET de la app (con 1 y con un id inexistente) y todos los archivos estáticos."""
    rutas = {r.path for r in app.routes if "GET" in (getattr(r, "methods", None) or ())}
    urls = {re.sub(r"\{[^}]+\}", valor, ruta) for ruta in rutas for valor in ("1", "999999")}
    urls |= {f"/static/{a.relative_to(STATIC_DIR).as_posix()}" for a in STATIC_DIR.rglob("*") if a.is_file()}
    return sorted(urls | {"/api/productos?incluir_inactivos=true", "/no-existe"})


@pytest.mark.parametrize("token", [TOKEN, ""], ids=["con ADMIN_TOKEN", "sin ADMIN_TOKEN"])
def test_el_nit_solo_aparece_en_terminos(client, monkeypatch, token):
    datos = {"vendedor_nombre": NOMBRE, "vendedor_nit": NIT}
    monkeypatch.setattr("app.main.ADMIN_TOKEN", TOKEN)  # sembrar al vendedor lo exige (CA9)
    respuestas = {"PATCH": guardar(client, datos)}
    assert respuestas["PATCH"].status_code == 200
    monkeypatch.setattr("app.main.ADMIN_TOKEN", token)
    respuestas["PATCH del vendedor"] = guardar(client, datos)
    assert respuestas["PATCH del vendedor"].status_code == (200 if token else 403)
    respuestas["PATCH de otro dato"] = guardar(client, {"horario": "de prueba"})
    respuestas["PATCH con error"] = guardar(client, {"vendedor_tipo": "otra"})
    respuestas["PATCH con nulo"] = guardar(client, {**datos, "horario": None})  # el 422 repite el cuerpo
    respuestas["PATCH con nombre largo"] = guardar(client, {"vendedor_nombre": NOMBRE * 20})
    # Sin ADMIN_TOKEN el 403 llega antes que la validación (RF-5 CA2); con él, el 422 que repite el cuerpo.
    assert [respuestas[n].status_code for n in ("PATCH con nulo", "PATCH con nombre largo")] == (
        [422, 422] if token else [403, 403]
    )
    respuestas["PATCH sin token"] = client.patch("/api/configuracion", json={"horario": "de prueba"})
    respuestas["pedido"] = client.post("/api/pedidos", json={
        "cliente": "Cliente de Prueba", "telefono": "3000000000", "autoriza_datos": True,
        "items": [{"producto_id": 1, "cantidad": 1}],
    })
    urls = urls_de_la_app()
    assert {"/", "/terminos", "/privacidad", "/api/configuracion/vendedor", "/sitemap.xml"} <= set(urls)
    for url in urls:  # sin token
        respuestas[url] = client.get(url)

    for nombre, respuesta in respuestas.items():
        assert contiene_nit(respuesta.text) == (nombre == "/terminos"), nombre
        assert (NOMBRE in respuesta.text) == (nombre in ("/terminos", "/privacidad")), nombre


@pytest.mark.parametrize(
    ("tipo", "rotulo", "terminos", "privacidad"),
    [
        ("natural", "Nombre completo:", "Vende una persona natural.", "La persona natural dueña de la tienda"),
        ("empresa", "Razón social:", "Vende una empresa.", "La empresa dueña de la tienda"),
    ],
)
def test_los_textos_y_rotulos_dependen_del_tipo(client, con_token, tipo, rotulo, terminos, privacidad):
    guardar(client, {"vendedor_tipo": tipo, "vendedor_nombre": "<b>Ejemplo</b>", "vendedor_nit": NIT})
    paginas = {ruta: client.get(ruta).text for ruta in ("/terminos", "/privacidad")}

    assert terminos in paginas["/terminos"] and privacidad in paginas["/privacidad"]
    for pagina in paginas.values():
        assert rotulo in pagina and "&lt;b&gt;Ejemplo&lt;/b&gt;" in pagina
        assert ("persona natural" in pagina) == (tipo == "natural")


# RF-25 CA11


def test_solo_terminos_se_oculta_a_los_buscadores(client):
    meta = '<meta name="robots" content="noindex">'

    terminos = client.get("/terminos")
    assert terminos.headers["x-robots-tag"] == "noindex" and meta in terminos.text
    for ruta in ("/", "/privacidad", "/cambios-devoluciones-garantia"):
        respuesta = client.get(ruta)
        assert "x-robots-tag" not in respuesta.headers and "noindex" not in respuesta.text
    assert "/terminos" not in client.get("/robots.txt").text
    assert "/terminos" not in client.get("/sitemap.xml").text
    assert 'href="/terminos"' in client.get("/").text


# RF-24 CA4 y CA6 (interfaz; recorridas también en el navegador)


def test_pie_sin_datos_del_vendedor(client):
    comun = client.get("/static/js/comun.js").text

    assert "vendedor" not in comun
    assert '["Medios de pago", [' in comun


def test_admin_pide_los_datos_del_vendedor_aparte_y_avisa(client):
    pagina = client.get("/admin").text
    admin = client.get("/static/js/admin.js").text

    for campo in VACIO:
        assert re.search(rf'<(input|select) name="{campo}"[^>]* disabled>', pagina), campo
    assert "Persona natural" in pagina and "Empresa" in pagina and "Nombre completo" in pagina
    aviso = pagina[pagina.index('id="aviso-nit"'):].split("</p>")[0]
    for frase in ("«Términos y condiciones»", "número de cédula", "dejarlo vacío"):
        assert frase in aviso
    assert 'adminApi("/api/configuracion/vendedor")' in admin
    assert "vendedorGuardado ? modificados(camposVendedor(), vendedorGuardado) : []" in admin
