# Requerimientos · tienda-acuarios

Estado: `[x]` implementado y verificado · `[ ]` pendiente o en curso · `~~tachado~~` descartado.

Reglas (ver `AGENTS.md`, sección "Requerimientos"): todo requerimiento nuevo se registra aquí como `[ ]` con criterios de aceptación (CA) verificables **antes** de escribir código; se marca `[x]` solo cuando todos sus criterios tienen test o verificación y la suite está en verde, en el mismo PR. Los IDs no se reutilizan.

Tests: `tests/test_api.py`, `tests/test_inventario.py` (fija el comportamiento existente al hacer el inventario), `tests/test_eliminar_producto.py`, `tests/test_categorias.py` y `tests/test_migraciones.py`.

Verificación en navegador: los criterios de interfaz se recorrieron en el navegador de Orca con la app en una BD temporal y `ADMIN_TOKEN` definido. El detalle está en el PR de RF-11 (`feat/categorias`) y cubre RF-9, RF-10 CA7 y RF-11 CA10.

## Implementados

- [x] **RF-1 · Catálogo de productos**
  - CA1: `GET /api/productos` → 200 con todos los productos (`id`, `nombre`, `categoria`, `descripcion`, `precio`, `stock`, `imagen_url`), ordenados por categoría y nombre. *(`test_listar_productos`, `test_listado_ordenado_por_categoria_y_nombre`)*
  - CA2: `GET /api/productos?categoria=X` devuelve solo los productos de la categoría X. *(`test_filtrar_por_categoria`)*
  - CA3: `GET /api/categorias` → 200 con las categorías disponibles (desde RF-11, objetos `{id, nombre}`). *(`test_listar_categorias`)*

- [x] **RF-2 · Búsqueda sin tildes ni mayúsculas**
  - CA1: `GET /api/productos?q=ILUMINACION` encuentra los productos de "Iluminación". *(`test_busqueda_ignora_tildes_y_mayusculas`)*
  - CA2: el término se busca en nombre, descripción y categoría; sin coincidencias devuelve `[]`. *(`test_busqueda_en_nombre_y_descripcion`)*

- [x] **RF-3 · Crear producto (admin)**
  - CA1: `POST /api/productos` con datos válidos → 201 con el producto creado; sin `imagen_url` se asigna una imagen placeholder. *(`test_crear_producto`)*
  - CA2: nombre ya existente → 409. *(`test_crear_producto_con_nombre_repetido_da_409`)*
  - CA3: precio ≤ 0, stock < 0 o `categoria_id` inexistente → 422. *(`test_crear_producto_invalido_da_422`)*

- [x] **RF-4 · Editar producto (admin)**
  - CA1: `PATCH /api/productos/{id}` modifica solo los campos enviados → 200. *(`test_editar_producto_parcial`)*
  - CA2: id inexistente → 404. *(`test_editar_producto_inexistente_da_404`)*
  - CA3: renombrar a un nombre ya existente → 409. *(`test_editar_producto_con_nombre_repetido_da_409`)*

- [x] **RF-5 · Protección opcional de los endpoints de admin**
  - CA1: con `ADMIN_TOKEN` definido, `POST`/`PATCH /api/productos` sin cabecera `X-Admin-Token` o con un token incorrecto → 401; con el token correcto funcionan. *(`test_admin_exige_token_si_esta_configurado`)*
  - CA2: sin `ADMIN_TOKEN`, los endpoints de admin quedan abiertos. *(cubierto por todos los tests de RF-3 y RF-4)*

- [x] **RF-6 · Crear pedido**
  - CA1: `POST /api/pedidos` válido → 201 con id, líneas y total, y descuenta el stock. *(`test_crear_pedido_valido_descuenta_stock`)*
  - CA2: los precios salen de la BD; un precio enviado por el cliente se ignora. *(`test_pedido_ignora_precio_enviado_por_el_cliente`)*
  - CA3: líneas repetidas del mismo producto se fusionan en una. *(`test_pedido_fusiona_lineas_repetidas`)*
  - CA4: si alguna línea no tiene stock suficiente → 400 "Stock insuficiente" y no se descuenta nada (todo o nada). *(`test_rechaza_pedido_sin_stock_suficiente`)*
  - CA5: producto inexistente → 400 "Productos inexistentes". *(`test_pedido_con_producto_inexistente_da_400`)*
  - CA6: teléfono con caracteres no válidos o fuera de 7–15 dígitos, lista de ítems vacía o cantidad < 1 → 422. *(`test_pedido_invalido_da_422`)*

