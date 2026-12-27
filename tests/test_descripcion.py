"""RF-35: descripción de hasta 2.000 caracteres, con párrafos."""

import json
import re
import shutil
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import event, inspect
from sqlalchemy.exc import IntegrityError, OperationalError

from app.database import Base, engine
from app.migraciones import configuracion_alembic

ADMIN = {"X-Admin-Token": "token-de-prueba"}
AYUDA = (
    "El primer párrafo es el resumen que se ve junto al precio. Lo que escribas después de un salto "
    'de línea sale abajo, en "Descripción del producto".'
)


# ---------- CA1: API ----------


def crear(client, descripcion: str, nombre: str = "Producto con párrafos"):
    datos = {"nombre": nombre, "categoria_id": 1, "descripcion": descripcion, "precio": 1000, "stock": 1}
    return client.post("/api/productos", json=datos, headers=ADMIN)


def test_descripcion_de_2000_con_parrafos(client):
    inicio = "Resumen de prueba.\n\nSegundo párrafo.\nTercero: "
    texto = inicio + "ñ" * (2000 - len(inicio))
    assert len(texto) == 2000

    creado = crear(client, texto)
    assert creado.status_code == 201
    assert client.get(f"/api/productos/{creado.json()['id']}").json()["descripcion"] == texto

    editado = client.patch("/api/productos/1", json={"descripcion": texto}, headers=ADMIN)
    assert editado.status_code == 200
    assert client.get("/api/productos/1").json()["descripcion"] == texto


def test_saltos_de_linea_y_lineas_vacias(client):
    # Las líneas vacías del principio se quitan: la primera línea con texto es el resumen.
    creado = crear(client, "\r\n  \r\n\nResumen.\r\n\r\nDetalle.\rFin.\n\n")
    assert creado.json()["descripcion"] == "Resumen.\n\nDetalle.\nFin."
    # Un salto `\r\n` cuenta 1: 2.000 caracteres para quien escribe siguen siendo 2.000.
    justo = "a\r\n" * 999 + "bb"
    editado = client.patch("/api/productos/1", json={"descripcion": justo}, headers=ADMIN)
    assert editado.status_code == 200
    assert len(editado.json()["descripcion"]) == 2000


# ---------- CA1: migración 0011 ----------

LARGA = "Resumen con ñ y 'comillas'.\r\n\r\nDetalle.\n" + "x" * 1500


def bd_en_0010_con_datos() -> int:
    """BD en uso: productos (uno inactivo), fotos y un pedido, con el id 9 ya usado y eliminado."""
    command.upgrade(configuracion_alembic(), "0010")
    with engine.begin() as conn:
        categoria = conn.exec_driver_sql("SELECT id FROM categorias WHERE nombre = 'Filtros'").scalar()
        for id_, activo in ((3, 1), (7, 0), (9, 1)):
            conn.exec_driver_sql(
                "INSERT INTO productos (id, nombre, categoria_id, descripcion, precio, stock, imagen_url, activo) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (id_, f"Producto {id_}", categoria, f"Primera {id_}.\nSegunda.", 1000 * id_, id_, f"/media/{id_}.webp", activo),
            )
        conn.exec_driver_sql("DELETE FROM productos WHERE id = 9")
        for orden, producto in enumerate((7, 7, 3)):
            conn.exec_driver_sql(
                "INSERT INTO producto_imagenes (producto_id, url, orden) VALUES (?, ?, ?)",
                (producto, f"/media/productos/{producto}-{orden}.webp", orden),
            )
        conn.exec_driver_sql(
            "INSERT INTO pedidos (id, cliente, telefono, total, creado_en, estado) "
            "VALUES (1, 'Cliente ficticio', '3000000000', 3000, '2026-01-01 00:00:00', 'pendiente')"
        )
        conn.exec_driver_sql(
            "INSERT INTO pedido_items (pedido_id, producto_id, nombre, precio_unitario, cantidad, subtotal) "
            "VALUES (1, 3, 'Producto 3', 3000, 1, 3000)"
        )
    return categoria


def datos() -> dict[str, list]:
    """Todas las filas de todas las tablas, `sqlite_sequence` incluida, menos la versión de Alembic."""
    tablas = [t for t in inspect(engine).get_table_names() if t != "alembic_version"] + ["sqlite_sequence"]
    with engine.connect() as conn:
        return {t: [tuple(f) for f in conn.exec_driver_sql(f"SELECT * FROM {t} ORDER BY 1")] for t in tablas}


