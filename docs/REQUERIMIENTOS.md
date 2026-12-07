# Requerimientos · tienda-acuarios

Estado: `[x]` implementado y verificado · `[ ]` pendiente o en curso · `~~tachado~~` descartado.

Reglas (ver `AGENTS.md`, sección "Requerimientos"): todo requerimiento nuevo se registra aquí como `[ ]` con criterios de aceptación (CA) verificables **antes** de escribir código; se marca `[x]` solo cuando todos sus criterios tienen test o verificación y la suite está en verde, en el mismo PR. Los IDs no se reutilizan.

Tests: `tests/test_api.py`, `tests/test_inventario.py` (fija el comportamiento existente al hacer el inventario), `tests/test_eliminar_producto.py`, `tests/test_categorias.py`, `tests/test_fotos.py`, `tests/test_detalle.py`, `tests/test_configuracion.py`, `tests/test_diseno.py` y `tests/test_migraciones.py`.

Verificación en navegador: los criterios de interfaz se recorrieron en el navegador de Orca con la app en una BD temporal y `ADMIN_TOKEN` definido. El detalle está en el PR de RF-11 (`feat/categorias`), que cubre RF-9, RF-10 CA7 y RF-11 CA10, en el de RF-12/RF-13 (`feat/fotos-y-detalle`), en el de RF-14 (`feat/config-whatsapp`), en el de RF-15 (`feat/rediseno-ui`) en el de RF-16 (`ui-redesign`) y en el de RF-17 (`feat/fotos-avif`).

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
  - CA1: la respuesta del pedido incluye `whatsapp_url` hacia `wa.me/<numero>` ~~`wa.me/<WHATSAPP_NUMBER>`~~ (el número configurado, RF-14) con el número de pedido. *(`test_crear_pedido_valido_descuenta_stock`)*
  - CA2: el mensaje incluye cliente, cada línea con cantidad y subtotal, y el total en formato COP (`$150.000`). *(`test_mensaje_whatsapp_incluye_cliente_lineas_y_total`)*
  - CA3: el texto fijo del mensaje no lleva emojis ni otros caracteres de 4 bytes en UTF-8, porque la redirección de `wa.me` a `api.whatsapp.com` los convierte en "�" (el 🐠 del encabezado llegaba así). El encabezado queda `*Nuevo pedido #<id>*`. *(`test_mensaje_whatsapp_sin_caracteres_de_4_bytes`)*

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
  - CA10: `/admin` tiene una sección de categorías para crear, renombrar y eliminar (con confirmación), y la tienda muestra en sus chips las categorías de la BD. ~~Las 5 categorías base conservan su icono actual; las demás (sembradas o creadas desde `/admin`) usan un icono por defecto (🐟).~~ Los chips muestran solo el nombre, sin iconos *(modificado por RF-16 CA3)*. *(`test_interfaz_categorias`; en el navegador: crear, duplicado → 409, renombrar, eliminar vacía, eliminar con productos → 409 también con solo inactivos, y chips con 🐟 en las categorías nuevas; desde RF-16 CA3 los chips no llevan iconos)*

