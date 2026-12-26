"""Límites contra abuso (RF-27)."""

import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app import limites, main
from app.limites import PEDIDOS, TOKEN_FALLIDO, Limite, LimiteDeTokens
from app.main import app

ADMIN = {"X-Admin-Token": "token-de-prueba"}  # el token ficticio de conftest.py (RF-5 CA2)

TOKEN = "token-de-prueba"
IP_A, IP_B = "203.0.113.1", "203.0.113.2"  # rangos de documentación
IP_PROXY = "172.18.0.2"  # el proxy dentro de la red de Docker
ENORME = 2**63


def pedido(*cantidades, producto_id=1, cliente="Ana Prueba"):
    return {
        "cliente": cliente,
        "telefono": "3000000000",
        "autoriza_datos": True,
        "items": [{"producto_id": producto_id, "cantidad": c} for c in cantidades or (1,)],
    }


def stock(client, producto_id=1):
    return client.get(f"/api/productos/{producto_id}").json()["stock"]


def desde(ip, aplicacion=app):
    """Otro cliente sobre la misma BD (la fixture `client` ya arrancó la app)."""
    return TestClient(aplicacion, client=(ip, 50000))


def agotar_pedidos(cliente_http, **kwargs):
    """Pedidos sin stock que gastar: el producto no existe, pero cuentan para el límite."""
    for _ in range(PEDIDOS.maximo):
        assert cliente_http.post("/api/pedidos", json=pedido(producto_id=999), **kwargs).status_code == 400


@pytest.fixture
def con_token(monkeypatch):
    monkeypatch.setattr(main, "ADMIN_TOKEN", TOKEN)


# ---------- CA1: pedidos ----------


def test_demasiados_pedidos_dan_429_sin_descontar_stock(client):
    agotar_pedidos(client)
    antes = stock(client)
    r = client.post("/api/pedidos", json=pedido())
    assert r.status_code == 429
    assert "Espera 10 minutos" in r.json()["detail"]
    assert 0 < int(r.headers["Retry-After"]) <= PEDIDOS.segundos
    assert stock(client) == antes


def test_el_limite_es_por_ip(client):
    agotar_pedidos(desde(IP_A))
    assert desde(IP_A).post("/api/pedidos", json=pedido()).status_code == 429
    assert desde(IP_B).post("/api/pedidos", json=pedido()).status_code == 201


def test_la_ventana_se_desliza():
    ahora = [0.0]
    limite = Limite(maximo=2, segundos=60, reloj=lambda: ahora[0])
    assert limite.anotar("a") == 0
    ahora[0] = 30
    assert limite.anotar("a") == 0
    assert limite.anotar("a") == 30
    assert limite.anotar("b") == 0
    ahora[0] = 60  # sale la primera marca
    assert limite.anotar("a") == 0
    assert limite.espera("a") == 30


def test_el_limite_no_acumula_claves_sin_tope(monkeypatch):
    monkeypatch.setattr(limites, "MAX_CLAVES", 3)
    limite = Limite(maximo=1, segundos=60)
    for n in range(10):
        limite.anotar(str(n))
    assert len(limite._marcas) == 3


# ---------- CA2: token ----------


def malos(n):
    """Cabeceras con `n` tokens incorrectos distintos: solo los distintos cuentan (RF-27 CA2)."""
    return [{"X-Admin-Token": f"malo-{i}"} for i in range(n)]


def test_tras_10_tokens_distintos_el_token_queda_bloqueado(client, con_token):
    malo = {"X-Admin-Token": "otro"}
    for cabeceras in malos(TOKEN_FALLIDO.maximo):
        assert client.get("/api/pedidos", headers=cabeceras).status_code == 401
    for cabeceras in (malo, {"X-Admin-Token": TOKEN}):
        r = client.get("/api/pedidos", headers=cabeceras)
        assert r.status_code == 429
        assert "Espera 15 minutos" in r.json()["detail"]
        assert int(r.headers["Retry-After"]) > 0
    # También en el resto de la administración; el catálogo público sigue.
    buena = {"X-Admin-Token": TOKEN}
    assert client.get("/api/productos?incluir_inactivos=true", headers=buena).status_code == 429
    assert client.delete("/api/productos/1", headers=buena).status_code == 429
    assert client.get("/api/productos").status_code == 200
    assert desde(IP_B).get("/api/pedidos", headers=buena).status_code == 200


