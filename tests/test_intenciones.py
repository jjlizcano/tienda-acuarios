"""RF-36. El cliente de pruebas comparte la app, nunca una sesión SQL entre peticiones."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta
from hashlib import sha256
from threading import Barrier, Event
from uuid import UUID, uuid4

import pytest
from alembic import command
from sqlalchemy import event, func, select
from sqlalchemy.exc import IntegrityError

from app import capacidad, intenciones, main, pedidos
from app.database import SessionLocal, engine
from app.migraciones import configuracion_alembic, migrar_bd
from app.models import Configuracion, IntencionPedido, Pedido, Producto
from app.seed import CLAVE_WHATSAPP

RUTA = "/api/pedidos"
CLAVE = str(uuid4())
DATOS = {
    "cliente": "Cliente  Centinela", "telefono": "000 0000", "autoriza_datos": True,
    "items": [{"producto_id": 1, "cantidad": 1}],
}


@pytest.fixture(autouse=True)
def habilitar_v1_en_ensayo(monkeypatch, presupuesto_ficticio):
    monkeypatch.setattr(intenciones, "fase", intenciones.Fase.ENSAYO_OPCIONAL)


def cabeceras(clave=CLAVE):
    return {"Idempotency-Key": clave, "X-Pedido-Version": "1", "X-Pedido-Referencia": str(uuid4())}


def enviar(client, ruta="", clave=CLAVE, **cambios):
    h = cabeceras(clave)
    r = client.post(RUTA + ruta, headers=h, json=None if ruta else DATOS | cambios)
    assert r.headers["cache-control"] == "no-store"
    assert CLAVE not in r.text
    if r.status_code != 429:
        assert r.headers["x-pedido-referencia"] == h["X-Pedido-Referencia"]
        assert r.headers["x-pedido-version"] == "1"
    if r.status_code >= 400 or ruta:
        assert "Centinela" not in r.text and "000 0000" not in r.text
    if r.status_code in (200, 201, 400):
        assert r.json()["referencia"] == h["X-Pedido-Referencia"]
        assert r.json()["version"] == 1
    return r


def balance():
    with SessionLocal() as db:
        return (
            db.scalar(select(func.count()).select_from(IntencionPedido)),
            db.scalar(select(func.count()).select_from(Pedido)),
            db.get(Producto, 1).stock,
        )


def test_cabeceras_y_validacion_privadas(client, caplog):
    h = cabeceras()
    for nombre in h:
        for valor in (None, "", h[nombre] + "," + h[nombre], "repetida"):
            invalida = [(k, v) for k, v in h.items() if k != nombre]
            if valor is not None:
                invalida += [(nombre, h[nombre])] * 2 if valor == "repetida" else [(nombre, valor)]
            r = client.post(RUTA, headers=invalida, json=DATOS)
            assert r.status_code == 422 and CLAVE not in r.text
            assert r.headers["cache-control"] == "no-store"
    for clave in ("AAAAAAAA-AAAA-4AAA-AAAA-AAAAAAAAAAAA", UUID(CLAVE).hex, str(UUID(int=0)), h["X-Pedido-Referencia"]):
        assert client.post(RUTA, headers=h | {"Idempotency-Key": clave}, json=DATOS).status_code == 422
    for cambios in ({"autoriza_datos": False}, {"items": [{"producto_id": 1, "cantidad": 100}]}):
        r = enviar(client, **cambios)
        assert r.status_code == 422
        assert set(r.json()["detail"][0]) == {"type", "loc", "msg"}
    assert balance()[:2] == (0, 0)
    assert CLAVE not in caplog.text and "Centinela" not in caplog.text


def test_repetir_historico_y_consentimiento(client, monkeypatch):
    a, b = DATOS["items"][0], {"producto_id": 2, "cantidad": 1}
    alta = enviar(client, items=[a, b, a])
    assert alta.status_code == 201 and alta.json()["repetido"] is False
    with SessionLocal.begin() as db:
        intento = db.get_one(IntencionPedido, sha256(UUID(CLAVE).bytes).digest())
        pedido = db.get_one(Pedido, intento.pedido_id)
        db.get(Producto, 1).activo = False
        db.get(Producto, 2).precio = 1
        db.get(Configuracion, CLAVE_WHATSAPP).valor = ""
    monkeypatch.setattr(main, "VERSION_PRIVACIDAD", "otra")
    engine.dispose()
    lineas = [b, dict(a, cantidad=2)]
    r = enviar(client, items=lineas, cliente="  Cliente  Centinela ")
    assert r.status_code == 200 and r.json()["repetido"] is True
    assert alta.json()["creado_en"].endswith("Z")
    for campo in ("id", "total", "items", "vence_en", "creado_en"):
        assert r.json()[campo] == alta.json()[campo]
    assert r.json()["whatsapp_url"].startswith("https://wa.me/?")
    assert enviar(client, items=lineas, autoriza_datos=False).status_code == 422
    for cambios in ({"telefono": "0000000"}, {"cliente": "Cliente Centinela"}, {"items": [b]}):
        assert enviar(client, **({"items": lineas} | cambios)).status_code == 409
    with SessionLocal() as db:
        actual = db.get(Pedido, pedido.id)
        assert actual.autorizacion_version == pedido.autorizacion_version
        assert actual.autorizacion_en == pedido.autorizacion_en


def test_consultar_y_cerrar(client):
    assert enviar(client, "/consultar").json()["estado"] == "ausente"
    assert balance()[:2] == (0, 0)
    for _ in range(2):
        assert enviar(client, "/cerrar").json()["estado"] == "cerrada"
    assert enviar(client).status_code == 409
    assert balance()[:2] == (1, 0)


def test_contrato_y_limite_compartido(client):
    rutas = client.get("/openapi.json").json()["paths"]
    for ruta in ("", "/cerrar", "/consultar"):
        contrato = rutas[RUTA + ruta]["post"]
        assert {p["name"]: p["required"] for p in contrato["parameters"]} == {
            nombre: bool(ruta) for nombre in cabeceras()
        }
        if ruta:
            assert client.post(RUTA + ruta).status_code == 422
    assert {"200", "201", "400", "409", "422", "429", "503"} <= rutas[RUTA]["post"]["responses"].keys()
    for _ in range(18):
        assert enviar(client, "/consultar").status_code == 200
    r = enviar(client, "/cerrar")
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0
    assert balance()[:2] == (0, 0)


def test_repeticion_durante_anonimizacion(client):
    alta = enviar(client).json()
    with SessionLocal() as db:
        pedidos.cambiar_estado(db, alta["id"], pedidos.CANCELADO)
    barrera = Barrier(2)

    def borrar():
        with SessionLocal() as db:
            barrera.wait(10)
            pedidos.anonimizar(db, alta["id"])

    with ThreadPoolExecutor(1) as grupo:
        futuro = grupo.submit(borrar)
        barrera.wait(10)
        assert enviar(client).status_code == 409
        futuro.result()
    assert enviar(client, "/cerrar").json()["estado"] == "creada"
    with SessionLocal() as db:
        assert db.get(Pedido, alta["id"]).telefono == ""
    assert balance()[:2] == (1, 1)


def test_dos_cierres_no_se_pierden_al_reiniciar(client):
    with ThreadPoolExecutor(2) as grupo:
        resultados = list(grupo.map(lambda _: enviar(client, "/cerrar"), range(2)))
    assert all(r.json()["estado"] == "cerrada" for r in resultados)
    engine.dispose()
    with pytest.raises(RuntimeError, match="huellas"):
        command.downgrade(configuracion_alembic(), "0011")
    assert enviar(client).status_code == 409
    assert balance()[:2] == (1, 0)


def test_rechazo_revierte_segunda_linea_y_cierra(client):
    stock = balance()[2]
    r = enviar(client, items=DATOS["items"] + [{"producto_id": 2, "cantidad": 99}])
    assert r.status_code == 400 and r.json()["estado"] == "cerrada"
    assert balance() == (1, 0, stock)
    assert enviar(client).status_code == 409
    assert enviar(client, clave=str(uuid4())).status_code == 201


@pytest.mark.parametrize("misma", [True, False])
def test_ultima_unidad(client, misma, monkeypatch):
    with SessionLocal.begin() as db:
        db.get(Producto, 1).stock = 1
    barrera = Barrier(2)
    original = intenciones.reclamar

    def sincronizar(db, huella):
        db.connection()
        barrera.wait(timeout=10)
        return original(db, huella)

    monkeypatch.setattr(intenciones, "reclamar", sincronizar)
    with ThreadPoolExecutor(2) as grupo:
        resultados = list(grupo.map(lambda c: enviar(client, clave=c), [CLAVE, CLAVE if misma else str(uuid4())]))
    assert sorted(r.status_code for r in resultados) == ([200, 201] if misma else [201, 400])
    assert balance() == (1 if misma else 2, 1, 0)


@pytest.mark.parametrize("primero", ["alta", "cierre", "fallo"])
def test_escritor_en_curso(client, monkeypatch, primero, caplog):
    stock = balance()[2]
    dentro, competidor = Event(), Event()
    original = intenciones.reclamar
    respuesta = main.respuesta_pedido

    def sincronizar(db, huella):
        if dentro.is_set():
            competidor.set()
            return original(db, huella)
        resultado = original(db, huella)
        dentro.set()
        assert competidor.wait(10)
        return resultado

    def fallar(db, pedido):
        monkeypatch.setattr(main, "respuesta_pedido", respuesta)
        raise RuntimeError("Centinela " + CLAVE)

    monkeypatch.setattr(intenciones, "reclamar", sincronizar)
    if primero == "fallo":
        monkeypatch.setattr(main, "respuesta_pedido", fallar)
    with ThreadPoolExecutor(2) as grupo:
        a = grupo.submit(enviar, client, "/cerrar" if primero == "cierre" else "")
        assert dentro.wait(10)
        b = grupo.submit(enviar, client, "/cerrar" if primero == "alta" else "")
        ra, rb = a.result(), b.result()
    if primero == "cierre":
        assert ra.json()["estado"] == "cerrada" and rb.status_code == 409
        assert balance() == (1, 0, stock)
    else:
        assert (ra.status_code, rb.status_code) == ((500, 201) if primero == "fallo" else (201, 200))
        assert rb.json()["estado"] == "creada"
        assert balance() == (1, 1, stock - 1)
    assert CLAVE not in caplog.text and "Centinela" not in caplog.text


def test_vencimiento_sin_efectos_y_espera(client, monkeypatch):
    stock = balance()[2]
    alta = enviar(client).json()
    limite = datetime.fromisoformat(alta["vence_en"])
    assert enviar(client, "/consultar").json()["recuperable"]
    monkeypatch.setattr(pedidos, "ahora", lambda: limite)
    estado = enviar(client, "/consultar").json()
    assert not estado["recuperable"] and estado["vence_en"] is None
    assert set(estado) == {"estado", "referencia", "version", "recuperable", "vence_en"}
    assert balance() == (1, 1, stock - 1)
    inicio = limite - pedidos.PLAZO_PENDIENTE
    monkeypatch.setattr(pedidos, "ahora", lambda: inicio)
    esperando = Event()

    def antes(conn, cursor, sql, *args):
        if sql.startswith("INSERT INTO intenciones_pedido"):
            esperando.set()

    event.listen(engine, "before_cursor_execute", antes)
    try:
        with ThreadPoolExecutor(1) as grupo, engine.connect() as escritor:
            escritor.exec_driver_sql("BEGIN IMMEDIATE")
            futuro = grupo.submit(enviar, client)
            assert esperando.wait(10)
            monkeypatch.setattr(pedidos, "ahora", lambda: limite)
            escritor.commit()
            assert futuro.result().status_code == 409
    finally:
        event.remove(engine, "before_cursor_execute", antes)
    assert enviar(client, "/cerrar").json()["estado"] == "creada"
    assert balance() == (1, 1, stock)
    with SessionLocal.begin() as db:
        pedidos.anonimizar(db, alta["id"])
    assert enviar(client).status_code == 409
    assert enviar(client, "/consultar").json()["estado"] == "creada"


@pytest.mark.parametrize("bloqueo", ["BEGIN IMMEDIATE", "BEGIN"])
def test_busy_escritura_o_commit(client, bloqueo):
    antes = balance()

    def corto(conexion, *args):
        conexion.execute("PRAGMA busy_timeout=20")

    event.listen(engine, "checkout", corto)
    try:
        with engine.connect() as otra:
            otra.exec_driver_sql(bloqueo)
            otra.exec_driver_sql("SELECT count(*) FROM pedidos")
            r = enviar(client)
            assert r.status_code == 503 and int(r.headers["retry-after"]) > 0
    finally:
        event.remove(engine, "checkout", corto)
        engine.dispose()
    assert balance() == antes
    assert enviar(client).status_code == 201


@pytest.mark.parametrize("origen", ["0010", "0011"])
def test_migrar_historico(bd_vacia, origen):
    command.upgrade(configuracion_alembic(), origen)
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "INSERT INTO pedidos (cliente, telefono, total, creado_en, estado) "
            "VALUES ('Prueba', '', 100, CURRENT_TIMESTAMP, 'anterior')"
        )
    migrar_bd()
    migrar_bd()
    with SessionLocal() as db:
        assert db.scalar(select(Pedido)).total == 100
        assert db.scalar(select(IntencionPedido)) is None


def test_reanudar_0012_tras_interrupcion(bd_vacia):
    command.upgrade(configuracion_alembic(), "0011")
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "CREATE TRIGGER interrumpir BEFORE UPDATE ON alembic_version "
            "BEGIN SELECT RAISE(ABORT, 'interrupción ficticia'); END"
        )
    with pytest.raises(IntegrityError, match="interrupción ficticia"):
        migrar_bd()
    with engine.begin() as conn:
        conn.exec_driver_sql("DROP TRIGGER interrumpir")
        assert conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar() == "0011"
        conn.exec_driver_sql(
            "INSERT INTO pedidos (cliente, telefono, total, creado_en, estado) "
            "VALUES ('Prueba', '', 100, CURRENT_TIMESTAMP, 'anterior')"
        )
        conn.exec_driver_sql(
            "INSERT INTO intenciones_pedido VALUES (?, CURRENT_TIMESTAMP, ?)",
            [(bytes(32), None), (bytes([1]) * 32, 1)],
        )
        consulta = "SELECT * FROM intenciones_pedido ORDER BY huella"
        antes = conn.exec_driver_sql(consulta).all()
    migrar_bd()
    migrar_bd()
    with engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar() == "0013"
        assert conn.exec_driver_sql("SELECT diario, total FROM cupo_intenciones").one() == (2, 2)
        assert conn.exec_driver_sql(consulta).all() == antes


@pytest.mark.parametrize("cambio", [
    "ALTER TABLE intenciones_pedido ADD COLUMN extra TEXT",
    "CREATE UNIQUE INDEX una_fecha ON intenciones_pedido(creado_en)",
    "CREATE TRIGGER extra AFTER INSERT ON intenciones_pedido BEGIN SELECT 1; END",
])
def test_0012_rechaza_esquema_ajeno_sin_borrar(client, cambio):
    with engine.begin() as conn:
        conn.exec_driver_sql("UPDATE alembic_version SET version_num = '0011'")
        conn.exec_driver_sql("INSERT INTO intenciones_pedido VALUES (zeroblob(32), CURRENT_TIMESTAMP, NULL)")
        conn.exec_driver_sql(cambio)
    with pytest.raises(RuntimeError, match="incompatible"):
        migrar_bd()
    with engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar() == "0011"
        assert conn.exec_driver_sql("SELECT huella FROM intenciones_pedido").scalar() == bytes(32)


@pytest.fixture
def corte(monkeypatch, presupuesto_ficticio):
    monkeypatch.setattr(intenciones, "fase", intenciones.Fase.OBLIGATORIA)
    return presupuesto_ficticio


def test_cupo_concurrente_sin_ip_reinicio_y_recuperacion(client, corte, monkeypatch, caplog):
    monkeypatch.setattr(capacidad, "identificar_cliente", lambda _: None)
    monkeypatch.setattr(capacidad, "presupuesto", replace(corte, total=5))
    alta = enviar(client).json()
    for _ in range(3):
        assert enviar(client, "/cerrar", str(uuid4())).status_code == 200
    assert "80 %" in caplog.text
    barrera = Barrier(2)

    def cerrar(clave):
        barrera.wait(10)
        return enviar(client, "/cerrar", clave)

    claves = [str(uuid4()), str(uuid4())]
    with ThreadPoolExecutor(2) as grupo:
        respuestas = list(grupo.map(cerrar, claves))
    assert sorted(r.status_code for r in respuestas) == [200, 503]
    engine.dispose()
    migrar_bd()
    for clave, r in zip(claves, respuestas):
        if r.status_code == 503:
            assert "estado" not in r.json() and int(r.headers["retry-after"]) > 0
            assert enviar(client, "/consultar", clave).json()["estado"] == "ausente"
            assert enviar(client, clave=clave).status_code == 503
        else:
            assert enviar(client, "/cerrar", clave).json()["estado"] == "cerrada"
    assert enviar(client).json()["id"] == alta["id"]
    assert balance()[:2] == (5, 1)


def test_reserva_y_dia_utc(client, corte, monkeypatch, caplog):
    monkeypatch.setattr(capacidad, "presupuesto", replace(corte, diario=1))
    assert enviar(client).status_code == 201
    otra = str(uuid4())
    assert enviar(client, "/cerrar", otra).status_code == 503
    with monkeypatch.context() as m:
        m.setattr(capacidad, "presupuesto", replace(corte, reserva_bytes=10**30))
        assert enviar(client, "/cerrar", otra).status_code == 503
        assert "reserva de disco" in caplog.text
        assert enviar(client).status_code == 200
        assert enviar(client, "/consultar", otra).json()["estado"] == "ausente"
    manana = pedidos.ahora() + timedelta(days=1)
    monkeypatch.setattr(pedidos, "ahora", lambda: manana)
    assert enviar(client, "/cerrar", otra).status_code == 200
    with engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT diario, total FROM cupo_intenciones").one() == (1, 2)


@pytest.mark.parametrize("dimension", ["ip", "clave", "global_"])
def test_ventana_compartida_y_reserva(client, corte, monkeypatch, dimension):
    limite = replace(corte.nuevas, **{dimension: 1})
    monkeypatch.setattr(capacidad, "presupuesto", replace(corte, nuevas=limite))
    if dimension != "ip":
        monkeypatch.setattr(capacidad, "identificar_cliente", lambda _: None)
    # Una solicitud inválida deja la clave ausente y ocupa su ventana.
    assert enviar(client, telefono="0").status_code == 422
    engine.dispose()
    clave = CLAVE if dimension == "clave" else str(uuid4())
    r = enviar(client, "/cerrar", clave)
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0
    assert enviar(client, "/consultar", clave).json()["estado"] == "ausente"
    futuro = capacidad.time.time() + 601
    monkeypatch.setattr(capacidad.time, "time", lambda: futuro)
    assert enviar(client, clave=clave).status_code == 201
    assert enviar(client, clave=clave).status_code == 200


def test_limite_global_concurrente_sin_ip(client, corte, monkeypatch):
    monkeypatch.setattr(capacidad, "identificar_cliente", lambda _: None)
    monkeypatch.setattr(capacidad, "presupuesto", replace(corte, nuevas=replace(corte.nuevas, global_=1)))
    barrera = Barrier(2)

    def cerrar(_):
        barrera.wait(10)
        return enviar(client, "/cerrar", str(uuid4())).status_code

    with ThreadPoolExecutor(2) as grupo:
        assert sorted(grupo.map(cerrar, range(2))) == [200, 429]
    assert balance()[:2] == (1, 0)


def test_recargas_no_consumen_altas_y_rf27_sobrevive_al_reinicio(client, corte):
    from app.limites import PEDIDOS

    for _ in range(21):
        assert enviar(client, "/consultar", str(uuid4())).status_code == 200
    assert enviar(client).status_code == 201
    for _ in range(19):
        assert enviar(client).status_code == 200
    PEDIDOS.vaciar()
    engine.dispose()
    assert enviar(client).status_code == 429
    assert enviar(client, "/consultar").json()["estado"] == "creada"
    assert balance()[:2] == (1, 1)


def test_contador_revierte_con_venta(client, corte, monkeypatch):
    monkeypatch.setattr(capacidad, "presupuesto", replace(corte, total=1))
    with monkeypatch.context() as m:
        def fallo(*args):
            raise RuntimeError()
        m.setattr(main, "respuesta_pedido", fallo)
        assert enviar(client).status_code == 500
    assert balance()[:2] == (0, 0)
    assert enviar(client).status_code == 201
    assert enviar(client, "/cerrar", str(uuid4())).status_code == 503


def test_pausa_publicada_solo_recupera_reservas_existentes(client, corte, monkeypatch):
    monkeypatch.setattr(intenciones, "fase", intenciones.Fase.TIENDA)
    alta = enviar(client).json()
    antes = balance()
    for fase in (intenciones.Fase.PAUSA_PREVIA, intenciones.Fase.PAUSA):
        monkeypatch.setattr(intenciones, "fase", fase)
        for ruta in ("/", "/producto/1"):
            html = client.get(ruta).text
            assert ('data-pausa="1"' in html) == (fase == intenciones.Fase.PAUSA)
            assert ("intentos.js" in html) == (fase == intenciones.Fase.PAUSA)
        assert enviar(client, "/consultar").json()["recuperable"]
        assert client.post(RUTA, json=DATOS).status_code == 503
        nueva = str(uuid4())
        for sufijo in ("", "/cerrar"):
            r = client.post(RUTA + sufijo, headers=cabeceras(nueva), json=DATOS)
            assert r.status_code == 503 and "estado" not in r.json()
        assert enviar(client, "/consultar", nueva).json()["estado"] == "ausente"
        if fase == intenciones.Fase.PAUSA_PREVIA:
            assert client.post(RUTA, headers=cabeceras(), json=DATOS).status_code == 503
    assert enviar(client, cliente="Otro").status_code == 409
    recuperada = enviar(client)
    assert recuperada.status_code == 200 and recuperada.json()["repetido"]
    assert recuperada.json()["whatsapp_url"] == alta["whatsapp_url"]
    assert recuperada.json()["id"] == alta["id"]
    limite = datetime.fromisoformat(alta["vence_en"])
    monkeypatch.setattr(pedidos, "ahora", lambda: limite)
    assert enviar(client).status_code == 409
    assert balance() == antes
    with SessionLocal() as db:
        assert db.get(Pedido, alta["id"]).estado == pedidos.PENDIENTE


def test_corte_proxy_drenaje_y_restauracion(client, corte, monkeypatch, tmp_path):
    assert "intentos.js" not in client.get("/").text
    assert enviar(client, "/consultar").json()["estado"] == "ausente"
    for nombre in cabeceras():
        h = cabeceras()
        del h[nombre]
        assert client.post(RUTA + "/consultar", headers=h).status_code == 422
        assert client.post(RUTA, headers=h, json=DATOS).status_code == 422
    r = client.post(RUTA, json=DATOS)
    assert r.status_code == 422 and "Recarga" in r.json()["detail"]
    assert balance()[:2] == (0, 0)
    assert enviar(client, "/cerrar", str(uuid4())).status_code == 200
    original = intenciones.reclamar
    inicio, continuar = Event(), Event()

    def en_vuelo(*args):
        inicio.set()
        assert continuar.wait(10)
        return original(*args)

    monkeypatch.setattr(intenciones, "reclamar", en_vuelo)
    with ThreadPoolExecutor(1) as grupo:
        futuro = grupo.submit(enviar, client)
        assert inicio.wait(10)
        monkeypatch.setattr(intenciones, "fase", intenciones.Fase.PAUSA_PREVIA)
        continuar.set()
        assert futuro.result().status_code == 201
    assert enviar(client, "/consultar").json()["estado"] == "creada"
    for ruta in ("", "/cerrar"):
        assert client.post(RUTA + ruta, headers=cabeceras(), json=DATOS).status_code == 503
    with closing(sqlite3.connect(engine.url.database)) as origen, closing(
        sqlite3.connect(tmp_path / "copia.db")
    ) as copia, closing(sqlite3.connect(tmp_path / "restaurada.db")) as destino:
        origen.backup(copia)
        copia.backup(destino)
        assert destino.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert not destino.execute("PRAGMA foreign_key_check").fetchall()
        for tabla in ("intenciones_pedido", "cupo_intenciones", "pedidos", "pedido_items", "productos"):
            sql = f"SELECT * FROM {tabla} ORDER BY rowid"
            assert destino.execute(sql).fetchall() == origen.execute(sql).fetchall()
        assert destino.execute("SELECT total FROM cupo_intenciones").fetchone() == (2,)
