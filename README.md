# tienda-acuarios

MVP de una tienda de acuariofilia: catálogo con búsqueda, carrito y pedidos que se guardan en la base de datos y se envían por WhatsApp (`wa.me`). Backend en FastAPI + SQLite que también sirve un frontend estático (HTML, Tailwind por CDN y JavaScript sin build), con un panel de administración de productos.

## Capturas de pantalla

### Catálogo principal en escritorio

![Catálogo principal en escritorio](docs/capturas/catalogo-desktop.png)

### Detalle de producto con galería de fotos

![Detalle de producto con galería de fotos](docs/capturas/detalle-galeria.png)

### Vista móvil responsiva

![Vista móvil responsiva](docs/capturas/detalle-movil.png)

### Gestión de productos en `/admin`

![Gestión de productos en /admin](docs/capturas/admin-productos.png)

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
| `WHATSAPP_NUMBER` | Número **inicial** de la tienda en formato internacional sin `+`. Se guarda en la BD en el primer arranque; después se cambia desde `/admin` (sección "Configuración") y la variable ya no tiene efecto. | Sin número: el cliente elige el contacto en WhatsApp hasta que se configure en `/admin`. |
| `ADMIN_TOKEN` | Token exigido en la cabecera `X-Admin-Token` para crear, editar y eliminar productos y categorías, para subir y ordenar fotos, para cambiar el número de WhatsApp y los datos del negocio, para ver los productos inactivos en `/admin`, para ver y gestionar los pedidos y para leer en `/admin` los datos del vendedor (nombre y NIT). | Sin token, toda la administración queda cerrada: esos endpoints responden 403 pidiendo definir `ADMIN_TOKEN` en el servidor, y `/admin` lo muestra en un aviso. La tienda y los pedidos de los clientes siguen funcionando. |
| `DATABASE_URL` | URL de la base de datos. | `sqlite:///<repo>/acuarios.db` |
| `MEDIA_DIR` | Carpeta de las fotos subidas desde `/admin` (servidas en `/media`). Una ruta relativa se toma desde la raíz del repo. | `<repo>/media` |
| `URL_PUBLICA` | Base absoluta de la tienda (p. ej. `https://tienda.example.com`) para la vista previa al compartir `/producto/<id>`, las URL canónicas, los datos para buscadores, `robots.txt` y el sitemap. En producción conviene definirla. | La URL de la petición (detrás de un proxy, arranca uvicorn con `--proxy-headers` y declara el proxy en `FORWARDED_ALLOW_IPS`, o las URL salen con `http://`). |
| `FORWARDED_ALLOW_IPS` | La lee uvicorn: IP o redes CIDR de los proxies de los que se acepta `X-Forwarded-For`, para limitar los abusos por la IP real de cada visitante. Detrás de un proxy en otro contenedor, la red de Docker (p. ej. `172.18.0.0/16`). | `127.0.0.1,::1`. Con un proxy sin declarar, los límites por IP quedan desactivados. |

La app no carga `.env` por sí sola; pásalo a uvicorn con `--env-file .env`.

### Fotos de productos en Docker

Las fotos subidas se guardan en `MEDIA_DIR`, que debe estar en un volumen para no perderse al reconstruir el contenedor. Si la BD ya vive en un volumen montado en `/app/data` (`DATABASE_URL=sqlite:////app/data/acuarios.db`), basta con poner las fotos en el mismo volumen:

```yaml
services:
  web:
    environment:
      MEDIA_DIR: /app/data/media
    volumes:
      - ./data:/app/data
```

El usuario del contenedor debe poder escribir en esa carpeta, y el volumen debe entrar en las copias de seguridad.

## Arranque

```sh
uv run uvicorn app.main:app --reload
# con variables de entorno:
uv run uvicorn app.main:app --reload --env-file .env
```

- Tienda: <http://127.0.0.1:8000/>
- Administración: <http://127.0.0.1:8000/admin>
- Documentación de la API: <http://127.0.0.1:8000/docs>

Al arrancar, la app aplica las migraciones pendientes (`alembic upgrade head`) y, si la tabla de productos está vacía, siembra el catálogo de ejemplo.

## Migraciones (Alembic)

