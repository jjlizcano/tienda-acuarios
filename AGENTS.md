# AGENTS.md · tienda-acuarios

Guía para los agentes de IA (Claude Code, Codex, OpenCode, GitHub Copilot u otros) que trabajan en este repositorio.

## Proyecto

- **Qué es:** MVP de una tienda de acuariofilia. Catálogo, carrito y pedidos que se guardan en la BD y luego se envían por WhatsApp (`wa.me`).
- **Stack:** Python 3.13 + uv, FastAPI, SQLAlchemy sobre SQLite y frontend estático (HTML + Tailwind v4 por CDN + JS vanilla) servido por la propia API.
- **Idioma:** textos para usuarios y nombres en el código en español. Mantén el que ya existe.

## Reglas obligatorias

Estas reglas no son sugerencias. Si una tarea parece exigir romper alguna, detente y pregunta.

### Dependencias

- **Usa siempre `uv`.** Nunca `pip install`, `python -m pip`, `poetry` ni `conda`, y nunca instales nada en el Python global.
- **Añade dependencias con `uv add <pkg>`** (dev/tests: `uv add --dev <pkg>`) y quítalas con `uv remove <pkg>`. No edites a mano las listas de dependencias de `pyproject.toml`.
- **Ejecuta todo con `uv run <cmd>`.** No actives el `.venv` ni llames a `python` o `pytest` directamente.
- **`uv.lock` se commitea siempre;** `.venv/` nunca.
- **No cambies la versión de Python** (`.python-version`) sin que te lo pidan.

### Estructura de carpetas

- **El código de la app vive en `app/`.** Los tests viven en `tests/`. Las migraciones de Alembic, en `alembic/versions/`.
- **No crees carpetas de primer nivel nuevas** (`src/`, `lib/`, `utils/`…) sin que te lo pidan. Si algo no encaja en la estructura, pregunta.
- **Monolito: el frontend es estático en `static/`, sin paso de build.**
- **Las fotos subidas desde `/admin` viven en `media/`** (o en `MEDIA_DIR`): son datos, no código, y nunca se commitean.

### Secretos y `.env`

- **Nunca leas, muestres ni commitees `.env`.** `.env`, las bases de datos locales y los entornos virtuales deben estar en `.gitignore`.
- **Toda variable de entorno nueva** se documenta en el mismo cambio, en `.env.example` (con un **valor ficticio**) y en la sección "Variables de entorno" de abajo.
- **Ningún dato real en archivos versionados,** tampoco en `.env.example`, los tests ni los seeds: nada de teléfonos, correos, tokens, claves ni URLs internas. Usa placeholders como `cambia_esto`.
- **Si encuentras un secreto ya versionado,** avisa. No lo "arregles" en silencio: el historial de Git lo sigue conteniendo.

### Requerimientos

- **El repo mantiene `docs/REQUERIMIENTOS.md`** con los requerimientos implementados (`[x]`) y los pendientes (`[ ]`).
- **Antes de escribir código** para una funcionalidad nueva, regístrala como `[ ]` con un ID (`RF-<n>`) y sus criterios de aceptación verificables (comprobables con un test o un paso concreto). Si el requerimiento no está o es ambiguo, propón el texto y espera la aprobación.
- **No todo cambio es un RF nuevo:**
  - **Funcionalidad nueva:** RF nuevo.
  - **Ajuste a algo que ya existe** (texto, diseño, comportamiento): añade o corrige criterios en el RF existente y tacha (`~~…~~`) lo reemplazado. Si añades o corriges un criterio en un RF marcado `[x]`, el encabezado del RF baja temporalmente a `[ ]` y ese criterio lleva `(pendiente)`. Cuando tenga test o verificación y la suite esté en verde, quita `(pendiente)`; el RF vuelve a `[x]` cuando no quede ninguno. También se propone antes de escribir código.
  - **Error** (no se cumple lo que un RF ya dice): el requerimiento no cambia; arréglalo y añade un test.
  - **Errata que no afecta a ningún criterio:** no se toca `docs/REQUERIMIENTOS.md`.
