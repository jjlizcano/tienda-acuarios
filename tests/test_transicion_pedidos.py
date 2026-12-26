"""El servidor público conserva el flujo original mientras falta capacidad protegida."""

from uuid import uuid4

from sqlalchemy import select

from app.database import SessionLocal
from app.models import IntencionPedido, Pedido, Producto


def test_v1_bloqueada_por_defecto_y_legacy_disponible(client):
    datos = {
        "cliente": "Prueba", "telefono": "0000000", "autoriza_datos": True,
        "items": [{"producto_id": 1, "cantidad": 1}],
    }
    rechazo = datos | {"items": [{"producto_id": 999, "cantidad": 1}]}
    ruta = "/api/pedidos"
    with SessionLocal() as db:
        stock = db.get(Producto, 1).stock
    for sufijo, cuerpo in [("/cerrar", None), ("/consultar", None), ("", rechazo), ("", datos)]:
        h = {
            "Idempotency-Key": str(uuid4()), "X-Pedido-Version": "1",
            "X-Pedido-Referencia": str(uuid4()),
        }
        r = client.post(ruta + sufijo, headers=h, json=cuerpo)
        assert r.status_code == 403
        assert r.headers["cache-control"] == "no-store"
        assert h["Idempotency-Key"] not in r.text
    assert client.post(ruta, headers={"X-Pedido-Version": "1"}, json=datos).status_code == 422
    with SessionLocal() as db:
        assert db.scalar(select(IntencionPedido)) is None
        assert db.scalar(select(Pedido)) is None
        assert db.get(Producto, 1).stock == stock
    error = client.post(ruta, json=rechazo)
    assert error.status_code == 400 and set(error.json()) == {"detail"}
    assert client.post(ruta, json=datos).status_code == 201


def test_openapi_describe_ambos_rechazos(client):
    api = client.get("/openapi.json").json()
    respuestas = api["paths"]["/api/pedidos"]["post"]["responses"]
    esquema = respuestas["400"]["content"]["application/json"]["schema"]
    modelos = {m["$ref"].split("/")[-1] for m in esquema["anyOf"]}
    assert modelos == {"Rechazo", "RechazoTradicional"}
    assert "403" in respuestas