- [x] **RF-12 · Foto de producto subida desde /admin, convertida a WebP** *(tests en `tests/test_fotos.py`)*
  - CA1: `POST /api/productos/{id}/imagen` (admin, `multipart/form-data`, campo `archivo`) con un JPG, PNG o WebP (o AVIF, desde RF-17) válido → 200 con el producto. Su `imagen_url` queda como `/media/productos/<nombre>.webp`, y el archivo existe en `MEDIA_DIR` y Pillow lo abre como WebP. *(`test_subir_jpg_lo_guarda_como_webp_y_lo_vincula`, `test_acepta_png_y_webp`)*
  - CA2: si el lado mayor supera 1200 px, la imagen se reduce a 1200 px en ese lado sin cambiar la proporción; las imágenes más pequeñas no se agrandan. *(`test_subir_jpg_lo_guarda_como_webp_y_lo_vincula`, `test_reduce_fotos_verticales_y_no_agranda_las_pequenas`)*
  - CA3: se respeta la orientación EXIF (una foto vertical de celular no queda girada) y el WebP guardado no conserva metadatos EXIF, como el GPS. *(`test_respeta_la_orientacion_exif_y_quita_los_metadatos`)*
  - CA4: un PNG con transparencia la conserva en el WebP. *(`test_png_transparente_conserva_la_transparencia`)*
  - CA5: un archivo que no es una imagen (aunque se llame `.jpg`) o tiene otro formato (GIF, BMP, HEIC…; AVIF se admite desde RF-17) → 422 y no se guarda nada. El formato se detecta con Pillow, no con la extensión ni con el `Content-Type`. *(`test_archivo_que_no_es_imagen_da_422_y_no_guarda_nada`, `test_formatos_no_admitidos_dan_422_aunque_digan_ser_jpg`)*
  - CA6: un archivo de más de 8 MB → 413, y una imagen de más de ~40 MP (bomba de descompresión) → 422. *(`test_archivo_de_mas_de_8_mb_da_413`, `test_imagen_de_demasiados_pixeles_da_422`)*
  - CA7: el servidor genera el nombre del archivo (`<id>-<aleatorio>.webp`) e ignora el nombre que envía el cliente. Al reemplazar la foto, se borra la anterior solo si estaba en `MEDIA_DIR`; las URL externas o los placeholder no se tocan. *(`test_el_servidor_genera_el_nombre_y_borra_la_foto_anterior`, `test_no_borra_archivos_fuera_de_la_carpeta_de_fotos`, `test_reemplazar_un_placeholder_no_falla`)*
  - CA8: producto inexistente → 404. Con `ADMIN_TOKEN` definido, sin token válido → 401. *(`test_subir_foto_a_producto_inexistente_da_404`, `test_subir_foto_exige_token_si_esta_configurado`)*
  - CA9: en `/admin`, el formulario de creación y cada fila del inventario tienen un selector de foto (`accept="image/jpeg,image/png,image/webp"`, más `image/avif` desde RF-17, sin `capture`, para poder elegir entre la cámara y la galería en el celular). Al crear, primero se crea el producto y después se sube la foto. Si la subida falla, el producto queda con su placeholder y un toast muestra el error. *(`test_interfaz_admin_para_fotos`; en el navegador: foto de celular de 3000×2000 con EXIF de giro y GPS subida desde una fila → WebP de 800×1200 sin EXIF; un texto renombrado a `.jpg` → toast "El archivo no es una imagen válida" sin guardar nada; producto creado con un PNG transparente → WebP RGBA; formulario revisado con 390 px de ancho)*
  - CA10: `GET /media/productos/<archivo>.webp` sirve la imagen, y la tienda la muestra en la tarjeta, el carrito y el detalle. *(`test_subir_jpg_lo_guarda_como_webp_y_lo_vincula`; en el navegador: la foto aparece en el inventario, la tarjeta y el detalle)*

- [x] **RF-13 · Vista de detalle de producto con URL compartible** *(tests en `tests/test_detalle.py`)*
  - CA1: `GET /api/productos/{id}` (público) → 200 con el producto si está activo; si no existe o está inactivo → 404. *(`test_obtener_producto_activo`, `test_obtener_producto_inexistente_o_inactivo_da_404`)*
  - CA2: `GET /producto/{id}` → 200 con el HTML de la tienda y estas etiquetas en el `<head>`, generadas en el servidor y escapadas: `<title>` y `og:title` (nombre), `og:description` (descripción y precio en COP), `og:image` (URL absoluta de la foto; se omite si el producto no tiene foto propia, *modificado por RF-16 CA7*) y `og:url`. Sirven para que WhatsApp e Instagram muestren la vista previa sin ejecutar JS. *(`test_pagina_de_producto_con_etiquetas_open_graph`, `test_og_image_absoluta_para_fotos_subidas_y_url_publica`)*
  - CA3: `GET /producto/{id}` de un producto inexistente o inactivo → 404 con una página que enlaza a la tienda. *(`test_pagina_de_producto_inexistente_o_inactivo_da_404_con_enlace_a_la_tienda`; en el navegador: tras eliminar el producto, su enlace muestra "Este producto ya no está disponible")*
  - CA4: al abrir `/producto/{id}`, la tienda muestra el detalle (foto grande, nombre, categoría, descripción, precio, stock o "Agotado") con "Agregar", que respeta el stock igual que en RF-9 CA2. El carrito es el mismo de la tienda. *(`test_interfaz_de_detalle_en_la_tienda`; en el navegador: con stock 3, el cuarto "Agregar" avisa "Solo hay 3 unidades…", y al abrir el enlace directo en 390 px el carrito conserva sus 3 unidades)*
  - CA5: al pulsar una tarjeta del catálogo se abre el detalle y la URL cambia a `/producto/{id}` (`history.pushState`). "Atrás" o cerrar el detalle vuelve a `/` sin recargar. *(`test_interfaz_de_detalle_en_la_tienda`; en el navegador: tarjeta → `/producto/9`; "Atrás", "Adelante", Escape y la X abren o cierran el detalle sin recargar la página)*
  - CA6: el botón "Compartir" usa `navigator.share` si el navegador lo tiene (celular) y, si no, copia la URL al portapapeles y muestra un toast. Además hay un enlace ~~"Enviar por WhatsApp" (`wa.me/?text=<url>`)~~ "Preguntar por WhatsApp" que abre el chat de la tienda: `https://wa.me/<numero>?text=<nombre, precio y url>` *(modificado por RF-14 CA7)*. *(`test_interfaz_de_detalle_en_la_tienda`; en el navegador, sin `navigator.share`: toast "Enlace del producto copiado", y el enlace era `wa.me/?text=` con el nombre, el precio y la URL; desde RF-14, ver su CA7)*
  - CA7: el texto que viene de la BD se escapa, tanto en las etiquetas OG del servidor como en el `innerHTML` del cliente. *(`test_texto_de_la_bd_se_escapa_en_la_pagina_y_en_el_cliente`)*