def comprobar_restricciones(categoria: int) -> None:
    with engine.connect() as conn:
        assert "AUTOINCREMENT" in conn.exec_driver_sql(
            "SELECT sql FROM sqlite_master WHERE name = 'productos'"
        ).scalar()
        assert conn.exec_driver_sql("PRAGMA foreign_key_check").all() == []
    assert [i["name"] for i in inspect(engine).get_indexes("productos")] == ["ix_productos_categoria_id"]
    insertar = "INSERT INTO productos (nombre, categoria_id, descripcion, precio, stock, imagen_url) VALUES (?, ?, 'x', ?, ?, 'x')"
    for fila, motivo in (
        (("Precio cero", categoria, 0, 1), "ck_precio_positivo"),
        (("Stock negativo", categoria, 1, -1), "ck_stock_no_negativo"),
        (("Producto 3", categoria, 1, 1), "UNIQUE constraint failed: productos.nombre"),
        (("Sin categoría", 999, 1, 1), "FOREIGN KEY"),
    ):
        with pytest.raises(IntegrityError, match=motivo), engine.begin() as conn:
            conn.exec_driver_sql(insertar, fila)
    with pytest.raises(IntegrityError, match="FOREIGN KEY"), engine.begin() as conn:
        conn.exec_driver_sql("DELETE FROM productos WHERE id = 3")  # tiene un pedido y una foto
    with engine.begin() as conn:
        # Se inserta sin `activo`: el valor por defecto también se conserva.
        nuevo = conn.exec_driver_sql(insertar, ("Siguiente", categoria, 1, 1)).lastrowid
        assert conn.exec_driver_sql("SELECT activo FROM productos WHERE id = ?", (nuevo,)).scalar() == 1
    assert nuevo == 10  # el 9 ya se usó, aunque ese producto se eliminó (RF-20)


def test_migracion_0011_conserva_todo(bd_vacia):
    categoria = bd_en_0010_con_datos()
    antes = datos()
    assert antes["sqlite_sequence"] == [("productos", 9)]

    command.upgrade(configuracion_alembic(), "0011")

    assert datos() == antes
    columnas = {c["name"]: c for c in inspect(engine).get_columns("productos")}
    assert columnas["descripcion"]["type"].length == 2000 and not columnas["descripcion"]["nullable"]
    with engine.connect() as conn:
        diferencias = compare_metadata(MigrationContext.configure(conn), Base.metadata)
        assert sorted((op, tabla.name) for op, tabla in diferencias) == [
            ("add_table", "cupo_intenciones"), ("add_table", "intenciones_pedido")
        ]
    comprobar_restricciones(categoria)
    command.upgrade(configuracion_alembic(), "0012")
    with engine.connect() as conn:
        diferencias = compare_metadata(MigrationContext.configure(conn), Base.metadata)
        assert [(op, tabla.name) for op, tabla in diferencias] == [("add_table", "cupo_intenciones")]
    command.upgrade(configuracion_alembic(), "0013")
    with engine.connect() as conn:
        assert compare_metadata(MigrationContext.configure(conn), Base.metadata) == []


def test_migracion_0011_bajar_no_corta_textos(bd_vacia):
    categoria = bd_en_0010_con_datos()
    command.upgrade(configuracion_alembic(), "0011")
    with engine.begin() as conn:
        conn.exec_driver_sql("UPDATE productos SET descripcion = ? WHERE id = 3", (LARGA,))
    antes = datos()

    command.downgrade(configuracion_alembic(), "0010")

    assert datos() == antes
    columnas = {c["name"]: c for c in inspect(engine).get_columns("productos")}
    assert columnas["descripcion"]["type"].length == 300
    comprobar_restricciones(categoria)

    antes = datos()
    command.upgrade(configuracion_alembic(), "0011")  # y se puede volver a subir
    assert datos() == antes


def test_migracion_0011_sin_productos_conserva_la_secuencia(bd_vacia):
    bd_en_0010_con_datos()
    with engine.begin() as conn:
        for tabla in ("pedido_items", "producto_imagenes", "productos"):
            conn.exec_driver_sql(f"DELETE FROM {tabla}")

    command.upgrade(configuracion_alembic(), "0011")

    assert datos()["sqlite_sequence"] == [("productos", 9)]


