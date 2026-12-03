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

- **El código de la app vive en `app/`.** Los tests viven en `tests/`.
- **No crees carpetas de primer nivel nuevas** (`src/`, `lib/`, `utils/`…) sin que te lo pidan. Si algo no encaja en la estructura, pregunta.
- **Monolito: el frontend es estático en `static/`, sin paso de build.**

### Secretos y `.env`

- **Nunca leas, muestres ni commitees `.env`.** `.env`, las bases de datos locales y los entornos virtuales deben estar en `.gitignore`.
- **Toda variable de entorno nueva** se documenta en el mismo cambio, en `.env.example` (con un **valor ficticio**) y en la sección "Variables de entorno" de abajo.
- **Ningún dato real en archivos versionados,** tampoco en `.env.example`, los tests ni los seeds: nada de teléfonos, correos, tokens, claves ni URLs internas. Usa placeholders como `cambia_esto`.
- **Si encuentras un secreto ya versionado,** avisa. No lo "arregles" en silencio: el historial de Git lo sigue conteniendo.

### Requerimientos

- **El repo mantiene `docs/REQUERIMIENTOS.md`** con los requerimientos implementados (`[x]`) y los pendientes (`[ ]`).
- **Antes de escribir código** para una funcionalidad nueva, regístrala como `[ ]` con un ID (`RF-<n>`) y sus criterios de aceptación verificables (comprobables con un test o un paso concreto). Si el requerimiento no está o es ambiguo, propón el texto y espera la aprobación.
- **Marca `[x]` solo cuando** todos sus criterios tienen test o verificación y la suite está en verde, en el mismo PR que lo implementa.
- **No borres requerimientos.** Si uno se descarta o se reemplaza, márcalo como `~~descartado~~` con el motivo.

### Tests antes de cada commit

- **Ejecuta `uv run pytest` antes de cada commit.** Si falla, **no hagas commit**: arregla el código o informa del fallo con su salida.
- **Todo cambio de comportamiento trae tests** del caso feliz y del caso de error principal.
- **Los tests nunca usan la BD ni los servicios reales.** `tests/conftest.py` apunta `DATABASE_URL` a un SQLite temporal **antes de importar la app** (porque `app/config.py` lee las variables al importarse). La fixture `client` borra las tablas y deja que el `lifespan` las recree y siembre, así que cada test parte del catálogo inicial. Los tests nunca tocan `acuarios.db`.
- **No borres, saltes (`skip`) ni debilites tests** para que la suite pase.

### Git y flujo de trabajo

- **Nunca hagas commit en `main`.** Cada tarea vive en su propia rama (y, si trabajas en paralelo, en su propio worktree de Orca). Los PR van hacia `main`.
- **No uses `git stash` a secas.** El stash es compartido entre todos los worktrees del repo. Para apartar trabajo, haz un commit `wip:` en la rama.
- **Haz commit, push y PR solo cuando te lo pidan. Nunca fusiones un PR:** el merge lo hace una persona tras la revisión.
- **Mensajes de commit** con prefijo convencional: `feat:`, `fix:`, `chore:`, `docs:`, `test:`, `refactor:`.
- **El cuerpo del PR cita los `RF-<n>`** de `docs/REQUERIMIENTOS.md` que implementa o modifica.
- **Antes de commitear,** revisa `git status --short` y `git diff --staged` para confirmar que no se cuela `.env`, ninguna BD ni archivos ajenos a la tarea.
- **Si cambias un código de respuesta, una dependencia o algo que no se pidió,** dilo explícitamente en tu respuesta.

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
```

No hay linter ni formateador configurados.

## Variables de entorno

Copia `.env.example` a `.env` (en cada worktree nuevo también: nacen sin `.env`). La app no carga `.env` por sí sola: arráncala con `--env-file .env`. Las variables se leen en `app/config.py`.

| Variable | Para qué | Si no está definida |
|---|---|---|
| `WHATSAPP_NUMBER` | Número de la tienda en formato internacional sin `+` (p. ej. `573000000000`) para el enlace `wa.me`. | El enlace `wa.me` deja que el cliente elija el contacto. |
| `ADMIN_TOKEN` | Si existe, `POST/PATCH /api/productos` exigen la cabecera `X-Admin-Token` (la página `/admin` tiene un campo para ella). | **Los endpoints de admin quedan abiertos.** |
| `DATABASE_URL` | URL de la base de datos. | `sqlite:///<repo>/acuarios.db` |

## Arquitectura

- **Paquete `app/`,** importado como `app.main:app` desde la raíz. El proyecto no es instalable (`[tool.uv] package = false`, sin build-system): no hay `src/` ni console script.
- **Arranque** (`lifespan` en `app/main.py`): `Base.metadata.create_all` y `sembrar_productos`, que siembra los 8 productos de `app/seed.py` **solo si la tabla `productos` está vacía**. No hay migraciones: tras cambiar un modelo, borra `acuarios.db` (está en `.gitignore`) para que se recree.
- **Dinero** en enteros COP en todas partes (sin decimales). `PedidoItem` guarda una copia de `nombre` y `precio_unitario` en el momento de la compra.
- **Búsqueda** (`GET /api/productos?q=`): usa la función SQLite propia `normalizar` (minúsculas, sin tildes), registrada en cada conexión en `app/database.py`. Es específica de SQLite: cambiar de motor exige reemplazarla.
- **Creación de pedidos** (`POST /api/pedidos`): los precios salen siempre de la BD, nunca del cliente. Las líneas duplicadas se fusionan. El stock se descuenta con un `UPDATE … WHERE stock >= n` condicional; si alguna línea falla, se revierte toda la transacción con un 400 ("Stock insuficiente…"). Los IDs de producto desconocidos también dan 400, y los nombres de producto duplicados al crear/editar dan 409. La respuesta incluye `whatsapp_url`, que el servidor construye con el mensaje formateado (`url_whatsapp`).
- **Categorías:** lista fija (`CATEGORIAS` en `app/config.py`). Los esquemas Pydantic validan contra ella y el frontend la obtiene de `/api/categorias`.
- **Frontend** (`static/`, montado en `/static`; `/` y `/admin` devuelven los HTML): Tailwind v4 por CDN, sin build. `static/js/comun.js` (wrapper `api()` de fetch, formato COP, escape de HTML, toast) se carga antes que `tienda.js` o `admin.js` como script clásico, así que comparten globales. El carrito vive en `localStorage` y se resincroniza con precios y stock del catálogo en cada carga. Escapa con `escaparHTML` cualquier texto que venga de la BD antes de insertarlo con `innerHTML`.