- [x] **RF-14 · Número de WhatsApp de la tienda configurable desde /admin** — tabla clave-valor `configuracion` (clave `whatsapp_numero`) *(tests en `tests/test_configuracion.py`)*
  - CA1: `GET /api/configuracion` (público) → 200 con `{"whatsapp_numero": "<dígitos>"}`. *(`test_configuracion_publica_parte_de_whatsapp_number`)*
  - CA2: si la clave no existe, el arranque la crea con `WHATSAPP_NUMBER` (solo dígitos); si la variable no está definida, el valor queda vacío. *(`test_configuracion_publica_parte_de_whatsapp_number`, `test_sin_whatsapp_number_el_numero_queda_vacio`)*
  - CA3: un nuevo arranque no pisa el valor guardado, aunque `WHATSAPP_NUMBER` haya cambiado. *(`test_reiniciar_no_pisa_el_numero_guardado`)*
  - CA4: `PATCH /api/configuracion` (admin) con `{"whatsapp_numero": "+57 300 000 0000"}` → 200 y se guarda normalizado (`573000000000`: sin `+`, espacios ni guiones); vacío, con letras o fuera de 7–15 dígitos → 422 sin cambiar nada. *(`test_editar_numero_lo_normaliza`, `test_numero_invalido_da_422_sin_cambiar_nada`)*
  - CA5: con `ADMIN_TOKEN` definido, `PATCH` sin token válido → 401; `GET` sigue público. *(`test_editar_configuracion_exige_token_si_esta_configurado`)*
  - CA6: tras cambiarlo, el siguiente `POST /api/pedidos` devuelve `whatsapp_url` = `https://wa.me/<nuevo>?text=…` sin reiniciar. *(`test_pedido_usa_el_numero_recien_guardado`; en el navegador: tras guardar un número ficticio en `/admin`, finalizar el carrito abre WhatsApp con `phone=<ese número>`)*
  - CA7: el enlace de WhatsApp del detalle de producto usa el número de `/api/configuracion`: `https://wa.me/<numero>?text=<nombre, precio y url>`; sin número configurado, cae a `https://wa.me/?text=…`. *(`test_interfaz_de_whatsapp_en_tienda_y_admin`, `test_interfaz_de_detalle_en_la_tienda`; en el navegador: "Preguntar por WhatsApp" en `/producto/1` apunta a `https://wa.me/<número guardado>?text=Hola, me interesa: …` con el nombre, el precio y la URL)*
  - CA8: `/admin` tiene una sección "Configuración" que muestra el número actual y permite guardarlo; un error 422/401 se muestra en un toast. *(`test_interfaz_de_whatsapp_en_tienda_y_admin`; en el navegador: muestra el valor inicial de `WHATSAPP_NUMBER`; sin token → 401; "123" → toast "Número de WhatsApp inválido: usa entre 7 y 15 dígitos"; con letras lo frena el propio formulario; "+57 301 555-1234" se guarda como `573015551234`)*
  - CA9: la migración `0004` crea `configuracion` (`clave` PK, `valor` texto) sin tocar los datos existentes. *(`test_migracion_0004_crea_configuracion_sin_tocar_datos`, `test_migraciones_coinciden_con_los_modelos`)*

