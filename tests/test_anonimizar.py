"""RF-29 · Borrar los datos personales de un pedido. Todos los datos son ficticios."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import select

from app import pedidos
from app.database import Base, SessionLocal, engine
from app.migraciones import configuracion_alembic, migrar_bd
from app.models import Pedido, PedidoItem

from test_pedidos import ADMIN, _a_la_vez, cambiar, crear, estado, fijar_stock, forzar_estado, stock

# Nombre y teléfono ficticios y fáciles de buscar en las respuestas y en el archivo de la BD.
NOMBRE = "Zacarias Ficticio Quintero"
TELEFONO = "3009998877"


@pytest.fixture(autouse=True)
def con_token(monkeypatch):
    monkeypatch.setattr("app.main.ADMIN_TOKEN", ADMIN["X-Admin-Token"])


def crear_con_datos(client, *lineas: tuple[int, int]) -> int:
    respuesta = client.post(
        "/api/pedidos",
        json={
            "cliente": NOMBRE,
            "telefono": TELEFONO,
            "items": [{"producto_id": p, "cantidad": c} for p, c in lineas or [(1, 2)]],
            "autoriza_datos": True,
        },
    )
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()["id"]


def anonimizar(client, pedido_id: int, headers=ADMIN):
    return client.post(f"/api/pedidos/{pedido_id}/anonimizar", headers=headers)


def fila(pedido_id: int) -> dict:
    with SessionLocal() as db:
        p = db.get(Pedido, pedido_id)
        lineas = db.execute(
            select(PedidoItem.producto_id, PedidoItem.nombre, PedidoItem.cantidad, PedidoItem.subtotal)
            .where(PedidoItem.pedido_id == pedido_id)
        ).all()
        return {
            "cliente": p.cliente,
            "telefono": p.telefono,
            "total": p.total,
            "estado": p.estado,
            "creado_en": p.creado_en,
            "autorizacion_en": p.autorizacion_en,
            "autorizacion_version": p.autorizacion_version,
            "anonimizado_en": p.anonimizado_en,
            "lineas": [tuple(x) for x in lineas],
        }


def poner_anterior(pedido_id: int) -> None:
    """Simula un pedido previo a la migración 0009 (el estado no se puede pedir por la API)."""
    with engine.begin() as conn:
        conn.exec_driver_sql(f"UPDATE pedidos SET estado = 'anterior' WHERE id = {pedido_id}")


def llevar_a(client, pedido_id: int, origen: str) -> None:
    if origen == "anterior":
        poner_anterior(pedido_id)
    else:
        forzar_estado(client, pedido_id, origen)


# CA1


@pytest.mark.parametrize("origen", ["cancelado", "caducado", "anterior"])
def test_anonimizar_borra_nombre_y_telefono_sin_tocar_lo_demas(client, origen):
    pedido_id = crear_con_datos(client, (1, 2), (2, 1))
    llevar_a(client, pedido_id, origen)
    antes, stock_antes = fila(pedido_id), (stock(1), stock(2))

    respuesta = anonimizar(client, pedido_id)

    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert (cuerpo["cliente"], cuerpo["telefono"], cuerpo["estado"]) == ("Datos eliminados", "", origen)
    anonimizado = datetime.fromisoformat(cuerpo["anonimizado_en"])
    assert anonimizado.utcoffset() == timedelta(0)  # trampa 5: sale marcada en UTC
    assert abs(datetime.now(UTC) - anonimizado) < timedelta(minutes=1)
    despues = fila(pedido_id)
    assert (despues["cliente"], despues["telefono"]) == ("Datos eliminados", "")
    assert despues["anonimizado_en"] is not None
    for campo in ("total", "estado", "creado_en", "autorizacion_en", "autorizacion_version", "lineas"):
        assert despues[campo] == antes[campo], campo
    assert (stock(1), stock(2)) == stock_antes


def test_repetirlo_da_200_sin_cambiar_nada(client):
    pedido_id = crear_con_datos(client)
    forzar_estado(client, pedido_id, "cancelado")
    primera = anonimizar(client, pedido_id).json()
    antes, stock_antes = fila(pedido_id), stock(1)

    segunda = anonimizar(client, pedido_id)

    assert segunda.status_code == 200
    assert segunda.json() == primera  # también la fecha: es la del primer borrado
    assert (fila(pedido_id), stock(1)) == (antes, stock_antes)


def test_un_pendiente_vencido_caduca_antes_y_se_puede_anonimizar(client):
    # Trampa 4: sin llamar antes a caducar_pendientes, seguiría `pendiente` y daría 409.
    pedido_id = crear_con_datos(client, (1, 2))
    inicial = stock(1) + 2
    with SessionLocal() as db:
        db.execute(
            Pedido.__table__.update()
            .where(Pedido.id == pedido_id)
            .values(creado_en=datetime.now(UTC) - timedelta(hours=13))
        )
        db.commit()

    respuesta = anonimizar(client, pedido_id)

    assert respuesta.status_code == 200
    assert respuesta.json()["estado"] == "caducado"
    assert stock(1) == inicial  # devuelto una sola vez, por la caducidad


# CA2


@pytest.mark.parametrize(
    ("origen", "mensaje"),
    [
        ("pendiente", "Cancela el pedido antes de borrar sus datos"),
        ("confirmado", "Cancela el pedido antes de borrar sus datos"),
        ("entregado", "Es una venta: sus datos se conservan el tiempo que exija la ley"),
    ],
)
def test_en_pendiente_confirmado_o_entregado_da_409_sin_cambiar_nada(client, origen, mensaje):
    pedido_id = crear_con_datos(client)
    llevar_a(client, pedido_id, origen)
    antes, stock_antes = fila(pedido_id), stock(1)

    respuesta = anonimizar(client, pedido_id)

    assert respuesta.status_code == 409
    assert respuesta.json()["detail"] == mensaje
    assert (fila(pedido_id), stock(1)) == (antes, stock_antes)
    assert NOMBRE not in respuesta.text and TELEFONO not in respuesta.text


@pytest.mark.parametrize("pedido_id", [999, 2**70])
def test_inexistente_da_404(client, pedido_id):
    respuesta = anonimizar(client, pedido_id)
    assert respuesta.status_code == 404
    assert respuesta.json()["detail"] == "Pedido no encontrado"


@pytest.mark.parametrize("cabeceras", [{}, {"X-Admin-Token": "otro"}])
def test_sin_token_da_401_sin_cambiar_nada(client, cabeceras):
    pedido_id = crear_con_datos(client)
    forzar_estado(client, pedido_id, "cancelado")
    antes = fila(pedido_id)

    assert anonimizar(client, pedido_id, headers=cabeceras).status_code == 401
    assert fila(pedido_id) == antes


def test_sin_admin_token_definido_da_403_sin_cambiar_nada(client, monkeypatch):
    pedido_id = crear_con_datos(client)
    forzar_estado(client, pedido_id, "cancelado")
    antes = fila(pedido_id)
    monkeypatch.setattr("app.main.ADMIN_TOKEN", "")

    respuesta = anonimizar(client, pedido_id)

    assert respuesta.status_code == 403
    assert "ADMIN_TOKEN" in respuesta.json()["detail"]
    assert fila(pedido_id) == antes


# CA3


def test_lista_y_detalle_devuelven_anonimizado_en_y_no_los_datos_anteriores(client):
    otro = crear_con_datos(client)
    pedido_id = crear_con_datos(client)
    forzar_estado(client, pedido_id, "cancelado")
    respuestas = [anonimizar(client, pedido_id)]

    respuestas += [
        client.get("/api/pedidos", headers=ADMIN),
        client.get(f"/api/pedidos/{pedido_id}", headers=ADMIN),
    ]

    lista = {p["id"]: p for p in respuestas[1].json()}
    assert lista[pedido_id]["anonimizado_en"] == respuestas[0].json()["anonimizado_en"]
    assert lista[otro]["anonimizado_en"] is None and lista[otro]["cliente"] == NOMBRE
    detalle = respuestas[2].json()
    assert detalle["anonimizado_en"] == respuestas[0].json()["anonimizado_en"]
    for respuesta in (respuestas[0], respuestas[2]):
        assert NOMBRE not in respuesta.text and TELEFONO not in respuesta.text
    del lista[otro]
    assert NOMBRE not in str(lista) and TELEFONO not in str(lista)


def test_el_archivo_de_la_bd_no_conserva_el_nombre_ni_el_telefono(client):
    # PRAGMA secure_delete: lo liberado se sobrescribe, también las copias viejas de la fila.
    testigo = crear(client)  # sus datos siguen: prueba que se está leyendo el archivo de verdad
    pedido_id = crear_con_datos(client)
    forzar_estado(client, pedido_id, "cancelado")
    assert anonimizar(client, pedido_id).status_code == 200
    engine.dispose()  # cierra las conexiones para leer el archivo completo

    ruta = Path(engine.url.database)
    contenido = b"".join(p.read_bytes() for p in ruta.parent.glob(ruta.name + "*"))

    assert fila(testigo)["cliente"].encode() in contenido
    assert NOMBRE.encode() not in contenido
    assert TELEFONO.encode() not in contenido


def test_las_conexiones_sobrescriben_lo_que_se_borra():
    with engine.connect() as conn:
        assert conn.exec_driver_sql("PRAGMA secure_delete").scalar() == 1


# CA5


def test_un_caducado_anonimizado_no_se_puede_confirmar(client):
    pedido_id = crear_con_datos(client, (1, 2))
    forzar_estado(client, pedido_id, "caducado")
    assert anonimizar(client, pedido_id).status_code == 200
    antes = stock(1)

    respuesta = cambiar(client, pedido_id, "confirmado")

    assert respuesta.status_code == 409
    assert respuesta.json()["detail"] == "Los datos del cliente se borraron: el pedido ya no cambia de estado"
    assert (estado(pedido_id), stock(1)) == ("caducado", antes)


@pytest.mark.parametrize("nuevo", ["entregado", "cancelado"])
def test_un_anonimizado_no_cambia_a_ningun_otro_estado(client, nuevo):
    pedido_id = crear_con_datos(client, (1, 2))
    forzar_estado(client, pedido_id, "cancelado")
    assert anonimizar(client, pedido_id).status_code == 200
    antes = stock(1)

    assert cambiar(client, pedido_id, nuevo).status_code == 409
    assert (estado(pedido_id), stock(1)) == ("cancelado", antes)


def test_confirmar_y_anonimizar_a_la_vez_solo_gana_uno(client):
    fijar_stock(1, 10)
    resultados = set()
    for _ in range(15):
        pedido_id = crear_con_datos(client, (1, 2))
        forzar_estado(client, pedido_id, "caducado")  # stock de nuevo en 10
        confirmar = lambda db: pedidos.cambiar_estado(db, pedido_id, "confirmado")  # noqa: E731
        borrar = lambda db: pedidos.anonimizar(db, pedido_id)  # noqa: E731

        _a_la_vez(confirmar, borrar)

        datos = fila(pedido_id)
        if datos["estado"] == "confirmado":
            # Ganó la confirmación: reservó una vez y los datos siguen.
            assert (datos["cliente"], datos["anonimizado_en"], stock(1)) == (NOMBRE, None, 8)
            cambiar(client, pedido_id, "cancelado")
        else:
            # Ganó el borrado: sigue caducado y no se reservó nada.
            assert datos["estado"] == "caducado" and datos["anonimizado_en"] is not None
            assert (datos["cliente"], stock(1)) == ("Datos eliminados", 10)
        resultados.add(datos["estado"])
        assert stock(1) == 10
    assert resultados  # al menos una vuelta comprobada


def test_un_borrado_entre_la_lectura_y_la_confirmacion_gana_el_borrado(client, monkeypatch):
    # El cruce exacto, sin depender del azar: la confirmación ya leyó el pedido como caducado y,
    # antes de cambiarlo, otra petición borra sus datos.
    fijar_stock(1, 10)
    pedido_id = crear_con_datos(client, (1, 2))
    forzar_estado(client, pedido_id, "caducado")
    original = pedidos._cambiar
    cruzado = []

    def con_cruce(db, pid, origen, nuevo):
        if nuevo == "confirmado" and not cruzado:
            cruzado.append(True)
            with SessionLocal() as otra:
                pedidos.anonimizar(otra, pid)
        return original(db, pid, origen, nuevo)

    monkeypatch.setattr(pedidos, "_cambiar", con_cruce)
    with SessionLocal() as db, pytest.raises(pedidos.CambioNoPermitido):
        pedidos.cambiar_estado(db, pedido_id, "confirmado")

    assert cruzado
    assert (estado(pedido_id), stock(1), fila(pedido_id)["cliente"]) == ("caducado", 10, "Datos eliminados")


# CA4


def test_admin_tiene_el_boton_y_la_confirmacion(client):
    html = client.get("/admin").text
    js = client.get("/static/js/admin.js").text
    assert "Borrar datos del cliente" in js
    assert "no se puede deshacer" in js
    assert "/anonimizar" in js
    assert 'id="dialogo-pedido"' in html


# CA6


def test_migracion_0010_conserva_los_pedidos_y_la_check(bd_vacia):
    command.upgrade(configuracion_alembic(), "0009")
    estados = ("pendiente", "confirmado", "entregado", "cancelado", "caducado", "anterior")
    with engine.begin() as conn:
        categoria = conn.exec_driver_sql("SELECT id FROM categorias WHERE nombre = 'Filtros'").scalar()
        conn.exec_driver_sql(
            "INSERT INTO productos (id, nombre, categoria_id, descripcion, precio, stock, imagen_url, activo) "
            f"VALUES (1, 'Filtro previo', {categoria}, 'x', 10000, 4, 'https://example.com/1.png', 1)"
        )
        for id_, est in enumerate(estados, start=1):
            conn.exec_driver_sql(
                "INSERT INTO pedidos (id, cliente, telefono, total, creado_en, autorizacion_en, "
                "autorizacion_version, estado) VALUES "
                f"({id_}, 'Cliente {est}', '300000000{id_}', 20000, '2026-12-20 10:00:00.000000', "
                f"'2026-12-20 10:00:00.000000', '2026-12-16', '{est}')"
            )
            conn.exec_driver_sql(
                "INSERT INTO pedido_items (pedido_id, producto_id, nombre, precio_unitario, cantidad, subtotal) "
                f"VALUES ({id_}, 1, 'Filtro previo', 10000, 2, 20000)"
            )
        antes = conn.exec_driver_sql("SELECT * FROM pedidos ORDER BY id").fetchall()
        items_antes = conn.exec_driver_sql("SELECT * FROM pedido_items ORDER BY id").fetchall()

    migrar_bd()

    with engine.connect() as conn:
        assert compare_metadata(MigrationContext.configure(conn), Base.metadata) == []
        despues = conn.exec_driver_sql("SELECT * FROM pedidos ORDER BY id").fetchall()
        assert [tuple(f)[:-1] for f in despues] == [tuple(f) for f in antes]
        assert all(f[-1] is None for f in despues)  # nadie queda anonimizado
        assert conn.exec_driver_sql("SELECT * FROM pedido_items ORDER BY id").fetchall() == items_antes
        assert conn.exec_driver_sql("SELECT stock FROM productos WHERE id = 1").scalar() == 4
        ddl = conn.exec_driver_sql("SELECT sql FROM sqlite_master WHERE name = 'pedidos'").scalar()
        assert "ck_pedidos_estado" in ddl
    with pytest.raises(Exception, match="CHECK"), engine.begin() as conn:
        conn.exec_driver_sql("UPDATE pedidos SET estado = 'otro' WHERE id = 1")


def test_migracion_0010_se_puede_deshacer_sin_perder_la_check(bd_vacia):
    migrar_bd()
    command.downgrade(configuracion_alembic(), "0009")
    with engine.connect() as conn:
        ddl = conn.exec_driver_sql("SELECT sql FROM sqlite_master WHERE name = 'pedidos'").scalar()
    assert "ck_pedidos_estado" in ddl and "anonimizado_en" not in ddl
    command.upgrade(configuracion_alembic(), "head")
