"""RF-11 · Categorías dinámicas: tabla `categorias` con CRUD en /admin."""

import pytest
from alembic import command
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.database import SessionLocal, engine
from app.migraciones import configuracion_alembic
from app.models import Categoria, PedidoItem, Producto

ADMIN = {"X-Admin-Token": "token-de-prueba"}  # el token ficticio de conftest.py (RF-5 CA2)

TOKEN = "token-de-prueba"

CATEGORIAS_SEMILLA = {
    "Iluminación", "Filtros", "Sustratos", "Acondicionadores", "Accesorios",
    "Alimentos", "Peces", "Plantas naturales", "Urnas y Acuarios",
    "Calefacción y Aireación", "Medicamentos y Tests",
}


def categorias(client) -> list[dict]:
    return client.get("/api/categorias").json()


def id_categoria(client, nombre: str) -> int:
    return next(c["id"] for c in categorias(client) if c["nombre"] == nombre)


def producto_por_nombre(client, nombre: str, **params) -> dict:
    return next(p for p in client.get("/api/productos", params=params).json() if p["nombre"] == nombre)


# CA1


def test_listar_categorias_como_objetos_ordenados(client):
    resp = client.get("/api/categorias")

    assert resp.status_code == 200
    datos = resp.json()
    assert all(c.keys() == {"id", "nombre"} for c in datos)
    nombres = [c["nombre"] for c in datos]
    assert nombres == sorted(nombres)


# CA2


def test_crear_categoria(client):
    resp = client.post("/api/categorias", json={"nombre": "  Decoración  "}, headers=ADMIN)

    assert resp.status_code == 201
    creada = resp.json()
    assert creada["nombre"] == "Decoración"
    assert creada in categorias(client)


def test_crear_categoria_con_nombre_vacio_da_422(client):
    for nombre in ("", "   ", "x"):
        assert client.post("/api/categorias", json={"nombre": nombre}, headers=ADMIN).status_code == 422


def test_crear_categoria_repetida_da_409_sin_distinguir_mayusculas_ni_tildes(client):
    for nombre in ("Filtros", "filtros", "ILUMINACION"):
        assert client.post("/api/categorias", json={"nombre": nombre}, headers=ADMIN).status_code == 409
    assert len(categorias(client)) == len(CATEGORIAS_SEMILLA)


# CA3


def test_renombrar_categoria_se_refleja_en_sus_productos(client):
    sustratos = id_categoria(client, "Sustratos")

    resp = client.patch(f"/api/categorias/{sustratos}", json={"nombre": "Sustratos y gravas"}, headers=ADMIN)

    assert resp.status_code == 200
    assert resp.json() == {"id": sustratos, "nombre": "Sustratos y gravas"}
    assert producto_por_nombre(client, "Seachem Flourite Black 7 kg")["categoria"] == "Sustratos y gravas"


def test_renombrar_categoria_inexistente_da_404(client):
    assert client.patch("/api/categorias/99999", json={"nombre": "Nueva"}, headers=ADMIN).status_code == 404


def test_renombrar_a_nombre_existente_da_409(client):
    sustratos = id_categoria(client, "Sustratos")

    assert client.patch(f"/api/categorias/{sustratos}", json={"nombre": "filtros"}, headers=ADMIN).status_code == 409
    # Cambiar solo mayúsculas del propio nombre sí se permite.
    assert client.patch(f"/api/categorias/{sustratos}", json={"nombre": "SUSTRATOS"}, headers=ADMIN).status_code == 200


# CA4


def test_eliminar_categoria_sin_productos(client):
    peces = id_categoria(client, "Peces")

    assert client.delete(f"/api/categorias/{peces}", headers=ADMIN).status_code == 204
    assert "Peces" not in {c["nombre"] for c in categorias(client)}


def test_eliminar_categoria_con_productos_activos_da_409(client):
    filtros = id_categoria(client, "Filtros")

    resp = client.delete(f"/api/categorias/{filtros}", headers=ADMIN)

    assert resp.status_code == 409
    assert "2 productos" in resp.json()["detail"]
    assert "Filtros" in {c["nombre"] for c in categorias(client)}


def test_eliminar_categoria_con_solo_productos_inactivos_da_409(client):
    acondicionadores = id_categoria(client, "Acondicionadores")
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")
    client.delete(f"/api/productos/{prime['id']}", headers=ADMIN)  # su único producto queda inactivo

    assert client.delete(f"/api/categorias/{acondicionadores}", headers=ADMIN).status_code == 409


def test_eliminar_categoria_inexistente_da_404(client):
    assert client.delete("/api/categorias/99999", headers=ADMIN).status_code == 404


def test_la_bd_tambien_impide_borrar_categorias_con_productos(client):
    filtros = id_categoria(client, "Filtros")
    with SessionLocal() as db, pytest.raises(IntegrityError):
        db.execute(text("DELETE FROM categorias WHERE id = :id"), {"id": filtros})
        db.commit()


# CA5


