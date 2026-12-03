# tienda-acuarios

MVP de una tienda de acuariofilia: catálogo con búsqueda, carrito y pedidos que se guardan en la base de datos y se envían por WhatsApp (`wa.me`). Backend en FastAPI + SQLite que también sirve un frontend estático (HTML, Tailwind por CDN y JavaScript sin build), con un panel de administración de productos.

## Requisitos

- [uv](https://docs.astral.sh/uv/)
- Python 3.13 (fijado en `.python-version`; `uv` lo descarga si no está instalado)

## Instalación

```sh
uv sync
```

## Configuración

Copia la plantilla y ajusta los valores:

```sh
cp .env.example .env
```

| Variable | Descripción | Por defecto |
|---|---|---|
| `WHATSAPP_NUMBER` | Número de la tienda en formato internacional sin `+`. | Sin número: el cliente elige el contacto en WhatsApp. |
| `ADMIN_TOKEN` | Token exigido en la cabecera `X-Admin-Token` para crear y editar productos. | Sin token: los endpoints de admin quedan abiertos. |
| `DATABASE_URL` | URL de la base de datos. | `sqlite:///<repo>/acuarios.db` |

La app no carga `.env` por sí sola; pásalo a uvicorn con `--env-file .env`.

## Arranque

```sh
uv run uvicorn app.main:app --reload
# con variables de entorno:
uv run uvicorn app.main:app --reload --env-file .env
```

- Tienda: <http://127.0.0.1:8000/>
- Administración: <http://127.0.0.1:8000/admin>
- Documentación de la API: <http://127.0.0.1:8000/docs>

En el primer arranque se crean las tablas y se siembra el catálogo de ejemplo. No hay migraciones: si cambias un modelo, borra `acuarios.db` para que se recree.

## Pruebas

```sh
uv run pytest
```

Los tests usan una base de datos SQLite temporal y no tocan `acuarios.db`.

## Requerimientos

Lo implementado y lo pendiente, con sus criterios de aceptación, está en [`docs/REQUERIMIENTOS.md`](docs/REQUERIMIENTOS.md). Toda funcionalidad nueva se registra ahí antes de escribir código.
