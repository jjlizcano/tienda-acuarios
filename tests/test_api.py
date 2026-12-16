from urllib.parse import unquote

from app.seed import PRODUCTOS_INICIALES


def producto_por_nombre(client, nombre: str) -> dict:
    return next(p for p in client.get("/api/productos").json() if p["nombre"] == nombre)


def test_listar_productos(client):
    resp = client.get("/api/productos")

    assert resp.status_code == 200
    productos = resp.json()
    assert len(productos) == len(PRODUCTOS_INICIALES) == 8
    assert {"id", "nombre", "categoria", "descripcion", "precio", "stock", "imagen_url"} <= productos[0].keys()


def test_filtrar_por_categoria(client):
    resp = client.get("/api/productos", params={"categoria": "Sustratos"})

    assert resp.status_code == 200
    productos = resp.json()
    esperados = {p["nombre"] for p in PRODUCTOS_INICIALES if p["categoria"] == "Sustratos"}
    assert {p["nombre"] for p in productos} == esperados
    assert all(p["categoria"] == "Sustratos" for p in productos)


def test_busqueda_ignora_tildes_y_mayusculas(client):
    resp = client.get("/api/productos", params={"q": "ILUMINACION"})

    assert {p["categoria"] for p in resp.json()} == {"Iluminación"}


def test_crear_pedido_valido_descuenta_stock(client):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")
    chihiros = producto_por_nombre(client, "Chihiros WRGB II 60")

    resp = client.post("/api/pedidos", json={
        "cliente": "Ana Pérez",
        "telefono": "300 123 4567", "autoriza_datos": True,
        "items": [
            {"producto_id": prime["id"], "cantidad": 2},
            {"producto_id": chihiros["id"], "cantidad": 1},
        ],
    })

    assert resp.status_code == 201
    pedido = resp.json()
    assert pedido["id"] > 0
    assert pedido["cliente"] == "Ana Pérez"
    assert pedido["total"] == prime["precio"] * 2 + chihiros["precio"]
    assert {(i["producto_id"], i["cantidad"]) for i in pedido["items"]} == {
        (prime["id"], 2),
        (chihiros["id"], 1),
    }
    assert pedido["whatsapp_url"].startswith("https://wa.me/573000000000?text=")
    assert f"Nuevo pedido #{pedido['id']}" in unquote(pedido["whatsapp_url"])

    assert producto_por_nombre(client, "Seachem Prime 250 ml")["stock"] == prime["stock"] - 2
    assert producto_por_nombre(client, "Chihiros WRGB II 60")["stock"] == chihiros["stock"] - 1


def test_rechaza_pedido_sin_stock_suficiente(client):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")
    fluval = producto_por_nombre(client, "Fluval 307 Filtro Canister")

    resp = client.post("/api/pedidos", json={
        "cliente": "Ana Pérez",
        "telefono": "3001234567", "autoriza_datos": True,
        "items": [
            {"producto_id": prime["id"], "cantidad": 1},
            {"producto_id": fluval["id"], "cantidad": fluval["stock"] + 1},
        ],
    })

    assert resp.status_code == 400
    assert "Stock insuficiente" in resp.json()["detail"]
    # Todo o nada: tampoco se descontó el producto que sí tenía stock.
    assert producto_por_nombre(client, "Seachem Prime 250 ml")["stock"] == prime["stock"]
    assert producto_por_nombre(client, "Fluval 307 Filtro Canister")["stock"] == fluval["stock"]