def test_crud_de_categorias_exige_token_si_esta_configurado(client, monkeypatch):
    peces = id_categoria(client, "Peces")
    monkeypatch.setattr("app.main.ADMIN_TOKEN", TOKEN)
    malo = {"X-Admin-Token": "otro"}

    assert client.post("/api/categorias", json={"nombre": "Decoración"}).status_code == 401
    assert client.patch(f"/api/categorias/{peces}", json={"nombre": "X1"}, headers=malo).status_code == 401
    assert client.delete(f"/api/categorias/{peces}").status_code == 401
    assert client.get("/api/categorias").status_code == 200  # listar es público

    bueno = {"X-Admin-Token": TOKEN}
    assert client.post("/api/categorias", json={"nombre": "Decoración"}, headers=bueno).status_code == 201
    assert client.patch(f"/api/categorias/{peces}", json={"nombre": "Peces vivos"}, headers=bueno).status_code == 200
    assert client.delete(f"/api/categorias/{peces}", headers=bueno).status_code == 204


# CA6


def test_producto_con_categoria_inexistente_da_422(client):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")

    crear = client.post("/api/productos", json={
        "nombre": "Producto X", "categoria_id": 99999, "descripcion": "x", "precio": 1000, "stock": 1,
    }, headers=ADMIN)
    editar = client.patch(f"/api/productos/{prime['id']}", json={"categoria_id": 99999}, headers=ADMIN)

    assert (crear.status_code, editar.status_code) == (422, 422)
    assert crear.json()["detail"] == "La categoría no existe"


def test_mover_producto_a_otra_categoria(client):
    prime = producto_por_nombre(client, "Seachem Prime 250 ml")
    medicamentos = id_categoria(client, "Medicamentos y Tests")

    resp = client.patch(f"/api/productos/{prime['id']}", json={"categoria_id": medicamentos}, headers=ADMIN)

    assert resp.status_code == 200
    assert (resp.json()["categoria_id"], resp.json()["categoria"]) == (medicamentos, "Medicamentos y Tests")
    # Acondicionadores queda vacía y ya se puede eliminar.
    assert client.delete(f"/api/categorias/{id_categoria(client, 'Acondicionadores')}", headers=ADMIN).status_code == 204


# CA7


def test_filtrar_por_nombre_de_categoria_tambien_tras_renombrar(client):
    filtros = id_categoria(client, "Filtros")
    esperados = {"Fluval 307 Filtro Canister", "AquaClear 50 Filtro de Mochila"}

    antes = {p["nombre"] for p in client.get("/api/productos", params={"categoria": "Filtros"}).json()}
    client.patch(f"/api/categorias/{filtros}", json={"nombre": "Filtración"}, headers=ADMIN)
    despues = {p["nombre"] for p in client.get("/api/productos", params={"categoria": "Filtración"}).json()}

    assert antes == despues == esperados
    assert client.get("/api/productos", params={"categoria": "Filtros"}).json() == []


# CA8


def test_semilla_crea_las_11_categorias(client):
    assert {c["nombre"] for c in categorias(client)} == CATEGORIAS_SEMILLA


# CA9


def test_migracion_0003_enlaza_productos_sin_perder_pedidos(bd_vacia):
    config = configuracion_alembic()
    command.upgrade(config, "0002")
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "INSERT INTO productos (id, nombre, categoria, descripcion, precio, stock, imagen_url, activo) VALUES "
            "(1, 'Filtro previo', 'Filtros', 'x', 10000, 4, 'https://example.com/1.png', 1), "
            "(2, 'Producto retirado', 'Categoría antigua', 'x', 5000, 0, 'https://example.com/2.png', 0)"
        )
        conn.exec_driver_sql(
            "INSERT INTO pedidos (id, cliente, telefono, total, creado_en) "
            "VALUES (1, 'Ana', '3001234567', 20000, '2026-01-01 00:00:00')"
        )
        conn.exec_driver_sql(
            "INSERT INTO pedido_items (pedido_id, producto_id, nombre, precio_unitario, cantidad, subtotal) "
            "VALUES (1, 1, 'Filtro previo', 10000, 2, 20000)"
        )

    command.upgrade(config, "head")

    with SessionLocal() as db:
        previo = db.scalar(select(Producto).where(Producto.nombre == "Filtro previo"))
        retirado = db.scalar(select(Producto).where(Producto.nombre == "Producto retirado"))
        assert (previo.categoria.nombre, previo.stock, previo.activo) == ("Filtros", 4, True)
        # Una categoría en uso que no está en la semilla se crea para no perder el dato.
        assert (retirado.categoria.nombre, retirado.activo) == ("Categoría antigua", False)
        assert set(db.scalars(select(Categoria.nombre))) == CATEGORIAS_SEMILLA | {"Categoría antigua"}
        item = db.scalar(select(PedidoItem))
        assert (item.producto_id, item.cantidad, item.subtotal) == (1, 2, 20_000)

    with engine.connect() as conn:
        assert conn.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1  # se reactivan tras migrar
        assert conn.exec_driver_sql("PRAGMA foreign_key_check").fetchall() == []
        # La tabla recreada conserva sus CHECK.
        with pytest.raises(IntegrityError):
            conn.exec_driver_sql("UPDATE productos SET precio = 0 WHERE id = 1")


# CA10 (interfaz): ver test_interfaz_categorias en este mismo archivo y la verificación en navegador del PR.
# Desde RF-16 CA3 los chips no llevan iconos.


def test_interfaz_categorias(client):
    tienda = client.get("/static/js/tienda.js").text
    admin = client.get("/static/js/admin.js").text
    admin_html = client.get("/admin").text

    assert "ICONO_POR_DEFECTO" not in tienda and "ICONOS" not in tienda  # RF-16 CA3
    assert 'id="lista-categorias"' in admin_html and 'id="form-categoria"' in admin_html
    assert "/api/categorias" in admin and 'method: "DELETE"' in admin