- **Marca `[x]` solo cuando** todos sus criterios tienen test o verificación y la suite está en verde, en el mismo PR que lo implementa.
- **No borres requerimientos.** Si uno se descarta o se reemplaza, márcalo como `~~descartado~~` con el motivo.

### Tests antes de cada commit

- **Ejecuta `uv run pytest` antes de cada commit.** Si falla, **no hagas commit**: arregla el código o informa del fallo con su salida.
- **Todo cambio de comportamiento trae tests** del caso feliz y del caso de error principal.
- **Los tests nunca usan la BD ni los servicios reales.** `tests/conftest.py` apunta `DATABASE_URL` a un SQLite temporal **antes de importar la app** (porque `app/config.py` lee las variables al importarse). La fixture `client` borra las tablas (también `alembic_version`) y deja que el `lifespan` aplique las migraciones y siembre, así que cada test parte del catálogo inicial. Los tests nunca tocan `acuarios.db`.
- **No borres, saltes (`skip`) ni debilites tests** para que la suite pase.

### Git y flujo de trabajo

- **Nunca hagas commit en `main`.** Cada tarea vive en su propia rama (y, si trabajas en paralelo, en su propio worktree de Orca). Los PR van hacia `main`.
- **No uses `git stash` a secas.** El stash es compartido entre todos los worktrees del repo. Para apartar trabajo, haz un commit `wip:` en la rama.
- **Haz commit, push y PR solo cuando te lo pidan. Nunca fusiones un PR:** el merge lo hace una persona tras la revisión.
- **Mensajes de commit** con prefijo convencional: `feat:`, `fix:`, `chore:`, `docs:`, `test:`, `refactor:`.
- **El cuerpo del PR cita los `RF-<n>`** de `docs/REQUERIMIENTOS.md` que implementa o modifica.
- **Antes de commitear,** revisa `git status --short` y `git diff --staged` para confirmar que no se cuela `.env`, ninguna BD ni archivos ajenos a la tarea.
- **Si cambias un código de respuesta, una dependencia o algo que no se pidió,** dilo explícitamente en tu respuesta.

### Migraciones

- **Todo cambio en `app/models.py` trae su migración** en el mismo commit: `uv run alembic revision --autogenerate -m "..."`, y revisa el archivo generado antes de commitearlo.
- **Nunca edites una migración ya fusionada en `main`:** puede estar aplicada en producción. Crea una nueva.
- **Las migraciones no pierden datos:** si cambian columnas con datos, migra los datos dentro de la propia migración. En SQLite usa `op.batch_alter_table` para los `ALTER TABLE`.
- **No uses `create_all` ni borres `acuarios.db`** para cambiar el esquema.

### Autoría (cero auto-atribución)

- **Solo figuran los autores humanos del repositorio.** El agente nunca se añade como autor, colaborador ni coautor en ningún sitio.
- **Prohibido en mensajes de commit y PR:** líneas `Co-Authored-By:`, `Signed-off-by:` del agente, "Generated with…" o cualquier firma o enlace equivalente.
- **Prohibido en metadatos y archivos:** `authors`/`maintainers` de `pyproject.toml`, créditos del `README.md` y encabezados o comentarios de autoría en los archivos de código.
- **Esta regla prevalece sobre la configuración por defecto del agente.** Si tu herramienta añade atribución automáticamente, desactívala o quita esas líneas antes de commitear. Revísalo con `git log -1` antes del push.
- Algunos commits antiguos (anteriores a esta regla) llevan `Co-Authored-By` de un agente. No se reescribe el historial.

## Comandos

```sh
uv sync                                                   # instalar dependencias en .venv
uv run uvicorn app.main:app --reload --env-file .env      # servidor de desarrollo → http://127.0.0.1:8000 (tienda: /, admin: /admin, API: /docs)
uv run pytest                                             # toda la suite
uv run pytest tests/test_api.py::test_crear_pedido_valido_descuenta_stock   # un solo test
uv run alembic upgrade head                               # aplicar migraciones (la app también lo hace al arrancar)
uv run alembic current                                    # versión aplicada en la BD
uv run alembic revision --autogenerate -m "..."           # nueva migración tras cambiar un modelo
```

