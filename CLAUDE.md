# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

MVP of an aquarium-supplies store (`tienda-acuarios`): a FastAPI + SQLite backend that also serves a static HTML/Tailwind/vanilla-JS frontend. Orders are saved in the DB and then handed off to WhatsApp (`wa.me`). The user-facing text and the code identifiers are in Spanish; keep it that way. Work happens on `mvp-tienda`, and PRs target `main`.

## Commands

Use **uv** only (Python 3.13, pinned in `.python-version`; `uv.lock` is committed). Add dependencies with `uv add <pkg>` (dev tools: `uv add --dev <pkg>`).

```sh
uv sync                                   # install deps into .venv
uv run uvicorn app.main:app --reload      # dev server → http://127.0.0.1:8000  (store: /, admin: /admin, API docs: /docs)
```

Tests (pytest + FastAPI `TestClient`, dev group):

```sh
uv run pytest                                                    # whole suite
uv run pytest tests/test_api.py::test_crear_pedido_valido_descuenta_stock   # single test
```

`tests/conftest.py` sets `DATABASE_URL` to a temporary SQLite file **before importing the app**, because `app/config.py` reads env vars at import time. The `client` fixture drops all tables and lets the app's lifespan recreate and re-seed them, so every test starts from the seeded catalog. Tests never touch `acuarios.db`.

Optional environment variables (read in `app/config.py`). Copy `.env.example` to `.env` (gitignored) and run `uv run uvicorn app.main:app --reload --env-file .env`. The app does not load `.env` by itself.

- `WHATSAPP_NUMBER`: the store's number in international format without `+` (e.g. `573001234567`). If unset, the `wa.me` link lets the customer pick the contact.
- `ADMIN_TOKEN`: if set, `POST/PATCH /api/productos` require the `X-Admin-Token` header (the `/admin` page has a field for it). **If unset, admin endpoints are open.**
- `DATABASE_URL`: defaults to `sqlite:///<repo>/acuarios.db`.

No linter or formatter is configured.

## Architecture

- `app/` is the application package, imported as `app.main:app` from the repo root. The project is not an installable package (`[tool.uv] package = false`, no build-system), so there is no `src/` layout and no console script.
- **Startup** (`lifespan` in `app/main.py`): `Base.metadata.create_all` plus `sembrar_productos`, which seeds the 8 products in `app/seed.py` **only when the `productos` table is empty**. There are no migrations. After changing a model, delete `acuarios.db` (gitignored) so it gets recreated.
- **Money** is stored as integer COP everywhere (no decimals). `PedidoItem` snapshots `nombre` and `precio_unitario` at purchase time.
- **Search** (`GET /api/productos?q=`) uses a custom SQLite function `normalizar` (lowercase, accents stripped), registered on every connection in `app/database.py`. It is SQLite-specific, so switching DB engines requires replacing it.
- **Order creation** (`POST /api/pedidos`): prices always come from the DB, never from the client. Duplicate lines are merged. Stock is decremented with a conditional `UPDATE … WHERE stock >= n`. If any line fails, the whole transaction is rolled back with a 400 ("Stock insuficiente…"). Unknown product IDs also return 400, and duplicate product names on create/edit return 409. The response includes `whatsapp_url`, which the server builds with the formatted message (`url_whatsapp`).
- **Categories** are a fixed list (`CATEGORIAS` in `app/config.py`). Pydantic schemas validate against it, and the frontend fetches it from `/api/categorias`.
- **Frontend** (`static/`, mounted at `/static`; `/` and `/admin` return the HTML files): Tailwind v4 browser CDN build, no build step. `static/js/comun.js` (shared `api()` fetch wrapper, COP formatting, HTML escaping, toast) loads before `tienda.js` or `admin.js` as a classic script, so they share globals. The cart lives in `localStorage` and is re-synced with catalog prices and stock on every catalog fetch. Escape any DB-sourced string with `escaparHTML` before inserting it via `innerHTML`.
