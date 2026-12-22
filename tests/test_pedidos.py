"""RF-26 · Ver, confirmar, cancelar y caducar pedidos. Todos los datos son ficticios."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app import pedidos
from app.database import Base, SessionLocal, engine
from app.main import app
from app.migraciones import configuracion_alembic, migrar_bd
from app.models import Pedido, PedidoItem, Producto

TOKEN = "token-de-prueba"
ADMIN = {"X-Admin-Token": TOKEN}


@pytest.fixture(autouse=True)
def con_token(monkeypatch):
    monkeypatch.setattr("app.main.ADMIN_TOKEN", TOKEN)


def stock(producto_id: int) -> int:
    with SessionLocal() as db:
        return db.get(Producto, producto_id).stock


def fijar_stock(producto_id: int, valor: int) -> None:
    with SessionLocal() as db:
        db.execute(update(Producto).where(Producto.id == producto_id).values(stock=valor))
        db.commit()


def crear(client, *lineas: tuple[int, int]) -> int:
    respuesta = client.post(
        "/api/pedidos",
        json={
            "cliente": "Cliente de Prueba",
            "telefono": "3000000000",
            "items": [{"producto_id": p, "cantidad": c} for p, c in lineas or [(1, 2)]],
            "autoriza_datos": True,
        },
    )
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()["id"]


def envejecer(pedido_id: int, edad: timedelta = timedelta(hours=13)) -> None:
    with SessionLocal() as db:
        db.execute(update(Pedido).where(Pedido.id == pedido_id).values(creado_en=datetime.now(UTC) - edad))
        db.commit()


def estado(pedido_id: int) -> str:
    with SessionLocal() as db:
        return db.get(Pedido, pedido_id).estado


def cambiar(client, pedido_id: int, nuevo: str):
    return client.patch(f"/api/pedidos/{pedido_id}", json={"estado": nuevo}, headers=ADMIN)


def forzar_estado(client, pedido_id: int, origen: str) -> None:
    """Lleva un pedido recién creado al estado `origen` por los caminos normales."""
    if origen == "caducado":
        envejecer(pedido_id)
        client.get("/api/productos")
    for paso in {"confirmado": ["confirmado"], "entregado": ["confirmado", "entregado"], "cancelado": ["cancelado"]}.get(
        origen, []
    ):
        assert cambiar(client, pedido_id, paso).status_code == 200
    assert estado(pedido_id) == origen


# CA1


def test_lista_y_detalle_de_pedidos(client):
    primero = crear(client, (1, 2))
    envejecer(primero, timedelta(hours=1))
    segundo = crear(client, (1, 1), (2, 3))

    lista = client.get("/api/pedidos", headers=ADMIN)

    assert lista.status_code == 200
    assert [p["id"] for p in lista.json()] == [segundo, primero]
    resumen = lista.json()[0]
    assert set(resumen) == {"id", "cliente", "telefono", "total", "estado", "creado_en", "caduca_en", "anonimizado_en"}
    creado, caduca = (datetime.fromisoformat(resumen[c]) for c in ("creado_en", "caduca_en"))
    assert creado.utcoffset() == timedelta(0) and caduca - creado == timedelta(hours=12)

    detalle = client.get(f"/api/pedidos/{segundo}", headers=ADMIN).json()
    assert [(i["producto_id"], i["cantidad"]) for i in detalle["items"]] == [(1, 1), (2, 3)]
    assert detalle["total"] == sum(i["subtotal"] for i in detalle["items"])
    assert detalle["autorizacion_en"] and detalle["autorizacion_version"]


def test_pedido_inexistente_da_404(client):
    assert client.get("/api/pedidos/999", headers=ADMIN).status_code == 404
    assert cambiar(client, 999, "cancelado").status_code == 404


# CA2


@pytest.mark.parametrize("cabeceras", [{}, {"X-Admin-Token": "otro"}])
def test_los_pedidos_exigen_el_token(client, cabeceras):
    pedido_id = crear(client)

    for metodo, url in (("get", "/api/pedidos"), ("get", f"/api/pedidos/{pedido_id}")):
        assert getattr(client, metodo)(url, headers=cabeceras).status_code == 401
    respuesta = client.patch(f"/api/pedidos/{pedido_id}", json={"estado": "cancelado"}, headers=cabeceras)
    assert respuesta.status_code == 401
    assert estado(pedido_id) == "pendiente"


def test_sin_admin_token_definido_los_pedidos_no_se_abren(client, monkeypatch):
    pedido_id = crear(client)
    monkeypatch.setattr("app.main.ADMIN_TOKEN", "")

    for respuesta in (
        client.get("/api/pedidos"),
        client.get(f"/api/pedidos/{pedido_id}"),
        client.patch(f"/api/pedidos/{pedido_id}", json={"estado": "cancelado"}),
    ):
        assert respuesta.status_code == 403
        assert "ADMIN_TOKEN" in respuesta.json()["detail"]
    assert estado(pedido_id) == "pendiente"


# CA3


@pytest.mark.parametrize(
    ("origen", "nuevo", "devuelto"),
    [
        ("pendiente", "confirmado", 0),
        ("pendiente", "cancelado", 2),
        ("confirmado", "entregado", 0),
        ("confirmado", "cancelado", 2),
        ("caducado", "confirmado", -2),
    ],
)
def test_cambios_permitidos_y_su_efecto_en_el_stock(client, origen, nuevo, devuelto):
    pedido_id = crear(client, (1, 2))
    forzar_estado(client, pedido_id, origen)
    antes = stock(1)

    respuesta = cambiar(client, pedido_id, nuevo)

    assert respuesta.status_code == 200
    assert respuesta.json()["estado"] == nuevo and respuesta.json()["caduca_en"] is None
    assert stock(1) == antes + devuelto


@pytest.mark.parametrize(
    ("origen", "nuevo"),
    [
        ("pendiente", "entregado"),
        ("confirmado", "confirmado"),
        ("entregado", "cancelado"),
        ("entregado", "confirmado"),
        ("cancelado", "cancelado"),
        ("cancelado", "confirmado"),
        ("caducado", "cancelado"),
        ("caducado", "entregado"),
    ],
)
def test_cambios_no_permitidos_dan_409_sin_cambiar_nada(client, origen, nuevo):
    pedido_id = crear(client, (1, 2))
    forzar_estado(client, pedido_id, origen)
    antes = stock(1)

    respuesta = cambiar(client, pedido_id, nuevo)

    assert respuesta.status_code == 409
    assert respuesta.json()["detail"] == f"Un pedido {origen} no se puede pasar a {nuevo}"
    assert (estado(pedido_id), stock(1)) == (origen, antes)


@pytest.mark.parametrize("valor", ["pendiente", "caducado", "anterior", "otro", None])
def test_estado_que_no_se_puede_pedir_da_422(client, valor):
    pedido_id = crear(client)

    assert cambiar(client, pedido_id, valor).status_code == 422
    assert estado(pedido_id) == "pendiente"


# CA4


@pytest.mark.parametrize(
    "consultar",
    [
        lambda c: c.get("/api/productos"),
        lambda c: c.get("/api/productos/1"),
        lambda c: c.get("/api/pedidos", headers=ADMIN),
        lambda c: c.get("/api/pedidos/1", headers=ADMIN),
        lambda c: c.patch("/api/productos/2", json={"stock": 5}, headers=ADMIN),
    ],
    ids=["catalogo", "detalle", "lista_admin", "detalle_admin", "editar_producto"],
)
def test_un_pendiente_caduca_al_consultar_y_devuelve_el_stock_una_vez(client, consultar):
    inicial = stock(1)
    pedido_id = crear(client, (1, 2))
    envejecer(pedido_id)

    assert consultar(client).status_code == 200
    assert consultar(client).status_code == 200

    assert (estado(pedido_id), stock(1)) == ("caducado", inicial)


def test_el_catalogo_muestra_ya_el_stock_devuelto(client):
    fijar_stock(1, 2)
    envejecer(crear(client, (1, 2)))

    assert client.get("/api/productos/1").json()["stock"] == 2


def test_crear_un_pedido_usa_el_stock_de_los_caducados(client):
    fijar_stock(1, 2)
    viejo = crear(client, (1, 2))
    envejecer(viejo)

    nuevo = crear(client, (1, 2))

    assert (estado(viejo), estado(nuevo), stock(1)) == ("caducado", "pendiente", 0)


def test_el_plazo_es_de_12_horas(client, monkeypatch):
    pedido_id = crear(client)
    with SessionLocal() as db:
        creado = db.get(Pedido, pedido_id).creado_en.replace(tzinfo=UTC)

    monkeypatch.setattr(pedidos, "ahora", lambda: creado + timedelta(hours=12, seconds=-1))
    client.get("/api/productos")
    assert estado(pedido_id) == "pendiente"

    monkeypatch.setattr(pedidos, "ahora", lambda: creado + timedelta(hours=12))
    client.get("/api/productos")
    assert estado(pedido_id) == "caducado"


def test_un_confirmado_no_caduca(client):
    pedido_id = crear(client)
    cambiar(client, pedido_id, "confirmado")
    envejecer(pedido_id, timedelta(days=30))
    antes = stock(1)

    client.get("/api/productos")

    assert (estado(pedido_id), stock(1)) == ("confirmado", antes)


# CA5


def test_cancelar_un_pendiente_vencido_devuelve_el_stock_una_sola_vez(client):
    inicial = stock(1)
    pedido_id = crear(client, (1, 2))
    envejecer(pedido_id)

    respuesta = cambiar(client, pedido_id, "cancelado")  # la caducidad se aplica antes

    assert respuesta.status_code == 409
    assert (estado(pedido_id), stock(1)) == ("caducado", inicial)


def _a_la_vez(*tareas):
    """Ejecuta las tareas en hilos con sesiones propias, soltándolas en el mismo instante."""
    barrera = Barrier(len(tareas))

    def correr(tarea):
        with SessionLocal() as db:
            barrera.wait()
            try:
                tarea(db)
            except pedidos.CambioNoPermitido:
                pass  # el que llega tarde

    with ThreadPoolExecutor(len(tareas)) as hilos:
        list(hilos.map(correr, tareas))


def cancelar(pedido_id):
    return lambda db: pedidos.cambiar_estado(db, pedido_id, "cancelado")


@pytest.mark.parametrize("rival", ["caducidad", "cancelacion", "dos_caducidades"])
def test_a_la_vez_el_stock_se_devuelve_una_sola_vez(client, rival):
    inicial = stock(1)
    for _ in range(15):
        pedido_id = crear(client, (1, 2))
        envejecer(pedido_id)
        tareas = {
            "caducidad": (cancelar(pedido_id), pedidos.caducar_pendientes),
            "cancelacion": (cancelar(pedido_id), cancelar(pedido_id)),
            "dos_caducidades": (pedidos.caducar_pendientes, pedidos.caducar_pendientes),
        }[rival]

        _a_la_vez(*tareas)

        assert estado(pedido_id) in ("cancelado", "caducado")
        assert stock(1) == inicial


def test_una_cancelacion_entre_la_lectura_y_la_caducidad_no_devuelve_dos_veces(client, monkeypatch):
    # El cruce exacto, sin depender del azar: la caducidad ya leyó el pedido como vencido y,
    # antes de que lo cambie, otra petición lo cancela.
    inicial = stock(1)
    pedido_id = crear(client, (1, 2))
    envejecer(pedido_id)
    original = pedidos._cambiar
    cruzado = []

    def con_cruce(db, pid, origen, nuevo):
        if nuevo == "caducado" and not cruzado:
            cruzado.append(True)
            with SessionLocal() as otra:
                pedidos.cambiar_estado(otra, pid, "cancelado")
        return original(db, pid, origen, nuevo)

    monkeypatch.setattr(pedidos, "_cambiar", con_cruce)
    with SessionLocal() as db:
        pedidos.caducar_pendientes(db)

    assert cruzado
    assert (estado(pedido_id), stock(1)) == ("cancelado", inicial)


def test_dos_confirmaciones_a_la_vez_de_un_caducado_reservan_una_sola_vez(client):
    fijar_stock(1, 10)
    for _ in range(10):
        pedido_id = crear(client, (1, 2))
        forzar_estado(client, pedido_id, "caducado")
        confirmar = lambda db: pedidos.cambiar_estado(db, pedido_id, "confirmado")  # noqa: E731

        _a_la_vez(confirmar, confirmar)

        assert (estado(pedido_id), stock(1)) == ("confirmado", 8)
        cambiar(client, pedido_id, "cancelado")


# CA6


def test_confirmar_un_caducado_sin_stock_da_409_y_no_descuenta_nada(client):
    pedido_id = crear(client, (1, 2), (2, 3))
    forzar_estado(client, pedido_id, "caducado")
    fijar_stock(2, 1)
    antes = stock(1)
    nombre = client.get("/api/productos/2").json()["nombre"]

    respuesta = cambiar(client, pedido_id, "confirmado")

    assert respuesta.status_code == 409
    assert respuesta.json()["detail"] == (
        f"Stock insuficiente para confirmar el pedido: {nombre} (pedidas: 3, disponibles: 1)"
    )
    assert (estado(pedido_id), stock(1), stock(2)) == ("caducado", antes, 1)


def test_confirmar_un_caducado_reserva_tambien_productos_desactivados(client):
    pedido_id = crear(client, (1, 2))
    forzar_estado(client, pedido_id, "caducado")
    assert client.delete("/api/productos/1", headers=ADMIN).status_code == 204
    antes = stock(1)

    assert cambiar(client, pedido_id, "confirmado").status_code == 200
    assert stock(1) == antes - 2


# CA7


def test_migracion_0009_no_caduca_ni_devuelve_stock_de_los_pedidos_existentes(bd_vacia):
    command.upgrade(configuracion_alembic(), "0008")
    recientes = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S.000000")
    with engine.begin() as conn:
        categoria = conn.exec_driver_sql("SELECT id FROM categorias WHERE nombre = 'Filtros'").scalar()
        conn.exec_driver_sql(
            "INSERT INTO productos (id, nombre, categoria_id, descripcion, precio, stock, imagen_url, activo) "
            f"VALUES (1, 'Filtro previo', {categoria}, 'x', 10000, 4, 'https://example.com/1.png', 1)"
        )
        for id_, fecha in ((1, "2026-01-01 00:00:00.000000"), (2, recientes)):
            conn.exec_driver_sql(
                "INSERT INTO pedidos (id, cliente, telefono, total, creado_en) "
                f"VALUES ({id_}, 'Cliente anterior', '3000000000', 20000, '{fecha}')"
            )
            conn.exec_driver_sql(
                "INSERT INTO pedido_items (pedido_id, producto_id, nombre, precio_unitario, cantidad, subtotal) "
                f"VALUES ({id_}, 1, 'Filtro previo', 10000, 2, 20000)"
            )

    migrar_bd()

    with engine.connect() as conn:
        assert compare_metadata(MigrationContext.configure(conn), Base.metadata) == []
    with TestClient(app) as c:
        # Muy por delante del plazo: ni aun así pueden caducar.
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(pedidos, "ahora", lambda: datetime.now(UTC) + timedelta(days=365))
            assert c.get("/api/productos").status_code == 200
            lista = c.get("/api/pedidos", headers=ADMIN).json()
            for pedido_id in (1, 2):
                for nuevo in ("confirmado", "entregado", "cancelado"):
                    assert cambiar(c, pedido_id, nuevo).status_code == 409

    assert [(p["id"], p["estado"], p["caduca_en"]) for p in lista] == [(2, "anterior", None), (1, "anterior", None)]
    assert stock(1) == 4
    with SessionLocal() as db:
        assert len(db.scalars(select(PedidoItem)).all()) == 2
        assert db.get(Pedido, 1).total == 20_000


# "Guardar" de una fila del inventario, con un stock que ya cambió


@pytest.mark.parametrize("motivo", ["cancelado", "caducado"])
def test_editar_otro_campo_conserva_el_stock_devuelto(client, motivo):
    inicial = stock(1)
    pedido = crear(client, (1, 2))
    # El inventario se abrió con el pedido pendiente; después, el pedido devuelve su stock.
    assert stock(1) == inicial - 2
    if motivo == "cancelado":
        assert cambiar(client, pedido, "cancelado").status_code == 200
    else:
        envejecer(pedido)

    # "Guardar" de la fila solo envía lo modificado (cambiosDeFila, en admin.js).
    respuesta = client.patch("/api/productos/1", json={"precio": 12_345}, headers=ADMIN)

    assert respuesta.status_code == 200
    assert (respuesta.json()["precio"], respuesta.json()["stock"]) == (12_345, inicial)
    assert stock(1) == inicial


def test_guardar_una_fila_sin_cambios_no_modifica_el_producto(client):
    antes = client.get("/api/productos/1").json()

    respuesta = client.patch("/api/productos/1", json={}, headers=ADMIN)

    assert respuesta.status_code == 200
    assert respuesta.json() == antes


# CA8


def test_admin_tiene_la_pestana_de_pedidos(client):
    pagina = client.get("/admin").text
    script = client.get("/static/js/admin.js").text

    assert 'data-pestana="panel-pedidos"' in pagina and 'id="dialogo-pedido"' in pagina
    assert "/api/pedidos" in script and "escaparHTML(p.cliente)" in script