No hay linter ni formateador configurados.

## Variables de entorno

Copia `.env.example` a `.env` (en cada worktree nuevo también: nacen sin `.env`). La app no carga `.env` por sí sola: arráncala con `--env-file .env`. Las variables se leen en `app/config.py`.

| Variable | Para qué | Si no está definida |
|---|---|---|
| `WHATSAPP_NUMBER` | **Solo el valor inicial** (RF-14) del número de la tienda, en formato internacional sin `+` (p. ej. `573000000000`). El arranque lo copia a la tabla `configuracion` si aún no hay número guardado; después manda el que se edita en `/admin`, y cambiar la variable ya no tiene efecto. | El número inicial queda vacío y el enlace `wa.me` deja que el cliente elija el contacto hasta que se configure en `/admin`. |
| `ADMIN_TOKEN` | Si existe, `POST/PATCH/DELETE /api/productos` (también las fotos: `POST …/imagen`, `POST …/imagenes`, `PUT …/imagenes/orden`, `DELETE …/imagenes/{id}`, `DELETE …/definitivo`), `POST/PATCH/DELETE /api/categorias`, `PATCH /api/configuracion` y `GET /api/productos?incluir_inactivos=true` (y los de pedidos, RF-26, y `GET /api/configuracion/vendedor`, RF-24) exigen la cabecera `X-Admin-Token` (la página `/admin` tiene un campo para ella). | **Los endpoints de admin quedan abiertos**, salvo los de datos personales: `GET /api/pedidos`, `GET /api/pedidos/{id}`, `PATCH /api/pedidos/{id}` (RF-26) y `GET /api/configuracion/vendedor` (RF-24) responden 403, igual que un `PATCH /api/configuracion` que traiga algún campo `vendedor_*` (el resto de la configuración se sigue guardando). |
| `DATABASE_URL` | URL de la base de datos. | `sqlite:///<repo>/acuarios.db` |
| `MEDIA_DIR` | Carpeta de las fotos subidas desde `/admin` (RF-12), servida en `/media`. Una ruta relativa se toma desde la raíz del repo. En producción (Docker) es `/app/data/media`, dentro del volumen `./data`. | `<repo>/media` (ignorada en `.gitignore`) |
| `URL_PUBLICA` | Base absoluta de la tienda (p. ej. `https://tienda.example.com`) para `og:image` y `og:url` de `/producto/{id}` (RF-13), para las URL de `/robots.txt` y `/sitemap.xml` (RF-23) y para las URL canónicas, el `og:url` de la portada y el JSON-LD (RF-28). En producción conviene definirla. | Se usa la URL de la petición; detrás de un proxy hace falta que uvicorn acepte sus cabeceras (`--proxy-headers` y `FORWARDED_ALLOW_IPS`), o las URL salen con `http://`. |
| `FORWARDED_ALLOW_IPS` | La lee **uvicorn**, no `app/config.py`: IP o redes CIDR, separadas por comas, de los proxies de los que se acepta `X-Forwarded-For` (RF-27). Detrás de un proxy en otro contenedor, la red de Docker (p. ej. `172.18.0.0/16`); un nombre de servicio no sirve. | `127.0.0.1,::1`. Con un proxy sin declarar, **los límites por IP se desactivan** (queda un aviso en el registro) para no bloquear a todos a la vez. |

## Arquitectura