El esquema de la base de datos se gestiona con [Alembic](https://alembic.sqlalchemy.org/). Las migraciones viven en `alembic/versions/` y se aplican sobre la BD de `DATABASE_URL` (la misma que usa la app).

```sh
uv run alembic current                 # versión aplicada en la BD
uv run alembic upgrade head            # aplicar las migraciones pendientes (la app también lo hace al arrancar)
uv run alembic history                 # listado de migraciones
uv run alembic revision --autogenerate -m "describe el cambio"   # nueva migración tras cambiar app/models.py
```

Para usar otra BD, define `DATABASE_URL` antes del comando (p. ej. `DATABASE_URL=sqlite:///ruta/a/otra.db uv run alembic current`).

### Bases de datos creadas antes de Alembic

Las BD creadas por versiones anteriores (con `create_all`) tienen las tablas pero no la tabla `alembic_version`. No hace falta hacer nada especial: la migración inicial `0001` es idempotente, no recrea las tablas que ya existen y solo registra la versión. Las migraciones siguientes se aplican con normalidad.

### Procedimiento en producción

1. **Detén la app** y **haz una copia de la BD** (con SQLite basta copiar el archivo, p. ej. `cp acuarios.db acuarios.db.bak-AAAAMMDD`).
2. Despliega el código nuevo y ejecuta `uv sync`.
3. Aplica las migraciones: `uv run alembic upgrade head` (o arranca la app, que lo hace sola).
4. Comprueba con `uv run alembic current` que la BD está en `(head)`.
5. Si algo falla, detén la app y restaura la copia del paso 1. **No uses `alembic downgrade` en producción:** puede borrar datos.

### Al cambiar un modelo

1. Edita `app/models.py`.
2. Genera la migración: `uv run alembic revision --autogenerate -m "..."`.
3. **Revisa el archivo generado** en `alembic/versions/`: autogenerate no detecta todo (renombrados, datos a migrar). En SQLite los `ALTER TABLE` complejos usan el modo *batch*, que recrea la tabla.
4. Ejecuta `uv run pytest`: `test_migraciones_coinciden_con_los_modelos` falla si un modelo cambió sin su migración.

Ya no hace falta borrar `acuarios.db` al cambiar un modelo.

## Despliegue en producción

La tienda está publicada en <https://acuaviver.kiskasoft.com>, en una máquina virtual Ubuntu de Oracle Cloud Infrastructure (OCI).

### Arquitectura

Se ejecuta con Docker Compose y dos servicios (el `Dockerfile` está en este repositorio; `docker-compose.yml`, `Caddyfile` y `.env` están solo en el servidor):

| Servicio | Función |
|---|---|
| `caddy` (`caddy:2-alpine`) | Proxy inverso. Atiende el tráfico público con HTTPS y certificados automáticos de Let's Encrypt. |
| `web` | La app (FastAPI con Uvicorn), que escucha en el puerto `8000` de la red interna de Compose, detrás de `caddy`. |

- La base de datos SQLite y las fotos subidas se guardan fuera del contenedor, en un volumen (ver [Fotos de productos en Docker](#fotos-de-productos-en-docker)), así que se conservan al reconstruirlo.
- Al arrancar, la app aplica las migraciones pendientes (`alembic upgrade head`). Antes de actualizar, haz una copia de la BD como indica el [procedimiento en producción](#procedimiento-en-producción).

### IP real de los visitantes

La app limita los pedidos (20 cada 10 minutos) y los intentos fallidos del token (10 cada 15 minutos) por IP. Detrás de `caddy`, el servicio `web` necesita saber de qué red aceptar `X-Forwarded-For`:

```yaml
services:
  web:
    environment:
      FORWARDED_ALLOW_IPS: 172.18.0.0/16 # la red de Compose de tu servidor
```

La red se consulta con `docker network inspect <red> --format '{{range .IPAM.Config}}{{.Subnet}}{{end}}'` (los nombres salen en `docker network ls`). Sin la variable, la tienda funciona igual pero sin límites, y el registro muestra el aviso «Límites por IP desactivados».

### Rutas principales

| Ruta | Contenido | Acceso |
|---|---|---|
| [`/`](https://acuaviver.kiskasoft.com/) | Catálogo y carrito | Público |
| `/producto/{id}` | Detalle de un producto | Público |
| [`/admin`](https://acuaviver.kiskasoft.com/admin) | Panel de administración | La página carga sin token; guardar cambios, ver los productos inactivos y ver los pedidos exige `ADMIN_TOKEN` |
| [`/docs`](https://acuaviver.kiskasoft.com/docs) | Documentación interactiva de la API | Público |

## Pruebas

```sh
uv run pytest
```

Los tests usan una base de datos SQLite temporal y no tocan `acuarios.db`.

## Requerimientos

Lo implementado y lo pendiente, con sus criterios de aceptación, está en [`docs/REQUERIMIENTOS.md`](docs/REQUERIMIENTOS.md). Toda funcionalidad nueva se registra ahí antes de escribir código.