@pytest.mark.parametrize("migrar, origen, destino", [(command.upgrade, "0010", "0011"), (command.downgrade, "0011", "0010")])
def test_migracion_0011_interrumpida_se_puede_repetir(bd_vacia, tmp_path, migrar, origen, destino):
    """Copia la BD del disco antes de cada sentencia: es lo que quedaría si el proceso muriera ahí."""
    categoria = bd_en_0010_con_datos()
    command.upgrade(configuracion_alembic(), origen)
    antes = datos()
    bd = Path(engine.url.database)
    diario = Path(f"{bd}-journal")
    cortes = []

    def copiar(conn, cursor, sentencia, *_):
        copia = tmp_path / f"{len(cortes)}.db"
        shutil.copyfile(bd, copia)
        if diario.exists():
            shutil.copyfile(diario, f"{copia}-journal")
        cortes.append((copia, sentencia))

    event.listen(engine, "before_cursor_execute", copiar)
    try:
        migrar(configuracion_alembic(), destino)
    finally:
        event.remove(engine, "before_cursor_execute", copiar)
    for paso in ("CREATE TABLE _alembic_tmp", "INSERT INTO _alembic_tmp", "DROP TABLE productos", "ALTER TABLE", "UPDATE alembic_version"):
        assert any(paso in sentencia for _, sentencia in cortes), paso

    con_resto = 0
    for copia, sentencia in cortes:
        engine.dispose()
        diario.unlink(missing_ok=True)
        shutil.copyfile(copia, bd)
        if Path(f"{copia}-journal").exists():
            shutil.copyfile(f"{copia}-journal", diario)
        tras_el_corte = datos()
        con_resto += tras_el_corte.pop("_alembic_tmp_productos", None) is not None
        assert tras_el_corte["productos"] == antes["productos"], sentencia  # nunca falta la tabla original

        migrar(configuracion_alembic(), destino)

        assert datos() == antes, sentencia  # tampoco queda la tabla temporal
    assert con_resto >= 5  # del INSERT al UPDATE de la versión: si no, esta prueba no probaría nada
    comprobar_restricciones(categoria)


def test_migracion_0011_no_borra_la_unica_copia(bd_vacia):
    # No debería ocurrir: sin `productos`, la tabla temporal podría ser lo único que queda.
    bd_en_0010_con_datos()
    productos = datos()["productos"]
    with engine.begin() as conn:
        conn.exec_driver_sql("ALTER TABLE productos RENAME TO _alembic_tmp_productos")
    try:
        with pytest.raises(OperationalError, match="already exists"):
            command.upgrade(configuracion_alembic(), "0011")
        assert datos()["_alembic_tmp_productos"] == productos
    finally:
        with engine.begin() as conn:  # no está en los modelos: `bd_vacia` no la borraría
            for tabla in ("pedido_items", "producto_imagenes", "_alembic_tmp_productos"):
                conn.exec_driver_sql(f"DROP TABLE {tabla}")


# ---------- CA2 y CA3: /admin ----------


@pytest.mark.parametrize("formulario, campo", [("form-nuevo", "descripcion-nueva"), ("form-editar", "descripcion-editar")])
def test_admin_descripcion_en_varias_lineas(client, formulario, campo):
    html = client.get("/admin").text
    form = html[html.index(f'<form id="{formulario}"'):]
    form = form[:form.index("</form>")]

    [cuadro] = re.findall(r'<textarea name="descripcion"[^>]*>', form)
    assert f'id="{campo}"' in cuadro and " required " in cuadro
    assert "maxlength" not in cuadro  # cortaría en silencio un texto pegado
    assert f'<label for="{campo}"' in form
    # La ayuda va antes del cuadro, y el lector de pantalla la lee con él, igual que la cuenta y el aviso.
    assert form.index(f'<p id="{campo}-ayuda"') < form.index(AYUDA) < form.index(cuadro)
    assert f'aria-describedby="{campo}-ayuda {campo}-cuenta {campo}-aviso"' in cuadro
    assert f'<p id="{campo}-cuenta" data-cuenta' in form
    assert f'<p id="{campo}-aviso" data-aviso role="status"' in form


def test_admin_cuenta_el_primer_parrafo(client):
    js = client.get("/static/js/admin.js").text.replace("\r\n", "\n")
    assert "const MAX_DESCRIPCION = 2000;" in js and "const MAX_RESUMEN = 95;" in js
    inicio = js.index("function actualizarCuentaDescripcion")
    cuenta = js[inicio:js.index("\n}\n", inicio)]
    assert "campo.value.trim()" in cuenta and 'texto.split("\\n")[0]' in cuenta
    assert "resumen > MAX_RESUMEN" in cuenta and "ocupará más de 2 líneas en la ficha" in cuenta
    # Solo avisa: no bloquea el formulario. Y no repite el anuncio si el aviso no cambia.
    assert "setCustomValidity" not in cuenta and "disabled" not in cuenta
    assert "if (aviso.textContent !== avisos.join(" in cuenta
    # Se actualiza al escribir, al vaciar el alta y al abrir la edición.
    assert 'campo.addEventListener("input", () => actualizarCuentaDescripcion(campo))' in js
    assert '.addEventListener("reset", () => setTimeout(() => actualizarCuentaDescripcion(campo)))' in js
    abrir = js[js.index("function abrirEdicion"):]
    assert "actualizarCuentaDescripcion(campos.descripcion)" in abrir[:abrir.index("\n}\n")]