- [x] **RF-7 · Mensaje de pedido por WhatsApp**
  - CA1: la respuesta del pedido incluye `whatsapp_url` hacia `wa.me/<WHATSAPP_NUMBER>` con el número de pedido. *(`test_crear_pedido_valido_descuenta_stock`)*
  - CA2: el mensaje incluye cliente, cada línea con cantidad y subtotal, y el total en formato COP (`$150.000`). *(`test_mensaje_whatsapp_incluye_cliente_lineas_y_total`)*

- [x] **RF-8 · Catálogo inicial y páginas**
  - CA1: con la tabla vacía, el arranque siembra los 8 productos de `app/seed.py`. *(`test_listar_productos`)*
  - CA2: un nuevo arranque no vuelve a sembrar ni pisa los cambios hechos desde admin. *(`test_semilla_no_se_repite_ni_pisa_cambios`)*
  - CA3: `/` y `/admin` devuelven sus páginas HTML. *(`test_paginas_tienda_y_admin`)*

- [x] **RF-10 · Eliminar (desactivar) productos desde /admin** — borrado lógico con columna `activo` *(tests en `tests/test_eliminar_producto.py`)*
  - CA1: `DELETE /api/productos/{id}` → 204 y el producto queda con `activo = false`; no se borra la fila. Repetirlo también da 204. *(`test_eliminar_desactiva_sin_borrar_la_fila`, `test_eliminar_dos_veces_sigue_dando_204`)*
  - CA2: con `ADMIN_TOKEN` definido, sin token válido → 401; id inexistente → 404. *(`test_eliminar_exige_token_si_esta_configurado`, `test_eliminar_inexistente_da_404`)*
  - CA3: `GET /api/productos` (catálogo público) no incluye productos inactivos, tampoco al filtrar o buscar. *(`test_catalogo_publico_oculta_inactivos_tambien_al_filtrar_y_buscar`)*
  - CA4: un pedido que incluye un producto inactivo → 400 "Productos no disponibles: <nombre>", sin descontar stock. *(`test_pedido_con_producto_inactivo_da_400`)*
  - CA5: los pedidos anteriores que incluían el producto conservan sus líneas (nombre, precio y cantidad originales). *(`test_pedidos_anteriores_conservan_sus_lineas`)*
  - CA6: el panel `/admin` lista también los productos inactivos (`GET /api/productos?incluir_inactivos=true`, que exige el token si está configurado), marcados como tales, y permite reactivarlos (`PATCH /api/productos/{id}` con `{"activo": true}` → 200 y el producto vuelve al catálogo público). *(`test_admin_lista_inactivos_marcados`, `test_listar_inactivos_exige_token_si_esta_configurado`, `test_reactivar_producto`)*
  - CA7: en `/admin`, "Eliminar" pide confirmación antes de llamar a la API. *(`test_admin_js_pide_confirmacion_antes_de_eliminar`; en el navegador: cancelar no cambia nada, aceptar deja el producto "Inactivo" con "Reactivar" y lo quita de la tienda, y "Reactivar" lo devuelve)*
  - CA8: la migración de Alembic `0002` añade la columna con valor `true` para los productos existentes, sin perder datos de una BD ya en uso. *(`test_migracion_0002_deja_activos_los_productos_existentes`, `test_migraciones_coinciden_con_los_modelos`)*