def test_sin_token_y_con_el_correcto_no_cuentan(client, con_token):
    for _ in range(TOKEN_FALLIDO.maximo * 2):
        assert client.get("/api/pedidos").status_code == 401
        assert client.get("/api/pedidos", headers={"X-Admin-Token": TOKEN}).status_code == 200
    assert client.get("/api/pedidos", headers={"X-Admin-Token": "otro"}).status_code == 401


def test_repetir_el_mismo_token_incorrecto_no_bloquea(client, con_token):
    malo = {"X-Admin-Token": "token-mal-escrito"}
    for _ in range(30):
        r = client.get("/api/pedidos", headers=malo)
        assert r.status_code == 401
        assert r.headers["X-Intentos-Restantes"] == str(TOKEN_FALLIDO.maximo - 1)
    assert client.get("/api/pedidos", headers={"X-Admin-Token": TOKEN}).status_code == 200


def test_el_recuento_de_intentos_baja_con_cada_token_distinto(client, con_token):
    for n, cabeceras in enumerate(malos(TOKEN_FALLIDO.maximo), start=1):
        r = client.get("/api/pedidos", headers=cabeceras)
        assert r.status_code == 401
        assert r.json()["detail"] == "Token de administración inválido"
        assert r.headers["X-Intentos-Restantes"] == str(TOKEN_FALLIDO.maximo - n)
    # Sin token no hay recuento: no cuenta.
    assert "X-Intentos-Restantes" not in client.get("/api/pedidos").headers


def test_el_11_token_distinto_da_429_y_tras_la_ventana_el_correcto_entra(client, con_token, monkeypatch):
    ahora = [1000.0]
    monkeypatch.setattr(TOKEN_FALLIDO, "reloj", lambda: ahora[0])
    for cabeceras in malos(TOKEN_FALLIDO.maximo):
        assert client.get("/api/pedidos", headers=cabeceras).status_code == 401
    for cabeceras in ({"X-Admin-Token": "malo-nuevo"}, {"X-Admin-Token": "malo-0"}, {"X-Admin-Token": TOKEN}):
        r = client.get("/api/pedidos", headers=cabeceras)
        assert r.status_code == 429
        assert r.headers["Retry-After"] == str(TOKEN_FALLIDO.segundos)
        assert "X-Intentos-Restantes" not in r.headers
    # El bloqueo no se alarga: las peticiones bloqueadas no se anotan.
    ahora[0] += TOKEN_FALLIDO.segundos - 60
    r = client.get("/api/pedidos", headers={"X-Admin-Token": TOKEN})
    assert r.status_code == 429
    assert r.headers["Retry-After"] == "60"
    assert "Espera 1 minuto " in r.json()["detail"]
    ahora[0] += 60
    assert client.get("/api/pedidos", headers={"X-Admin-Token": TOKEN}).status_code == 200


def test_repetir_un_token_no_renueva_su_hora():
    ahora = [0.0]
    limite = LimiteDeTokens(maximo=2, segundos=60, reloj=lambda: ahora[0])
    assert limite.comprobar("ip", "a", correcto=False) == (0, 1)
    ahora[0] = 50
    assert limite.comprobar("ip", "a", correcto=False) == (0, 1)  # repetido: ni suma ni renueva
    assert limite.comprobar("ip", "b", correcto=False) == (0, 0)
    assert limite.comprobar("ip", "bueno", correcto=True) == (10, 0)  # bloqueada hasta que caduque "a"
    ahora[0] = 60
    assert limite.comprobar("ip", "bueno", correcto=True) == (0, 1)
    assert limite.comprobar("otra", "a", correcto=False) == (0, 1)  # cada IP lleva su cuenta


def test_mayusculas_y_variantes_cuentan_como_tokens_distintos(client, con_token):
    # Tal como llegan a la app, cada variante es un token distinto: no se pueden probar varios como uno.
    variantes = ["Otro", "otro", "OTRO", "otro ", " otro", "otr0", "0tro", "otro1", "otro2", "otro3"]
    for n, token in enumerate(variantes, start=1):
        r = client.get("/api/pedidos", headers={"X-Admin-Token": token})
        assert r.status_code == 401
        assert r.headers["X-Intentos-Restantes"] == str(TOKEN_FALLIDO.maximo - n)
    assert client.get("/api/pedidos", headers={"X-Admin-Token": "OtRo"}).status_code == 429


