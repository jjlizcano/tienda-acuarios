"""Migraciones de Alembic: BD nueva, BD creada antes de Alembic y coherencia con los modelos."""

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
import pytest
from sqlalchemy import func, inspect, select
from sqlalchemy.exc import IntegrityError

from app.database import Base, SessionLocal, engine
from app.migraciones import configuracion_alembic, migrar_bd
from app.models import Producto


def version_actual() -> str | None:
    with engine.connect() as conn:
        return MigrationContext.configure(conn).get_current_revision()


def version_head() -> str:
    return ScriptDirectory.from_config(configuracion_alembic()).get_current_head()


def test_bd_nueva_queda_en_la_ultima_version(client):
    tablas = set(inspect(engine).get_table_names())

    assert {"productos", "pedidos", "pedido_items", "alembic_version"} <= tablas
    assert version_actual() == version_head()


def test_migraciones_coinciden_con_los_modelos(client):
    """Si falla, se cambió un modelo sin crear su migración (`uv run alembic revision --autogenerate`)."""
    with engine.connect() as conn:
        diferencias = compare_metadata(MigrationContext.configure(conn), Base.metadata)

    assert diferencias == []


def test_bd_creada_sin_alembic_se_migra_sin_perder_datos(bd_vacia):
    # Simula una BD de producción creada con create_all antes de introducir Alembic: el esquema
    # de 0001 (idéntico al que creaba create_all) sin la tabla alembic_version.
    command.upgrade(configuracion_alembic(), "0001")
    with engine.begin() as conn:
        conn.exec_driver_sql("DROP TABLE alembic_version")
        conn.exec_driver_sql(
            "INSERT INTO productos (nombre, categoria, descripcion, precio, stock, imagen_url) "
            "VALUES ('Producto existente', 'Filtros', 'Ya estaba en la BD.', 10000, 3, 'https://example.com/x.png')"
        )
    assert version_actual() is None

    migrar_bd()

    assert version_actual() == version_head()
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Producto)) == 1
        producto = db.scalar(select(Producto).where(Producto.nombre == "Producto existente"))
        assert (producto.stock, producto.categoria.nombre, producto.activo) == (3, "Filtros", True)


def test_migrar_dos_veces_no_falla(client):
    migrar_bd()

    assert version_actual() == version_head()


def test_migracion_0005_copia_las_fotos_propias_existentes(bd_vacia):
    # RF-18 CA2: las fotos que ya tenían los productos pasan a ser su primera foto; los placeholder no.
    command.upgrade(configuracion_alembic(), "0004")
    with engine.begin() as conn:
        categoria = conn.exec_driver_sql("SELECT id FROM categorias WHERE nombre = 'Filtros'").scalar()
        for id_, url in (
            (1, "/media/productos/1-abc.webp"),
            (2, "https://cdn.example.com/2.webp"),
            (3, "https://placehold.co/600x400/0c4a6e/e0f2fe/png?text=Tres"),
            (4, "HTTPS://WWW.PLACEHOLD.CO/1x1"),
        ):
            conn.exec_driver_sql(
                "INSERT INTO productos (id, nombre, categoria_id, descripcion, precio, stock, imagen_url, activo) "
                f"VALUES ({id_}, 'Producto {id_}', {categoria}, 'x', 10000, 2, '{url}', 1)"
            )

    migrar_bd()

    assert version_actual() == version_head()
    with engine.connect() as conn:
        filas = conn.exec_driver_sql(
            "SELECT producto_id, url, orden FROM producto_imagenes ORDER BY producto_id"
        ).all()
    assert [tuple(f) for f in filas] == [
        (1, "/media/productos/1-abc.webp", 0),
        (2, "https://cdn.example.com/2.webp", 0),
    ]
    with SessionLocal() as db:
        productos = {p.id: p for p in db.scalars(select(Producto))}
        assert len(productos) == 4  # no se pierde ningún producto
        assert productos[3].imagenes == [] and productos[3].imagen_url.startswith("https://placehold.co/")
        assert productos[1].imagen_url == productos[1].imagenes[0].url


def test_bd_nueva_no_reutiliza_ids_de_productos(client):
    with engine.connect() as conn:
        ddl = conn.exec_driver_sql("SELECT sql FROM sqlite_master WHERE name = 'productos'").scalar()

    assert "AUTOINCREMENT" in ddl


def test_migracion_0006_activa_autoincrement_sin_perder_datos(bd_vacia):
    # RF-20 CA8: BD en uso, con un pedido y una foto que apuntan a un producto.
    command.upgrade(configuracion_alembic(), "0005")
    with engine.begin() as conn:
        categoria = conn.exec_driver_sql("SELECT id FROM categorias WHERE nombre = 'Filtros'").scalar()
        for id_ in (3, 7):
            conn.exec_driver_sql(
                "INSERT INTO productos (id, nombre, categoria_id, descripcion, precio, stock, imagen_url, activo) "
                f"VALUES ({id_}, 'Producto {id_}', {categoria}, 'x', 10000, 2, '/media/productos/{id_}.webp', 0)"
            )
        conn.exec_driver_sql(
            "INSERT INTO pedidos (id, cliente, telefono, total, creado_en) "
            "VALUES (1, 'Cliente', '3000000000', 10000, '2026-01-01 00:00:00')"
        )
        conn.exec_driver_sql(
            "INSERT INTO pedido_items (pedido_id, producto_id, nombre, precio_unitario, cantidad, subtotal) "
            "VALUES (1, 3, 'Producto 3', 10000, 1, 10000)"
        )
        conn.exec_driver_sql(
            "INSERT INTO producto_imagenes (producto_id, url, orden) VALUES (7, '/media/productos/7.webp', 0)"
        )

    migrar_bd()

    assert version_actual() == version_head()
    with engine.connect() as conn:
        secuencias = conn.exec_driver_sql("SELECT name, seq FROM sqlite_sequence").all()
        productos = conn.exec_driver_sql("SELECT id, nombre, activo FROM productos ORDER BY id").all()
        lineas = conn.exec_driver_sql("SELECT producto_id FROM pedido_items").scalars().all()
        fotos = conn.exec_driver_sql("SELECT producto_id FROM producto_imagenes").scalars().all()
        assert compare_metadata(MigrationContext.configure(conn), Base.metadata) == []
    assert [tuple(f) for f in secuencias] == [("productos", 7)]
    assert [tuple(f) for f in productos] == [(3, "Producto 3", 0), (7, "Producto 7", 0)]
    assert (lineas, fotos) == ([3], [7])

    # La tabla recreada conserva las CHECK, el nombre único y la FK de categoría.
    for nombre, categoria_id, precio, stock in (
        ("Precio cero", categoria, 0, 1),
        ("Stock negativo", categoria, 1, -1),
        ("Producto 3", categoria, 1, 1),
        ("Sin categoría", 999, 1, 1),
    ):
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.exec_driver_sql(
                "INSERT INTO productos (nombre, categoria_id, descripcion, precio, stock, imagen_url) "
                f"VALUES ('{nombre}', {categoria_id}, 'x', {precio}, {stock}, 'x')"
            )