- **Paquete `app/`,** importado como `app.main:app` desde la raíz. El proyecto no es instalable (`[tool.uv] package = false`, sin build-system): no hay `src/` ni console script.
- **Arranque** (`lifespan` en `app/main.py`): `migrar_bd()` (`app/migraciones.py`, equivale a `alembic upgrade head`) y `sembrar_productos`, que siembra los 8 productos de `app/seed.py` **solo si la tabla `productos` está vacía**, y `sembrar_configuracion`, que crea los ajustes que falten (RF-14) sin pisar los guardados.
- **Migraciones** (Alembic, `alembic/`): `alembic/env.py` usa el `engine` de `app/database.py`, así que migra la BD de `DATABASE_URL`, con `render_as_batch=True` para SQLite. La migración `0001` es idempotente: en BD creadas antes de Alembic con `create_all` (sin `alembic_version`) no recrea las tablas y solo registra la versión. En SQLite, `env.py` **desactiva las FK mientras migra** (el modo batch recrea tablas, y un `DROP TABLE productos` fallaría porque `pedido_items` la referencia), ejecuta `PRAGMA foreign_key_check` antes de terminar y las vuelve a activar. Al recrear una tabla en modo batch, pasa su definición completa en `copy_from` (ver `0003`) para no perder las CHECK. `tests/test_migraciones.py` comprueba que las migraciones coinciden con los modelos.
- **Dinero** en enteros COP en todas partes (sin decimales). `PedidoItem` guarda una copia de `nombre` y `precio_unitario` en el momento de la compra.
- **Búsqueda** (`GET /api/productos?q=`): usa la función SQLite propia `normalizar` (minúsculas, sin tildes), registrada en cada conexión en `app/database.py`. Es específica de SQLite: cambiar de motor exige reemplazarla.
- **Borrado lógico de productos** (RF-10): `DELETE /api/productos/{id}` pone `activo = false` sin borrar la fila. El catálogo público filtra `Producto.activo`; el admin pide `?incluir_inactivos=true` y reactiva con `PATCH {"activo": true}`. Un pedido con un producto inactivo da 400. El nombre de un producto inactivo sigue ocupado (crear otro igual da 409): se reactiva en lugar de recrearlo.
- **Eliminación definitiva** (RF-20): `DELETE /api/productos/{id}/definitivo` borra la fila, sus `producto_imagenes` (cascada) y, tras el commit, sus archivos de `MEDIA_DIR` que no use otro producto. Da 409 si el producto está activo o si tiene líneas en `pedido_items`: un producto vendido solo se puede desactivar. Los ids no se reutilizan: `Producto` lleva `sqlite_autoincrement=True` (migración `0006`). Autogenerate no detecta esa opción, y una migración que recree `productos` en modo batch debe volver a pasar `table_kwargs={"sqlite_autoincrement": True}`, o se pierde. En `/admin` el botón aparece solo en las filas inactivas y confirma en `#dialogo-eliminar`.
- **Creación de pedidos** (`POST /api/pedidos`): los precios salen siempre de la BD, nunca del cliente. Las líneas duplicadas se fusionan. El stock se descuenta con un `UPDATE … WHERE stock >= n` condicional; si alguna línea falla, se revierte toda la transacción con un 400 ("Stock insuficiente…"). Los IDs de producto desconocidos también dan 400, y los nombres de producto duplicados al crear/editar dan 409. La respuesta incluye `whatsapp_url`, que el servidor construye con el mensaje formateado (`url_whatsapp`).
- **Estados y caducidad de pedidos** (RF-26, `app/pedidos.py`): `pedidos.estado` es `pendiente` (todo pedido nuevo), `confirmado`, `entregado`, `cancelado`, `caducado` o `anterior` (los previos a la migración `0009`: no caducan ni mueven stock). Todo cambio es un `UPDATE … WHERE estado = <origen>` y **solo quien cambia la fila mueve el stock**, en la misma transacción: no cambies `estado` con `pedido.estado = …`. No hay proceso en segundo plano: `caducar_pendientes(db)` (12 h) se llama al principio de los endpoints del catálogo, de pedidos, de `POST /api/pedidos`, de `PATCH /api/productos/{id}` y de `GET /producto/{id}` (RF-28); hace su propio commit. Un endpoint nuevo que lea o fije stock debe llamarlo. En `/admin`, la pestaña «Pedidos» refresca el stock con `actualizarFila` para no borrar lo escrito en el inventario.
- **Categorías** (RF-11): tabla `categorias` (`id`, `nombre` único). `productos.categoria_id` es una FK sin `ON DELETE`, así que la BD también impide borrar una categoría con productos. `DELETE /api/categorias/{id}` da 409 si tiene productos, activos o inactivos. Los nombres son únicos sin distinguir mayúsculas ni tildes (`exigir_nombre_libre`). Las 11 categorías iniciales las siembra la migración `0003`, no `app/seed.py`. La API recibe `categoria_id` al crear o editar productos y devuelve `categoria_id` y `categoria` (el nombre); `?categoria=` filtra por nombre. En la tienda, los chips de categoría muestran solo el nombre, sin iconos (RF-16).
- **Fotos de productos** (RF-12): `POST /api/productos/{id}/imagen` (multipart, campo `archivo`) pasa por `convertir_a_webp` (`app/imagenes.py`, Pillow): solo JPG, PNG, WebP y AVIF (RF-17, con el soporte AVIF que trae Pillow) detectados por contenido, máx. 8 MB (413) y 40 MP (422), orientación EXIF aplicada, lado mayor ≤ 1200 px, WebP calidad 80 sin metadatos. Se guardan en `MEDIA_DIR/productos/<id>-<aleatorio>.webp` y `imagen_url` queda como `/media/productos/…` (no hubo migración: se reutiliza la columna). Al reemplazarla se borra la anterior solo si estaba en esa carpeta. `htmlFoto` (`static/js/comun.js`, compartido por la tienda y el inventario de `/admin`) pinta las fotos en contenedores 1:1 con `object-fit: contain`, y muestra un placeholder neutro en lugar de las URL de `placehold.co` (que la semilla guarda para los productos sin foto; `esPlaceholder` compara el host) o de una imagen que no carga (RF-16). En el servidor, la misma regla es `es_placeholder` (`app/seed.py`). En `/admin`, `api()` no fija `Content-Type` cuando el body es un `FormData`. Los tests apuntan `MEDIA_DIR` a un directorio temporal en `conftest.py`.
- **Galería de fotos** (RF-18): tabla `producto_imagenes` (`producto_id`, `url`, `orden`; migración `0005`, que copió como primera foto la `imagen_url` propia de cada producto). `Producto.imagenes` (relación `selectin`, `delete-orphan`) es la galería, y `productos.imagen_url` es **una copia desnormalizada de la primera foto** (o un placeholder sin fotos): el catálogo, el carrito y `og:image` solo leen `imagen_url`. Toda escritura pasa por `sincronizar_imagen_principal` (`app/main.py`), que compacta `orden` y recalcula `imagen_url`; no cambies `imagen_url` a mano. `POST /api/productos/{id}/imagen` e `imagen_url` en `POST`/`PATCH` reemplazan la foto principal (`poner_imagen_principal`; un placeholder la quita). `POST /api/productos/{id}/imagenes` (campo `archivos` repetido) añade fotos al final, máx. `MAX_FOTOS_PRODUCTO` = 10, validando todas antes de escribir ninguna; `DELETE /api/productos/{id}/imagenes/{imagen_id}` quita una. `PUT /api/productos/{id}/imagenes/orden` (RF-19, `{"imagen_ids": [...]}`) reordena: exige exactamente las fotos del producto, cada una una vez (si no, 422), y **ordena la propia lista `producto.imagenes`** antes de `sincronizar_imagen_principal`, porque esta reescribe `orden` según la posición en la lista (cambiar solo los campos `orden` no tendría efecto). Los archivos de `MEDIA_DIR` que dejan de usarse se borran después del commit (`borrar_fotos_huerfanas`). En `/admin`, las fotos están en el diálogo de edición del producto (RF-22), donde se ordenan arrastrando su asa o con "Mover antes/después" y el orden se guarda solo (`hacerOrdenable` en `admin.js`, Pointer Events, un `PUT` a la vez con `guardarOrdenes`; la fila solo repinta su miniatura con `actualizarMiniaturaFila`). La misma lista ordenable sirve para la vista previa de "Nuevo producto" (`fotosNuevas`, URL `blob:` que se liberan al cambiar la selección o vaciar el formulario), y las fotos se suben en ese orden; en la tienda, el detalle muestra flechas, indicador y `ArrowLeft`/`ArrowRight` con 2 o más fotos (`moverGaleria`, `fotoDetalleHTML`), el cambio es un desvanecimiento cruzado entre capas `.foto-capa` (`fundirFoto`, RF-18 CA6; sin transición con movimiento reducido), y `abrirDetalle` descarta las respuestas que llegan tarde (`peticionDetalle`). Las tarjetas escalan al pasar el ratón solo dentro de `@media (hover: hover)`.
- **Edición en `/admin`** (RF-22): "Editar" (menú ⋮) y la foto de la fila abren `#dialogo-fotos`, titulado "Editar <nombre>". `#form-editar` es HTML estático, **fuera de `#dialogo-fotos-contenido`** (lo único que repinta `renderDialogoFotos`) y se rellena solo al abrir (`abrirEdicion`). El `PATCH` lleva solo los campos que difieren de `valoresIniciales`, y nunca `imagen_url` (reemplazaría la foto principal). Desde el diálogo no se llama a `cargarTodo()` (borraría lo escrito en la tabla): `actualizarFila` y `aplicarFotos` cambian solo su fila, y tras eliminar una foto o ante un 422 al reordenar (RF-19 CA6) `recargarFotos` relee solo ese producto. Al guardar, el diálogo se cierra. Los errores van dentro del diálogo (`#error-edicion`), porque el toast queda detrás de la ventana modal. Cerrar con cambios pasa por `intentarCerrarEdicion`; Escape se frena en `keydown`, porque Chrome no deja cancelar dos `cancel` seguidos. El "Guardar" de la fila también envía solo lo modificado (`cambiosDeFila`): un stock intacto puede ser viejo y pisaría el devuelto por un pedido (RF-26). En las filas activas el nombre enlaza a `/producto/{id}` en otra pestaña (`htmlNombre`).
- **Detalle de producto** (RF-13): `GET /api/productos/{id}` es público y da 404 para inactivos. `GET /producto/{id}` devuelve `static/index.html` con `<title>`, descripción y etiquetas Open Graph del producto inyectadas en el servidor (escapadas con `html.escape`) para la vista previa en WhatsApp/Instagram; sin foto propia (`es_placeholder`) se omite `og:image` y `twitter:card` es `summary` (RF-16 CA7); inexistente o inactivo → página 404. `tienda.js` abre el detalle según la ruta, usa `history.pushState`/`popstate` y comparte con `navigator.share` o el portapapeles.
- **Favicon y datos para buscadores** (RF-28): `app/seo.py` tiene el enlace a `static/favicon.svg` (escrito también en `index.html` y `admin.html`), la URL canónica y `json_ld`. `/` y `/producto/{id}` salen de `plantilla_tienda` (`app/main.py`), que inyecta las etiquetas propias de cada página: no las escribas en `index.html`, porque se repetirían. El JSON-LD va siempre por `json_ld`, que escapa `<`, `>` y `&` (nunca `html.escape` dentro de un `<script>`), y solo lleva datos que la tienda guarda.
- **Buscadores** (RF-23): `GET /robots.txt` (texto) permite todo menos `/admin` y apunta al sitemap; no bloquees `/api/`, porque Google la necesita para pintar el catálogo. `GET /sitemap.xml` lista `/`, las páginas legales indexables y `/producto/{id}` de los productos activos. `/terminos` (`RUTAS_NOINDEX` en `app/legal.py`) lleva `noindex` en la página y en la cabecera y no va en el sitemap; no la bloquees en `robots.txt`, o no se podría leer el `noindex`. Ambos arman las URL con `url_absoluta`, así que en producción dependen de `URL_PUBLICA`.
- **Configuración de la tienda** (RF-14): tabla clave-valor `configuracion` (`clave` PK, `valor`), creada por la migración `0004` y sembrada en el arranque. Guarda `whatsapp_numero` (`CLAVE_WHATSAPP` en `app/seed.py`, el único que se siembra) y los datos del negocio (RF-24: las claves son los campos de `ConfiguracionOut` en `app/schemas.py`; sin fila se leen como `""`; `valor` admite 500 caracteres, migración `0007`). `GET /api/configuracion` es **público**: no guardes ahí nada que no deba verse. **Quién vende** (`vendedor_tipo`, `vendedor_nombre`, `vendedor_nit`; campos de `VendedorOut`) no va en `ConfiguracionOut`: solo sale por `GET /api/configuracion/vendedor` (token obligatorio) y en las páginas legales; la respuesta del `PATCH` es la pública. El NIT puede contener una cédula: no lo registres en logs ni lo pongas en otra página. Se valida en el endpoint (`validar_nit`, `app/nit.py`), no en Pydantic, cuyo 422 repite lo recibido. En `/admin`, los campos del vendedor siguen deshabilitados hasta poder leerlos, para no pisarlos. `PATCH` (admin) cambia solo los campos enviados, normaliza el número a dígitos (7–15) y exige `https://` en los enlaces. `url_whatsapp` de los pedidos y "Preguntar por WhatsApp" del detalle (`tienda.js`, vía `/api/configuracion`) leen el número de la BD en cada uso, así que un cambio desde `/admin` se aplica sin reiniciar.
- **Pie de página** (RF-24): `htmlPie`/`pintarPie` en `static/js/comun.js`. Una página nueva lo añade con la constante `PIE` de `app/legal.py` (un `<footer id="pie" class="pie">` con `<div id="pie-datos"></div>` y los enlaces legales; sin ese `div`, `pintarPie` falla) y `cargarPie()` (o `pintarPie` si ya pide la configuración, como `tienda.js`, que además lo repite al final del detalle). Los datos del negocio solo enlazan `https` y van escapados; los enlaces legales son fijos.
- **Páginas legales y autorización de datos** (RF-25): `app/legal.py` genera en el servidor `/cambios-devoluciones-garantia`, `/privacidad` y `/terminos` (sin Tailwind, con los datos del vendedor de `configuracion` escapados; lo vacío no se muestra). El NIT sale solo en `/terminos` y el nombre o razón social solo en `/terminos` y `/privacidad`; los textos cambian si el vendedor es una empresa. No escribas datos del negocio en esos textos ni afirmaciones legales sin contrastarlas con el texto oficial. Los enlaces legales del pie (`ENLACES_PIE`) están también escritos en `static/index.html` y no dependen de la configuración; `comun.js` solo rellena `#pie-datos`. `POST /api/pedidos` exige `autoriza_datos: true` (422 si no) y guarda `pedidos.autorizacion_en` y `autorizacion_version` (migración `0008`; `NULL` en los pedidos anteriores, que no se rellenan). **Si cambia la política o el texto de la casilla, sube `VERSION_PRIVACIDAD` y actualiza `VIGENCIA_PRIVACIDAD`.** No hay borrado automático de pedidos.
- **Límites contra abuso** (RF-27, `app/limites.py`): ventanas deslizantes en memoria (por proceso, se reinician con la app). `PEDIDOS` = 20 `POST /api/pedidos` cada 10 min por IP (dependencia `limitar_pedidos`); `TOKEN_FALLIDO` = 10 tokens incorrectos en 15 min, y entonces 429 aunque el token sea correcto (`comprobar_token`, desde `requiere_admin`). La IP es `request.client` (IPv6 por /64); `identificar_cliente` devuelve `None` (sin límite) si llega `X-Forwarded-For` desde una red privada que uvicorn no aplicó. `conftest.py` vacía los límites en cada test. Los ids que no caben en SQLite se convierten en 0 (tipo `IdBD`); las rutas nuevas con id deben usarlo. Los mínimos de texto se validan con `con_minimo` (mensaje en español), no con `Field(min_length=…)`.
- **Frontend** (`static/`, montado en `/static`; `/`, `/producto/{id}` y `/admin` devuelven los HTML): Tailwind v4 por CDN, sin build. El sistema visual (RF-15) vive en `static/css/tokens.css` (variables; declara el orden de capas) y `static/css/app.css` (componentes en `@layer components`, para que las utilidades de estado como `hidden` o `translate-x-full` sigan mandando). Usa las variables en lugar de colores sueltos; Tailwind se usa para la maquetación. `static/js/comun.js` (wrapper `api()` de fetch, formato COP, escape de HTML, toast) se carga antes que `tienda.js` o `admin.js` como script clásico, así que comparten globales. El carrito vive en `localStorage` y se resincroniza con precios y stock del catálogo en cada carga. Escapa con `escaparHTML` cualquier texto que venga de la BD antes de insertarlo con `innerHTML`.