- [x] **RF-9 · Interfaz web de tienda y administración** *(verificado en el navegador de Orca)*
  - CA1: la tienda muestra el catálogo con chips de categoría ("Todos" + categorías) y un buscador que filtra mientras se escribe. *(chip "Filtros" → 2 productos; escribir "iluminacion" → 2 productos de Iluminación)*
  - CA2: "Agregar" no permite superar el stock disponible (aviso en un toast) y está deshabilitado en productos agotados. *(stock 0 → "Agotado" y botón deshabilitado; con stock 1, el segundo "Agregar" avisa "Solo hay 1 unidades…")*
  - CA3: el carrito persiste al recargar (`localStorage`) y, al cargar el catálogo, ajusta precio y stock de sus ítems a los datos actuales. *(tras recargar se mantienen 3 unidades y el subtotal pasa de $1.040.000 a $1.050.000 al subir un precio)*
  - CA4: al finalizar el pedido se abre WhatsApp en una pestaña nueva sin que el navegador la bloquee, el carrito se vacía y aparece el número y total del pedido; si el servidor responde con error, se muestra el mensaje y la pestaña se cierra. *(error "Productos no disponibles" con la pestaña cerrada; después el pedido #1 abre `wa.me` con el mensaje y vacía el carrito)*
  - CA5: `/admin` lista los productos y permite guardar precio, stock y categoría de cada fila. *(stock de Fluval a 1; Seachem Prime pasa a otra categoría)*
  - CA6: `/admin` permite crear un producto con el formulario; las categorías del selector vienen de `/api/categorias`. *(producto creado en una categoría recién creada)*
  - CA7: el token de admin escrito en `/admin` se envía como `X-Admin-Token` y se conserva durante la sesión del navegador (`sessionStorage`). *(sin token: "Token de administración inválido" y tabla vacía; al escribirlo, carga el inventario y queda en `sessionStorage`)*

- [x] **RF-11 · Categorías dinámicas** — tabla `categorias` con CRUD en /admin *(tests en `tests/test_categorias.py`)*
  - CA1: `GET /api/categorias` devuelve las categorías de la BD como objetos `{id, nombre}`, ordenadas por nombre. `tienda.js` y `admin.js` se adaptaron en el mismo PR. *(`test_listar_categorias_como_objetos_ordenados`)*
  - CA2: `POST /api/categorias` (admin) → 201; nombre vacío o de menos de 2 caracteres → 422; nombre ya existente, sin distinguir mayúsculas ni tildes → 409. *(`test_crear_categoria`, `test_crear_categoria_con_nombre_vacio_da_422`, `test_crear_categoria_repetida_da_409_sin_distinguir_mayusculas_ni_tildes`)*
  - CA3: `PATCH /api/categorias/{id}` (admin) renombra → 200, y los productos de esa categoría muestran el nombre nuevo; id inexistente → 404; nombre ya existente → 409. *(`test_renombrar_categoria_se_refleja_en_sus_productos`, `test_renombrar_categoria_inexistente_da_404`, `test_renombrar_a_nombre_existente_da_409`)*
  - CA4: `DELETE /api/categorias/{id}` (admin) → 204 si no tiene productos; si tiene productos, **activos o inactivos**, → 409; id inexistente → 404. La FK en la BD también lo impide. *(`test_eliminar_categoria_sin_productos`, `test_eliminar_categoria_con_productos_activos_da_409`, `test_eliminar_categoria_con_solo_productos_inactivos_da_409`, `test_eliminar_categoria_inexistente_da_404`, `test_la_bd_tambien_impide_borrar_categorias_con_productos`)*
  - CA5: con `ADMIN_TOKEN` definido, crear, renombrar o eliminar sin token válido → 401. Listar sigue siendo público. *(`test_crud_de_categorias_exige_token_si_esta_configurado`)*
  - CA6: crear o editar un producto con una categoría inexistente → 422; mover un producto a otra categoría funciona. *(`test_producto_con_categoria_inexistente_da_422`, `test_mover_producto_a_otra_categoria`)*
  - CA7: `GET /api/productos?categoria=X` sigue filtrando por el nombre de la categoría, también tras renombrarla. *(`test_filtrar_por_nombre_de_categoria_tambien_tras_renombrar`)*
  - CA8: la semilla inicial crea 11 categorías: Iluminación, Filtros, Sustratos, Acondicionadores, Accesorios, Alimentos, Peces, Plantas naturales, Urnas y Acuarios, Calefacción y Aireación, y Medicamentos y Tests. *(`test_semilla_crea_las_11_categorias`)*
  - CA9: la migración `0003` crea la tabla, siembra las categorías y enlaza los productos existentes con la suya, sin perder datos de una BD ya en uso, incluidos pedidos y líneas. *(`test_migracion_0003_enlaza_productos_sin_perder_pedidos`, `test_bd_creada_sin_alembic_se_migra_sin_perder_datos`, `test_migraciones_coinciden_con_los_modelos`; también se probó sobre una copia de una BD local real)*
  - CA10: `/admin` tiene una sección de categorías para crear, renombrar y eliminar (con confirmación), y la tienda muestra en sus chips las categorías de la BD. Las 5 categorías base conservan su icono actual; las demás (sembradas o creadas desde `/admin`) usan un icono por defecto (🐟). *(`test_interfaz_categorias`; en el navegador: crear, duplicado → 409, renombrar, eliminar vacía, eliminar con productos → 409 también con solo inactivos, y chips con 🐟 en las categorías nuevas)*

## Pendientes

_Ninguno por ahora._

## Descartados

_Ninguno por ahora._