def test_no_se_guarda_ningun_token_en_claro(client, con_token):
    client.get("/api/pedidos", headers={"X-Admin-Token": "secreto-mal-escrito"})
    (huellas,) = TOKEN_FALLIDO._marcas.values()
    assert all(isinstance(h, bytes) and b"secreto" not in h for h in huellas)
    assert "secreto" not in repr(TOKEN_FALLIDO.__dict__)


def test_el_limite_de_tokens_no_acumula_claves_sin_tope(monkeypatch):
    monkeypatch.setattr(limites, "MAX_CLAVES", 3)
    limite = LimiteDeTokens(maximo=2, segundos=60)
    for n in range(10):
        limite.comprobar(str(n), "malo", correcto=False)
        limite.comprobar(str(n), "otro", correcto=False)
    assert len(limite._marcas) == 3
    assert all(len(h) == 2 for h in limite._marcas.values())


def test_peticiones_a_la_vez_con_el_mismo_token_cuentan_una_vez():
    limite = LimiteDeTokens(maximo=10, segundos=60)
    with ThreadPoolExecutor(max_workers=16) as hilos:
        resultados = list(hilos.map(lambda _: limite.comprobar("ip", "malo", correcto=False), range(200)))
    assert set(resultados) == {(0, 9)}


class MarcasLentas(dict):
    """Se detienen al anotar, entre la comprobación y la escritura: sin el candado, los hilos
    comprobarían todos el mismo estado y anotarían de más."""

    def __setitem__(self, clave, valor):
        time.sleep(0.05)
        super().__setitem__(clave, valor)


def limite_lento():
    limite = LimiteDeTokens(maximo=10, segundos=60)
    limite.comprobar("ip", "previo", correcto=False)
    limite._marcas["ip"] = MarcasLentas(limite._marcas["ip"])
    return limite


def a_la_vez(n, funcion):
    salida = Barrier(n)

    def tarea(i):
        salida.wait()
        return funcion(i)

    with ThreadPoolExecutor(max_workers=n) as hilos:
        return list(hilos.map(tarea, range(n)))


def test_a_la_vez_los_tokens_distintos_no_pasan_del_maximo():
    limite = limite_lento()
    resultados = a_la_vez(15, lambda i: limite.comprobar("ip", f"malo-{i}", correcto=False))
    assert sum(espera == 0 for espera, _ in resultados) == 9  # solo caben 9 más
    assert len(limite._marcas["ip"]) == 10
    assert sorted(r for e, r in resultados if e == 0) == list(range(9))


def test_a_la_vez_el_mismo_token_cuenta_una_vez():
    limite = limite_lento()
    resultados = a_la_vez(8, lambda _: limite.comprobar("ip", "malo", correcto=False))
    assert set(resultados) == {(0, 8)}
    assert len(limite._marcas["ip"]) == 2


def test_token_con_caracteres_no_ascii_da_401(client, con_token):
    r = client.get("/api/pedidos", headers={"X-Admin-Token": "contraseña".encode("latin-1")})
    assert r.status_code == 401


# ---------- CA3 y CA4: proxy ----------


def reenviado(ip):
    return {"X-Forwarded-For": ip}


def test_con_el_proxy_declarado_se_limita_por_la_ip_real(client):
    proxy = desde(IP_PROXY, ProxyHeadersMiddleware(app, trusted_hosts="172.18.0.0/16"))
    agotar_pedidos(proxy, headers=reenviado(IP_A))
    assert proxy.post("/api/pedidos", json=pedido(), headers=reenviado(IP_A)).status_code == 429
    assert proxy.post("/api/pedidos", json=pedido(), headers=reenviado(IP_B)).status_code == 201


def test_la_cabecera_de_un_desconocido_no_cambia_su_identidad(client):
    atacante = desde(IP_A, ProxyHeadersMiddleware(app, trusted_hosts="172.18.0.0/16"))
    for n in range(PEDIDOS.maximo):
        atacante.post("/api/pedidos", json=pedido(producto_id=999), headers=reenviado(f"198.51.100.{n}"))
    r = atacante.post("/api/pedidos", json=pedido(), headers=reenviado("198.51.100.200"))
    assert r.status_code == 429