- [x] **RF-15 · Rediseño visual de tienda y administración** — estética de comercio especializado, clara y sobria *(tests en `tests/test_diseno.py`)*
  - CA1: `/` y `/admin` enlazan `static/css/tokens.css` y `static/css/app.css`, ambos responden 200, y las páginas no tienen `<style>` embebidos. *(`test_paginas_enlazan_las_hojas_de_estilo`, `test_hoja_inexistente_da_404`)*
  - CA2: se aplican la paleta (fondo `#F8FAFC`, superficies `#FFFFFF` con borde `#E2E8F0`, texto `#0F172A` y `#475569`, disponible `#0F766E`, agotado/eliminar `#B91C1C`), un único color de acento (`#0369A1`, hover `#075985`) y las fuentes Plus Jakarta Sans e Inter, sin degradados ni brillos; precios, cantidades y totales usan `tabular-nums`. ~~Los emojis quedan solo en los chips de categoría (RF-11 CA10);~~ No queda ningún emoji en la interfaz, tampoco en los chips *(modificado por RF-16 CA3)*; se quitan los decorativos (logo, carrito vacío y 404). *(`test_paleta_tipografia_y_cifras_tabulares`, `test_sin_emojis_decorativos_ni_colores_del_tema_anterior`)*
  - CA3: la tienda tiene un header de una sola fila, una barra de categorías y el grid de productos sin hero, con 4 columnas en escritorio, 2 en tablet y móvil, e imágenes ~~4:3 (`object-fit: cover`)~~ 1:1 con `object-fit: contain` *(modificado por RF-16 CA1)*. *(`test_tienda_sin_hero_con_grid_y_fotos_cuadradas`; en el navegador: 4 columnas en escritorio; a 390 px, 2 columnas, fotos ~~4:3~~ 1:1 *(desde RF-16 CA1)*, header de 64 px y sin desbordamiento horizontal)*
  - CA4: el carrito lateral tiene los controles `-`/`+` alineados y el detalle sigue funcionando como en RF-13. *(`test_tienda_sin_hero_con_grid_y_fotos_cuadradas`, `test_interfaz_de_detalle_en_la_tienda`; en el navegador: carrito con −/+, cierre con X, fondo y Escape; detalle con Atrás, Adelante, X y Escape; pedido con error y pedido correcto)*
  - CA5: `/admin` se organiza en pestañas (Inventario, Nuevo producto, Categorías, Configuración), con el encabezado de la tabla fijo y las acciones alineadas a la derecha. *(`test_admin_organizado_en_pestanas`; en el navegador: pestañas con clic y flechas, encabezado fijo al desplazar la tabla, guardar fila, subir foto, eliminar y reactivar, CRUD de categorías y número de WhatsApp)*
  - CA6: la página 404 de producto (`app/main.py`) usa el mismo sistema visual. *(`test_pagina_de_producto_no_disponible_usa_el_sistema_visual`)*
  - CA7: sin regresiones: la suite está en verde y los flujos se recorren en el navegador en escritorio y a 390 px. *(`uv run pytest`; recorrido en el navegador de Orca con BD temporal y `ADMIN_TOKEN`, en escritorio y a 390 px)*