# ---------- CA4, CA5 y CA6: la ficha, las tarjetas y la vista previa ----------

TRES_PARTES = "Resumen del filtro.\n\nDosificación: 5 ml.\nPrecauciones: ninguna."


def funcion(js: str, nombre: str) -> str:
    inicio = js.index(f"function {nombre}(")
    return js[inicio:js.index("\n}\n", inicio)]


def archivo(client, ruta: str) -> str:
    return client.get(ruta).text.replace("\r\n", "\n")


def test_la_vista_previa_usa_el_resumen_y_google_y_el_buscador_todo(client):
    assert client.patch("/api/productos/1", json={"descripcion": TRES_PARTES}, headers=ADMIN).status_code == 200
    pagina = client.get("/producto/1").text

    for marca in ('name="description"', 'property="og:description"'):
        [contenido] = re.findall(f'<meta {marca} content="([^"]*)">', pagina)
        assert contenido.startswith("Resumen del filtro. · $") and "Dosificación" not in contenido

    [datos] = re.findall(r'<script type="application/ld\+json">(.*?)</script>', pagina, re.S)
    assert json.loads(datos)["description"] == TRES_PARTES
    assert [p["id"] for p in client.get("/api/productos", params={"q": "precauciones"}).json()] == [1]


def test_con_solo_resumen_la_vista_previa_lo_lleva_entero(client):
    texto = "Solo un párrafo, " + "largo " * 45 + "y entero."
    assert client.patch("/api/productos/1", json={"descripcion": texto}, headers=ADMIN).status_code == 200
    [contenido] = re.findall(r'<meta property="og:description" content="([^"]*)">', client.get("/producto/1").text)
    assert contenido.startswith(f"{texto} · $")


def test_la_ficha_y_la_tarjeta_parten_la_descripcion(client):
    js = archivo(client, "/static/js/tienda.js")
    partir = funcion(js, "partirDescripcion")
    assert r"split(/\r\n|\r|\n/)" in partir and r"replace(/^\s*\n/" in partir
    # Los párrafos se conservan al volver a unir las líneas.
    assert r'return { resumen: resumen.trim(), completa: resto.join("\n").replace(' in partir
    assert "escaparHTML(partirDescripcion(p.descripcion).resumen)" in js  # la tarjeta
    assert "escaparHTML(p.descripcion)" not in js


def test_la_seccion_va_bajo_la_columna_y_antes_del_pie(client):
    ficha = funcion(archivo(client, "/static/js/tienda.js"), "renderDetalle")
    orden = ['data-dato="categoria"', 'data-dato="nombre"', 'data-dato="descripcion"', 'data-dato="precio"',
             'data-dato="stock"', "data-ver-carrito", 'data-dato="completa"', 'data-dato="pie"']
    posiciones = [ficha.index(parte) for parte in orden]
    assert posiciones == sorted(posiciones)
    seccion = ficha[ficha.index("<section"):ficha.index("</section>")]
    # Cada parte en su sitio: el resumen junto al precio y lo demás en la sección.
    assert "const { resumen, completa } = partirDescripcion(p.descripcion);" in ficha
    [resumen] = re.findall(r'<p data-dato="descripcion"[^>]*>(.*?)</p>', ficha)
    assert resumen == "${escaparHTML(resumen)}"
    assert "${escaparHTML(completa)}" in seccion and "${escaparHTML(resumen)}" not in seccion
    assert '${completa ? "" : "hidden"}' in seccion and "${completa && `" in seccion  # sin título si no hay texto
    assert re.search(r"<h3 [^>]*>Descripción del producto</h3>", seccion)  # el nombre del producto es h2
    assert "whitespace-pre-line" in seccion and "<details" not in seccion


def test_estilos_de_la_descripcion(client):
    css = archivo(client, "/static/css/app.css")
    assert '.columna-ficha > [data-dato="descripcion"], .ficha-completa { overflow-wrap: anywhere; }' in css
    [regla] = re.findall(r"^  \.ficha-completa \{([^}]*)\}", css, re.M)
    assert "border-top: var(--borde)" in regla and "display" not in regla  # `display` anularía `hidden`


def test_la_ficha_preparada_ya_pinta_la_seccion(client):
    """Sin ella, Tailwind crearía sus estilos al abrir y la primera apertura saldría tarde (RF-30)."""
    preparar = funcion(archivo(client, "/static/js/tienda.js"), "prepararFicha")
    assert r'descripcion: "a\nb"' in preparar