def test_con_un_proxy_sin_declarar_no_se_bloquea_a_todos(client, con_token, monkeypatch, caplog):
    monkeypatch.setattr(limites, "_aviso_proxy_dado", False)
    proxy = desde(IP_PROXY)
    for n in range(PEDIDOS.maximo + 1):
        r = proxy.post("/api/pedidos", json=pedido(producto_id=999), headers=reenviado(f"198.51.100.{n}"))
        assert r.status_code == 400
    for cabeceras in malos(TOKEN_FALLIDO.maximo + 1):
        r = proxy.get("/api/pedidos", headers={**reenviado(IP_A), **cabeceras})
        assert r.status_code == 401
        assert "X-Intentos-Restantes" not in r.headers  # sin límite no hay recuento que mostrar
    assert caplog.text.count("FORWARDED_ALLOW_IPS") == 1


def test_en_ipv6_el_limite_es_por_red_64(client):
    agotar_pedidos(desde("2001:db8::1"))
    assert desde("2001:db8::2").post("/api/pedidos", json=pedido()).status_code == 429
    assert desde("2001:db8:0:1::1").post("/api/pedidos", json=pedido()).status_code == 201


# ---------- CA5: números fuera de rango ----------


@pytest.mark.parametrize("numero", [ENORME, -ENORME - 1])
@pytest.mark.parametrize(
    "metodo, ruta",
    [
        ("get", "/api/productos/{}"),
        ("get", "/producto/{}"),
        ("patch", "/api/productos/{}"),
        ("delete", "/api/productos/{}"),
        ("delete", "/api/productos/{}/definitivo"),
        ("delete", "/api/productos/1/imagenes/{}"),
        ("delete", "/api/categorias/{}"),
    ],
)
def test_un_id_enorme_en_la_ruta_da_404(client, numero, metodo, ruta):
    r = client.request(metodo.upper(), ruta.format(numero), json={} if metodo == "patch" else None, headers=ADMIN)
    assert r.status_code == 404


def test_un_id_de_pedido_enorme_da_404(client, con_token):
    cabeceras = {"X-Admin-Token": TOKEN}
    assert client.get(f"/api/pedidos/{ENORME}", headers=cabeceras).status_code == 404
    r = client.patch(f"/api/pedidos/{ENORME}", json={"estado": "cancelado"}, headers=cabeceras)
    assert r.status_code == 404


def test_un_producto_id_enorme_en_el_pedido_da_400(client):
    r = client.post("/api/pedidos", json=pedido(producto_id=ENORME))
    assert r.status_code == 400
    assert r.json()["detail"].startswith("Productos inexistentes")


def test_una_categoria_id_enorme_da_422(client):
    r = client.patch("/api/productos/1", json={"categoria_id": ENORME}, headers=ADMIN)
    assert r.status_code == 422
    assert r.json()["detail"] == "La categoría no existe"


@pytest.mark.parametrize("campo", ["producto_id", "cantidad"])
@pytest.mark.parametrize("valor", ["1e400", "-1e400", "NaN"])
def test_un_numero_no_finito_da_422(client, campo, valor):
    item = {"producto_id": "1", "cantidad": "1", campo: valor}
    cuerpo = (
        '{"cliente":"Ana","telefono":"3000000000","autoriza_datos":true,"items":'
        f'[{{"producto_id":{item["producto_id"]},"cantidad":{item["cantidad"]}}}]}}'
    )
    r = client.post("/api/pedidos", content=cuerpo, headers={"Content-Type": "application/json"})
    assert r.status_code == 422


# ---------- CA6: máximo por producto ----------


@pytest.mark.parametrize("cantidades", [(100,), (50, 50), (99, 99, 99, 99, 99)])
def test_mas_de_99_por_producto_da_422_sin_descontar(client, cantidades):
    antes = stock(client)
    r = client.post("/api/pedidos", json=pedido(*cantidades))
    assert r.status_code == 422
    assert "máximo 99 unidades de cada producto" in r.json()["detail"][0]["msg"]
    assert stock(client) == antes


def test_99_repartidas_en_lineas_se_admiten(client):
    client.patch("/api/productos/1", json={"stock": 200}, headers=ADMIN)
    cuerpo = pedido(50, 49)
    cuerpo["items"].append({"producto_id": 2, "cantidad": 1})  # el tope es por producto
    r = client.post("/api/pedidos", json=cuerpo)
    assert r.status_code == 201
    assert stock(client) == 101