- [x] **RF-16 · Catálogo y tarjetas de producto más limpios, y marca Acuaviver** *(tests en `tests/test_diseno.py`)*
  - CA1: la imagen de la tarjeta y del detalle va en un contenedor 1:1 con `object-fit: contain`, padding interno y fondo neutro: las fotos no se recortan. *(`test_rf16_fotos_cuadradas_sin_recorte_sobre_fondo_neutro`, `test_tienda_sin_hero_con_grid_y_fotos_cuadradas`; en el navegador: una foto 2:1 subida desde la API se ve completa en la tarjeta y el detalle)*
  - CA2: un producto sin foto propia (URL de `placehold.co` guardada en la BD) o cuya imagen no carga muestra un placeholder neutro dibujado en código (icono de línea sobre el fondo neutro), sin bloque de color ni nombre repetido, en la tarjeta, el detalle y el carrito de la tienda y en las miniaturas del inventario de `/admin`. La lógica (`esPlaceholder`, `htmlFoto`, `htmlSinFoto` y el listener de error) vive una sola vez en `static/js/comun.js`. Una URL es de placehold.co si su host es `placehold.co` o un subdominio, sin importar la ruta, la query, la extensión ni las mayúsculas. *(`test_rf16_placeholder_neutro_para_productos_sin_foto`, `test_rf16_inventario_de_admin_usa_el_placeholder`, `test_rf16_los_productos_sembrados_usan_placehold_co`, `test_es_placeholder_compara_el_host`; en el navegador: los productos sembrados y uno con `imagen_url` rota muestran el placeholder en la tarjeta y el carrito; `esPlaceholder` evaluado en la página acepta la URL de la semilla, mayúsculas, `http`, `//placehold.co`, `www.` y URL sin extensión, y rechaza `/media/…`, `example.com/placehold.co/…` y `notplacehold.co`; en `/admin` con `ADMIN_TOKEN`, en escritorio y a 390 px, ninguna miniatura de placehold.co, y subir una foto desde una fila con placeholder la reemplaza)*
  - CA3: los chips de categoría muestran solo el nombre, sin emojis; `tienda.js` ya no tiene `ICONOS` ni `ICONO_POR_DEFECTO`. Modifica RF-11 CA10 y RF-15 CA2. *(`test_sin_emojis_decorativos_ni_colores_del_tema_anterior`, `test_interfaz_categorias`)*
  - CA4: en la tarjeta, el precio (20 px) es el texto principal; el stock va a 13 px con un punto de color ("● 5 disponibles"); la descripción se ve en 2 líneas también a 390 px; el botón "Agregar" ocupa todo el ancho con estilo de contorno, para no competir con el precio. *(`test_rf16_jerarquia_de_la_tarjeta`; en el navegador, medido en un iframe de 390 px del mismo origen: 2 columnas, precio de 20 px, stock de 13 px, descripción en 2 líneas y sin desbordamiento horizontal)*
  - CA5: la marca visible es "Acuaviver" (encabezado, `<title>`, metadatos Open Graph, página 404 y administración); no queda "Arrecife" en la interfaz. *(`test_rf16_marca_acuaviver`, `test_pagina_de_producto_con_etiquetas_open_graph`)*
  - CA6: sin regresiones: la suite está en verde y el catálogo, el detalle y el cierre por WhatsApp funcionan en escritorio y a 390 px. *(`uv run pytest`; en el navegador: tarjeta → `/producto/8` con título "… · Acuaviver"; a 390 px, Escape lo cierra y vuelve a `/`; el pedido con 3 productos queda registrado y abre WhatsApp con el mensaje)*
  - CA7: `GET /producto/{id}` omite `og:image` cuando el producto no tiene foto propia (`imagen_url` vacía o de placehold.co), y `twitter:card` pasa a `summary`; con foto propia, `og:image` sigue siendo su URL absoluta. Modifica RF-13 CA2. *(`test_pagina_de_producto_con_etiquetas_open_graph`, `test_og_image_absoluta_para_fotos_subidas_y_url_publica`, `test_og_image_con_foto_externa_y_sin_ella_con_cualquier_url_de_placehold_co`; en el navegador: `/producto/1` sin `og:image` y con `summary`; `/producto/8` con foto subida, con `og:image` absoluta y `summary_large_image`)*

- [x] **RF-17 · Fotos en AVIF desde /admin** — AVIF entra como un formato más, con las mismas reglas que JPG, PNG y WebP *(tests en `tests/test_fotos.py`)*
  - CA1: `POST /api/productos/{id}/imagen` con un AVIF válido → 200; se guarda como WebP en `MEDIA_DIR` con las mismas reglas (lado mayor ≤ 1200 px sin agrandar, calidad 80). *(`test_rf17_subir_avif_lo_guarda_como_webp_reducido`, `test_rf17_avif_pequeno_no_se_agranda`; en el navegador: un AVIF de 1600×900 subido desde una fila de `/admin` queda como WebP de 1200×675 con el toast "Foto … actualizada")*
  - CA2: un AVIF con transparencia la conserva en el WebP, y el WebP guardado no conserva metadatos EXIF; la orientación EXIF se aplica igual que en JPG. *(`test_rf17_avif_con_orientacion_exif_y_transparencia`)*
  - CA3: el formato se sigue detectando por el contenido: un AVIF renombrado a `.jpg` se acepta; GIF, BMP y HEIC siguen dando 422, con el mensaje "Formato no admitido: usa una imagen JPG, PNG, WebP o AVIF". *(`test_rf17_avif_se_detecta_por_contenido_aunque_diga_ser_jpg`, `test_rf17_formatos_no_admitidos_siguen_dando_422_con_el_mensaje_nuevo`)*
  - CA4: siguen valiendo los límites: más de 8 MB → 413 y más de ~40 MP → 422, también con AVIF. *(`test_rf17_avif_de_demasiados_pixeles_da_422`; el 413 se comprueba por tamaño antes de decodificar, sea cual sea el formato: `test_archivo_de_mas_de_8_mb_da_413`)*
  - CA5: en `/admin`, los selectores de foto del formulario y de cada fila aceptan `image/avif`, y la ayuda dice "JPG, PNG, WebP o AVIF". Modifica RF-12 CA1, CA5 y CA9. *(`test_interfaz_admin_para_fotos`; en el navegador: ambos selectores con `image/avif` y la ayuda con "JPG, PNG, WebP o AVIF")*

## Pendientes

_Ninguno por ahora._

## Descartados

_Ninguno por ahora._