# ---------- CA7: textos en blanco ----------


def mensaje(r):
    assert r.status_code == 422
    return r.json()["detail"][0]["msg"].removeprefix("Value error, ")


@pytest.mark.parametrize(
    "campo, valor, esperado",
    [
        ("nombre", "   ", "El nombre del producto no puede quedar en blanco"),
        ("nombre", " a ", "El nombre del producto debe tener al menos 2 caracteres"),
        ("descripcion", "   ", "La descripción del producto no puede quedar en blanco"),
    ],
)
def test_textos_en_blanco_de_un_producto(client, campo, valor, esperado):
    antes = client.get("/api/productos/1").json()
    total = len(client.get("/api/productos").json())
    nuevo = {"nombre": "Nuevo", "categoria_id": 1, "descripcion": "x", "precio": 1, "stock": 1}
    assert mensaje(client.post("/api/productos", json={**nuevo, campo: valor}, headers=ADMIN)) == esperado
    assert mensaje(client.patch("/api/productos/1", json={campo: valor}, headers=ADMIN)) == esperado
    assert client.get("/api/productos/1").json() == antes
    assert len(client.get("/api/productos").json()) == total


def test_nombre_de_categoria_en_blanco(client):
    antes = client.get("/api/categorias").json()
    esperado = "El nombre de la categoría no puede quedar en blanco"
    assert mensaje(client.post("/api/categorias", json={"nombre": "  "}, headers=ADMIN)) == esperado
    ruta = f"/api/categorias/{antes[0]['id']}"
    assert mensaje(client.patch(ruta, json={"nombre": "  "}, headers=ADMIN)) == esperado
    assert client.get("/api/categorias").json() == antes


def test_nombre_del_cliente_en_blanco(client):
    antes = stock(client)
    r = client.post("/api/pedidos", json=pedido(cliente="    "))
    assert mensaje(r) == "El nombre del cliente no puede quedar en blanco"
    assert stock(client) == antes


def test_la_documentacion_de_la_api_sigue_generandose(client):
    assert client.get("/openapi.json").status_code == 200


@pytest.mark.parametrize(
    "campo, maximo, esperado",
    [
        ("nombre", 120, "String should have at most 120 characters"),
        ("descripcion", 2000, "La descripción del producto admite hasta 2.000 caracteres y tiene 2.001"),  # RF-35 CA1
    ],
)
def test_texto_demasiado_largo_de_un_producto(client, campo, maximo, esperado):
    nuevo = {"nombre": "Nuevo", "categoria_id": 1, "descripcion": "x", "precio": 1, "stock": 1}
    largo = "a" * (maximo + 1)
    antes = client.get("/api/productos/1").json()
    for r in (
        client.post("/api/productos", json={**nuevo, campo: largo}, headers=ADMIN),
        client.patch("/api/productos/1", json={campo: largo}, headers=ADMIN),
    ):
        assert r.status_code == 422
        error = r.json()["detail"][0]
        assert error["type"] == "string_too_long"
        assert error["msg"] == esperado
    assert client.get("/api/productos/1").json() == antes
    # Los espacios de los extremos se recortan antes de medir.
    justo = f"  {'a' * maximo}  "
    assert client.patch("/api/productos/1", json={campo: justo}, headers=ADMIN).status_code == 200


# ---------- CA8: /admin muestra los intentos ----------


def test_admin_muestra_los_intentos_del_token(client):
    html = client.get("/admin").text
    admin = client.get("/static/js/admin.js").text
    comun = client.get("/static/js/comun.js").text
    assert 'id="aviso-token"' in html and 'id="aviso-admin"' in html  # el aviso del 403 sigue
    assert "error.cabeceras = resp.headers" in comun
    assert 'get("X-Intentos-Restantes")' in admin and 'get("Retry-After")' in admin
    assert "function mensajeToken" in admin and "avisarToken(err.message)" in admin
    # Un 403 sigue yendo a #aviso-admin, y los avisos del token no se repiten en un toast.
    assert "if (err.status === 403) avisarAdminCerrada(err.message);" in admin
    assert "if (err.avisoToken) return;" in admin
    assert "if (!e.target.value.trim()) avisarToken();" in admin  # vaciar el token quita el aviso
