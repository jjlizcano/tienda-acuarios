import hashlib
import html
import math
import re
import secrets
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated
from urllib.parse import quote
from xml.sax.saxutils import escape as escapar_xml

from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, Request, UploadFile, status
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import ADMIN_TOKEN, MEDIA_DIR, STATIC_DIR, URL_PUBLICA, WHATSAPP_NUMBER
from .database import SessionLocal, get_db, normalizar
from .imagenes import MAX_BYTES, ImagenInvalida, convertir_a_webp
from . import intenciones
from .legal import (
    PIE,
    RUTA_CAMBIOS,
    RUTA_PRIVACIDAD,
    RUTAS_NOINDEX,
    RUTA_TERMINOS,
    TITULOS,
    VERSION_PRIVACIDAD,
    pagina_legal,
    plazo_reserva,
)
from .limites import comprobar_token
from .migraciones import migrar_bd
from .nit import formatear_nit, normalizar_nit
from .models import Categoria, Configuracion, Pedido, PedidoItem, Producto, ProductoImagen
from .pedidos import (
    PENDIENTE,
    PLAZO_PENDIENTE,
    CambioNoPermitido,
    anonimizar,
    cambiar_estado,
    caducar_pendientes,
)
from .schemas import (
    CambioEstadoIn,
    CategoriaIn,
    CategoriaOut,
    ConfiguracionActualizar,
    ConfiguracionOut,
    OrdenImagenes,
    PedidoIn,
    PedidoDetalleOut,
    PedidoItemOut,
    PedidoOut,
    PedidoResumenOut,
    ProductoActualizar,
    ProductoCrear,
    ProductoOut,
    IdBD,
    VendedorOut,
    cabe_en_bd,
)
from .seo import FAVICON, canonica, json_ld
from .seed import CLAVE_WHATSAPP, es_placeholder, imagen_placeholder, sembrar_configuracion, sembrar_productos


@asynccontextmanager
async def lifespan(_app: FastAPI):
    migrar_bd()  # alembic upgrade head: crea o actualiza el esquema sin perder datos
    with SessionLocal() as db:
        sembrar_productos(db)
        sembrar_configuracion(db, WHATSAPP_NUMBER)
    yield


def version_estatico(ruta: str) -> str:
    """Huella del contenido (no de la fecha, que cambia al reconstruir la imagen) de un archivo de static/."""
    return hashlib.sha256((STATIC_DIR / ruta).read_bytes()).hexdigest()[:12]


class Estaticos(StaticFiles):
    """Lo pedido con la versión vigente no vuelve a pedirse; con otra, se comprueba siempre (RF-33)."""

    async def get_response(self, path, scope):
        respuesta = await super().get_response(path, scope)
        version = Request(scope).query_params.get("v")
        if version and respuesta.status_code in (200, 304):
            vigente = version == version_estatico(path)
            respuesta.headers["Cache-Control"] = "public, max-age=31536000, immutable" if vigente else "no-cache"
        return respuesta


app = FastAPI(title="Tienda Acuarios", version="0.1.0", lifespan=lifespan)
app.mount("/static", Estaticos(directory=STATIC_DIR), name="static")

# Fotos subidas (RF-12): fuera del código, en MEDIA_DIR (en Docker, dentro de un volumen).
URL_FOTOS = "/media/productos/"
DIR_FOTOS = MEDIA_DIR / "productos"
DIR_FOTOS.mkdir(parents=True, exist_ok=True)
MAX_FOTOS_PRODUCTO = 10  # fotos de la galería de un producto (RF-18)
app.mount("/media", StaticFiles(directory=MEDIA_DIR), name="media")

DB = Annotated[Session, Depends(get_db)]


def _sin_no_finitos(valor):
    """El 422 repite lo recibido, y JSON no admite inf ni NaN (p. ej. `1e400`): daría 500 (RF-27)."""
    if isinstance(valor, float) and not math.isfinite(valor):
        return str(valor)
    if isinstance(valor, dict):
        return {clave: _sin_no_finitos(v) for clave, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [_sin_no_finitos(v) for v in valor]
    return valor


DATOS_QUE_NO_SE_REPITEN = ("vendedor_nombre", "vendedor_nit")


def _sin_datos_del_vendedor(error: dict) -> dict:
    """El 422 repite lo recibido, y ninguna respuesta lleva el NIT ni el nombre (RF-24 CA9)."""
    if set(error.get("loc", ())) & set(DATOS_QUE_NO_SE_REPITEN):
        return {clave: valor for clave, valor in error.items() if clave != "input"}
    if isinstance(recibido := error.get("input"), dict):
        limpio = {c: v for c, v in recibido.items() if c not in DATOS_QUE_NO_SE_REPITEN}
        return {**error, "input": limpio}
    return error


@app.exception_handler(RequestValidationError)
async def error_de_validacion(request: Request, exc: RequestValidationError):
    return await request_validation_exception_handler(
        request, RequestValidationError(_sin_no_finitos([_sin_datos_del_vendedor(e) for e in exc.errors()]))
    )


CABECERA_INTENTOS = "X-Intentos-Restantes"

SIN_ADMIN_TOKEN = (
    "La administración está cerrada: define ADMIN_TOKEN en el servidor para gestionar productos, fotos, "
    "categorías, configuración, pedidos y datos del vendedor."
)


def requiere_admin(request: Request, x_admin_token: Annotated[str | None, Header()] = None) -> None:
    """Toda la administración exige ADMIN_TOKEN (RF-5 CA2): sin la variable, 403 para todos."""
    if not ADMIN_TOKEN:
        # Antes de comprobar_token: no es un token fallido y no cuenta para el bloqueo (RF-27 CA2).
        raise HTTPException(status.HTTP_403_FORBIDDEN, SIN_ADMIN_TOKEN)
    # En bytes: compare_digest no admite texto con caracteres fuera de ASCII.
    correcto = secrets.compare_digest((x_admin_token or "").encode(), ADMIN_TOKEN.encode())
    restantes = comprobar_token(request, x_admin_token, correcto)  # RF-27 CA2
    if not correcto:
        # Cuántos tokens incorrectos distintos admite aún la IP (RF-27 CA8); sin límite, no se envía.
        cabeceras = {} if restantes is None else {CABECERA_INTENTOS: str(restantes)}
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token de administración inválido", headers=cabeceras)


def formato_cop(valor: int) -> str:
    return f"${valor:,}".replace(",", ".")


# ---------- Páginas ----------



def respuesta_html(
    pagina: str, status_code: int = status.HTTP_200_OK, headers: dict[str, str] | None = None
) -> HTMLResponse:
    """Toda página sale por aquí (RF-33): sus .css y .js van con la versión, y el HTML no se reutiliza sin preguntar."""
    # Solo atributos href/src: en los datos de la BD las comillas van escapadas, así que ninguno puede coincidir.
    pagina = re.sub(
        r'\b(href|src)="/static/((?:css|js)/[^"?]+)"',
        lambda m: f'{m[1]}="/static/{m[2]}?v={version_estatico(m[2])}"',
        pagina,
    )
    return HTMLResponse(pagina, status_code=status_code, headers={"Cache-Control": "no-cache", **(headers or {})})


@app.get("/admin", include_in_schema=False, response_class=HTMLResponse)
def pagina_admin() -> HTMLResponse:
    return respuesta_html((STATIC_DIR / "admin.html").read_text(encoding="utf-8"))


PAGINA_NO_ENCONTRADO = f"""<!doctype html>
<html lang="es">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Producto no disponible · Acuaviver</title>
{FAVICON}
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=Plus+Jakarta+Sans:wght@700;800&display=swap">
<link rel="stylesheet" href="/static/css/tokens.css">
<link rel="stylesheet" href="/static/css/app.css"></head>
<body class="pagina-aviso">
<main class="panel"><p class="marca">Acuaviver</p><h1>Este producto ya no está disponible</h1>
<a href="/" class="btn btn-primario">Ver la tienda</a></main>
{PIE}
<script src="/static/js/comun.js"></script>
<script>cargarPie();</script>
</body>
</html>"""


@app.get(RUTA_CAMBIOS, include_in_schema=False, response_class=HTMLResponse)
def pagina_cambios(request: Request, db: DB) -> HTMLResponse:
    return respuesta_legal(RUTA_CAMBIOS, request, db)


@app.get(RUTA_PRIVACIDAD, include_in_schema=False, response_class=HTMLResponse)
def pagina_privacidad(request: Request, db: DB) -> HTMLResponse:
    return respuesta_legal(RUTA_PRIVACIDAD, request, db)


@app.get(RUTA_TERMINOS, include_in_schema=False, response_class=HTMLResponse)
def pagina_terminos(request: Request, db: DB) -> HTMLResponse:
    return respuesta_legal(RUTA_TERMINOS, request, db)


def respuesta_legal(ruta: str, request: Request, db: Session) -> HTMLResponse:
    html_pagina = pagina_legal(ruta, leer_configuracion(db), leer_vendedor(db), url_absoluta(request, ruta))
    # Lleva el NIT (RF-25 CA11): fuera de los buscadores. No va en robots.txt, o no leerían el noindex.
    cabeceras = {"X-Robots-Tag": "noindex"} if ruta in RUTAS_NOINDEX else None
    return respuesta_html(html_pagina, headers=cabeceras)


def url_absoluta(request: Request, ruta: str) -> str:
    if ruta.startswith(("http://", "https://")):
        return ruta
    base = URL_PUBLICA or str(request.base_url).rstrip("/")
    return f"{base}{ruta}"


def plantilla_tienda(etiquetas: list[str], descripcion: str | None = None) -> str:
    """static/index.html con `etiquetas` en el <head>, en lugar de su <title> genérico.

    Las etiquetas que dependen de la página no se escriben en el HTML: se repetirían en /producto/{id}.
    El plazo del aviso del carrito sale de `PLAZO_PENDIENTE` (RF-26 CA9); el HTML trae ya «12 horas» escrito,
    así que nunca queda un marcador sin sustituir.
    """
    plantilla = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    if intenciones.fase in (intenciones.Fase.TIENDA, intenciones.Fase.PAUSA):
        pausa = ' data-pausa="1"' if intenciones.fase == intenciones.Fase.PAUSA else ""
        plantilla = plantilla.replace(
            '<html lang="es"', f'<html lang="es" data-pedidos="1" data-politica="{html.escape(VERSION_PRIVACIDAD)}"{pausa}'
        ).replace(
            '<script src="/static/js/tienda.js">',
            '<script src="/static/js/intentos.js"></script>\n  <script src="/static/js/tienda.js">',
        ).replace('id="btn-finalizar"', 'id="btn-finalizar" disabled')
    plantilla = re.sub(
        r"(<span data-plazo-reserva>)[^<]*(</span>)",
        lambda m: f"{m.group(1)}{html.escape(plazo_reserva())}{m.group(2)}",
        plantilla,
    )
    if descripcion is not None:
        plantilla = re.sub(
            r'<meta name="description"[^>]*>',
            lambda _: f'<meta name="description" content="{html.escape(descripcion, quote=True)}">',
            plantilla,
            count=1,
        )
    return re.sub(r"<title>[^<]*</title>", lambda _: "\n  ".join(etiquetas), plantilla, count=1)


@app.get("/", include_in_schema=False, response_class=HTMLResponse)
def pagina_tienda(request: Request) -> HTMLResponse:
    """La tienda, con la URL canónica y las etiquetas Open Graph de la portada (RF-28)."""
    plantilla = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    titulo = re.search(r"<title>([^<]*)</title>", plantilla).group(1)
    descripcion = re.search(r'<meta name="description" content="([^"]*)">', plantilla).group(1)
    url = url_absoluta(request, "/")
    # Sin og:image: no hay una imagen propia de la tienda que anunciar.
    return respuesta_html(plantilla_tienda([
        f"<title>{titulo}</title>",
        canonica(url),
        '<meta property="og:type" content="website">',
        '<meta property="og:site_name" content="Acuaviver">',
        f'<meta property="og:title" content="{titulo}">',
        f'<meta property="og:description" content="{descripcion}">',
        f'<meta property="og:url" content="{html.escape(url, quote=True)}">',
        '<meta name="twitter:card" content="summary">',
    ]))


@app.get("/producto/{producto_id}", include_in_schema=False, response_class=HTMLResponse)
def pagina_producto(producto_id: IdBD, request: Request, db: DB) -> HTMLResponse:
    """La tienda, con etiquetas Open Graph del producto para la vista previa al compartir (RF-13).

    Lleva además la URL canónica y los datos estructurados del producto (RF-28).
    """
    caducar_pendientes(db)  # RF-28 CA6: que `availability` cuente el stock devuelto
    producto = db.get(Producto, producto_id)
    if producto is None or not producto.activo:
        return respuesta_html(PAGINA_NO_ENCONTRADO, status_code=status.HTTP_404_NOT_FOUND)

    def esc(texto: str) -> str:
        return html.escape(texto, quote=True)

    titulo = f"{producto.nombre} · Acuaviver"
    # La vista previa usa solo el resumen, la primera línea (RF-35 CA6); el JSON-LD, el texto completo.
    resumen = re.split(r"\r\n|\r|\n", producto.descripcion.strip(), maxsplit=1)[0].strip()
    descripcion = f"{resumen} · {formato_cop(producto.precio)} COP"
    # Sin foto propia no se anuncia imagen: la vista previa no muestra el bloque de placehold.co (RF-16 CA7).
    con_foto = not es_placeholder(producto.imagen_url)
    url = url_absoluta(request, f"/producto/{producto.id}")
    foto = url_absoluta(request, producto.imagen_url) if con_foto else None
    imagen = [f'<meta property="og:image" content="{esc(foto)}">'] if foto else []
    datos = {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": producto.nombre,
        "description": producto.descripcion,
        "category": producto.categoria.nombre,
        "url": url,
        **({"image": foto} if foto else {}),
        "offers": {
            "@type": "Offer",
            "url": url,
            "price": producto.precio,
            "priceCurrency": "COP",
            "availability": f"https://schema.org/{'InStock' if producto.stock > 0 else 'OutOfStock'}",
        },
    }
    etiquetas = [
        f"<title>{esc(titulo)}</title>",
        canonica(url),
        '<meta property="og:type" content="product">',
        '<meta property="og:site_name" content="Acuaviver">',
        f'<meta property="og:title" content="{esc(producto.nombre)}">',
        f'<meta property="og:description" content="{esc(descripcion)}">',
        *imagen,
        f'<meta property="og:url" content="{esc(url)}">',
        f'<meta name="twitter:card" content="{"summary_large_image" if con_foto else "summary"}">',
        json_ld(datos),
    ]
    return respuesta_html(plantilla_tienda(etiquetas, descripcion))


@app.get("/robots.txt", include_in_schema=False, response_class=PlainTextResponse)
def robots(request: Request) -> PlainTextResponse:
    """Indica a los buscadores qué rastrear y dónde está el sitemap (RF-23).

    `/api/` no se bloquea: el catálogo se pinta con JS desde la API, y Google la necesita para verlo.
    """
    lineas = [
        "User-agent: *",
        "Allow: /",
        "Disallow: /admin",
        "",
        f"Sitemap: {url_absoluta(request, '/sitemap.xml')}",
    ]
    return PlainTextResponse("\n".join(lineas) + "\n")


@app.get("/sitemap.xml", include_in_schema=False)
def sitemap(request: Request, db: DB) -> Response:
    """La tienda, las páginas legales indexables y el detalle de cada producto activo, con URL absolutas (RF-23)."""
    ids = db.scalars(select(Producto.id).where(Producto.activo).order_by(Producto.id)).all()
    legales = [ruta for ruta in TITULOS if ruta not in RUTAS_NOINDEX]
    rutas = ["/", *legales, *(f"/producto/{producto_id}" for producto_id in ids)]
    urls = "".join(f"<url><loc>{escapar_xml(url_absoluta(request, ruta))}</loc></url>" for ruta in rutas)
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n'
    )
    return Response(xml, media_type="application/xml")


# ---------- Catálogo ----------


@app.get("/api/categorias", response_model=list[CategoriaOut])
def listar_categorias(db: DB):
    return db.scalars(select(Categoria).order_by(Categoria.nombre)).all()


def obtener_categoria(db: Session, categoria_id: int) -> Categoria:
    categoria = db.get(Categoria, categoria_id)
    if categoria is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Categoría no encontrada")
    return categoria


def exigir_nombre_libre(db: Session, nombre: str, excepto_id: int | None = None) -> None:
    """Nombres únicos sin distinguir mayúsculas ni tildes ("filtros" choca con "Filtros")."""
    consulta = select(Categoria.id).where(func.normalizar(Categoria.nombre) == normalizar(nombre))
    if excepto_id is not None:
        consulta = consulta.where(Categoria.id != excepto_id)
    if db.scalar(consulta) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Ya existe una categoría con ese nombre")


@app.post(
    "/api/categorias",
    response_model=CategoriaOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(requiere_admin)],
)
def crear_categoria(datos: CategoriaIn, db: DB):
    exigir_nombre_libre(db, datos.nombre)
    categoria = Categoria(nombre=datos.nombre)
    db.add(categoria)
    db.commit()
    return categoria


@app.patch(
    "/api/categorias/{categoria_id}",
    response_model=CategoriaOut,
    dependencies=[Depends(requiere_admin)],
)
def renombrar_categoria(categoria_id: IdBD, datos: CategoriaIn, db: DB):
    categoria = obtener_categoria(db, categoria_id)
    exigir_nombre_libre(db, datos.nombre, excepto_id=categoria_id)
    categoria.nombre = datos.nombre
    db.commit()
    return categoria


@app.delete(
    "/api/categorias/{categoria_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(requiere_admin)],
)
def eliminar_categoria(categoria_id: IdBD, db: DB) -> None:
    """Solo si no tiene productos, ni activos ni inactivos (los inactivos se pueden reactivar)."""
    categoria = obtener_categoria(db, categoria_id)
    total = db.scalar(
        select(func.count()).select_from(Producto).where(Producto.categoria_id == categoria_id)
    )
    if total:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"La categoría tiene {total} producto{'s' if total != 1 else ''} "
            "(activos o inactivos): muévelos a otra categoría antes de eliminarla",
        )
    db.delete(categoria)
    db.commit()


@app.get("/api/productos", response_model=list[ProductoOut])
def listar_productos(
    request: Request,
    db: DB,
    categoria: str | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    incluir_inactivos: bool = False,
    x_admin_token: Annotated[str | None, Header()] = None,
):
    """Catálogo público: solo productos activos. El panel de admin pide también los inactivos.

    `categoria` filtra por el nombre de la categoría.
    """
    caducar_pendientes(db)  # RF-26: el stock que se muestra ya incluye lo devuelto
    consulta = (
        select(Producto)
        .join(Producto.categoria)
        .order_by(Categoria.nombre, Producto.nombre)
    )
    if incluir_inactivos:
        requiere_admin(request, x_admin_token)
    else:
        consulta = consulta.where(Producto.activo)
    if categoria:
        consulta = consulta.where(Categoria.nombre == categoria)
    if q and (termino := normalizar(q.strip())):
        patron = f"%{termino}%"
        consulta = consulta.where(
            or_(
                func.normalizar(Producto.nombre).like(patron),
                func.normalizar(Producto.descripcion).like(patron),
                func.normalizar(Categoria.nombre).like(patron),
            )
        )
    return db.scalars(consulta).all()


@app.get("/api/productos/{producto_id}", response_model=ProductoOut)
def obtener_producto(producto_id: IdBD, db: DB):
    """Detalle público (RF-13): los productos inactivos no existen para la tienda."""
    caducar_pendientes(db)
    producto = db.get(Producto, producto_id)
    if producto is None or not producto.activo:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Producto no encontrado")
    return producto


def exigir_categoria_existente(db: Session, categoria_id: int | None) -> None:
    if categoria_id is not None and db.get(Categoria, categoria_id) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "La categoría no existe")


@app.post(
    "/api/productos",
    response_model=ProductoOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(requiere_admin)],
)
def crear_producto(datos: ProductoCrear, db: DB):
    exigir_categoria_existente(db, datos.categoria_id)
    valores = datos.model_dump()
    url = valores.pop("imagen_url") or imagen_placeholder(datos.nombre)
    producto = Producto(**valores, imagen_url=url)
    if not es_placeholder(url):
        producto.imagenes.append(ProductoImagen(url=url))  # foto principal (RF-18)
    sincronizar_imagen_principal(producto, placeholder=url)
    db.add(producto)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Ya existe un producto con ese nombre")
    db.refresh(producto)  # carga la relación categoria para la respuesta
    return producto


@app.patch(
    "/api/productos/{producto_id}",
    response_model=ProductoOut,
    dependencies=[Depends(requiere_admin)],
)
def actualizar_producto(producto_id: IdBD, cambios: ProductoActualizar, db: DB):
    caducar_pendientes(db)  # antes de fijar un stock nuevo, para no sumarle después lo caducado
    producto = db.get(Producto, producto_id)
    if producto is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Producto no encontrado")
    exigir_categoria_existente(db, cambios.categoria_id)
    valores = cambios.model_dump(exclude_unset=True)
    url = valores.pop("imagen_url", None)
    for campo, valor in valores.items():
        if valor is None:
            continue  # ningún campo del producto admite nulos
        setattr(producto, campo, valor)
    # imagen_url reemplaza la foto principal; las demás fotos se conservan (RF-18 CA3).
    anterior = poner_imagen_principal(producto, url) if url is not None else None
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Ya existe un producto con ese nombre")
    borrar_fotos_huerfanas(producto, [anterior])
    db.refresh(producto)  # la relación categoria puede haber cambiado
    return producto


def borrar_foto_subida(imagen_url: str) -> None:
    """Borra una foto de MEDIA_DIR; las URL externas y los placeholder no se tocan."""
    if not imagen_url.startswith(URL_FOTOS):
        return
    ruta = (DIR_FOTOS / imagen_url.removeprefix(URL_FOTOS)).resolve()
    if ruta.parent == DIR_FOTOS.resolve():
        ruta.unlink(missing_ok=True)


# ---------- Galería de fotos (RF-18) ----------


def sincronizar_imagen_principal(producto: Producto, placeholder: str | None = None) -> None:
    """Compacta el orden de la galería y deja `imagen_url` igual a la primera foto.

    Sin fotos, `imagen_url` pasa al `placeholder` dado o al de placehold.co con el nombre. Así el
    catálogo, el carrito y og:image siguen leyendo solo `imagen_url` (RF-18 CA3).
    """
    for orden, imagen in enumerate(producto.imagenes):
        imagen.orden = orden
    if producto.imagenes:
        producto.imagen_url = producto.imagenes[0].url
    else:
        producto.imagen_url = placeholder or imagen_placeholder(producto.nombre)


def poner_imagen_principal(producto: Producto, url: str) -> str | None:
    """Reemplaza la foto principal por `url`; si `url` es un placeholder, la quita.

    Devuelve la URL que deja de usarse, para borrar su archivo después del commit.
    """
    if es_placeholder(url):
        quitada = producto.imagenes.pop(0) if producto.imagenes else None
        sincronizar_imagen_principal(producto, placeholder=url or None)
        return quitada.url if quitada else None
    if not producto.imagenes:
        producto.imagenes.append(ProductoImagen(url=url))
        sincronizar_imagen_principal(producto)
        return None
    anterior = producto.imagenes[0].url
    producto.imagenes[0].url = url
    sincronizar_imagen_principal(producto)
    return anterior if anterior != url else None


def borrar_fotos_huerfanas(producto: Producto, urls: list[str | None]) -> None:
    """Tras el commit, borra de MEDIA_DIR los archivos que ya no usa ninguna foto del producto."""
    vigentes = {imagen.url for imagen in producto.imagenes}
    for url in urls:
        if url and url not in vigentes:
            borrar_foto_subida(url)


def leer_y_convertir(archivo: UploadFile, con_nombre: bool = False) -> bytes:
    """Lee la subida, aplica el límite de 8 MB y la convierte a WebP (RF-12); errores 413/422."""
    prefijo = f"{archivo.filename}: " if con_nombre and archivo.filename else ""
    datos = archivo.file.read(MAX_BYTES + 1)
    if len(datos) > MAX_BYTES:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE, f"{prefijo}La imagen pesa más de 8 MB"
        )
    try:
        return convertir_a_webp(datos)
    except ImagenInvalida as err:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{prefijo}{err}") from None


def guardar_webp(producto_id: int, webp: bytes) -> str:
    """Escribe la foto con un nombre generado por el servidor (el del cliente se ignora)."""
    nombre = f"{producto_id}-{secrets.token_hex(8)}.webp"
    (DIR_FOTOS / nombre).write_bytes(webp)
    return f"{URL_FOTOS}{nombre}"


@app.post(
    "/api/productos/{producto_id}/imagen",
    response_model=ProductoOut,
    dependencies=[Depends(requiere_admin)],
)
def subir_imagen_producto(producto_id: IdBD, db: DB, archivo: Annotated[UploadFile, File()]):
    """Sube la foto del producto (RF-12): se valida, se reduce a 1200 px y se guarda como WebP."""
    producto = db.get(Producto, producto_id)
    if producto is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Producto no encontrado")

    url = guardar_webp(producto.id, leer_y_convertir(archivo))
    # Reemplaza la foto principal; el resto de la galería se conserva (RF-18 CA3).
    anterior = poner_imagen_principal(producto, url)
    try:
        db.commit()
    except Exception:
        db.rollback()
        borrar_foto_subida(url)
        raise
    borrar_fotos_huerfanas(producto, [anterior])
    db.refresh(producto)
    return producto


@app.post(
    "/api/productos/{producto_id}/imagenes",
    response_model=ProductoOut,
    dependencies=[Depends(requiere_admin)],
)
def agregar_imagenes_producto(
    producto_id: IdBD, db: DB, archivos: Annotated[list[UploadFile], File()]
):
    """Añade varias fotos al final de la galería (RF-18 CA4): o se guardan todas o ninguna."""
    producto = db.get(Producto, producto_id)
    if producto is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Producto no encontrado")
    if len(producto.imagenes) + len(archivos) > MAX_FOTOS_PRODUCTO:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Un producto admite como máximo {MAX_FOTOS_PRODUCTO} fotos "
            f"(tiene {len(producto.imagenes)} y se enviaron {len(archivos)})",
        )

    # Primero se valida y convierte todo en memoria: si un archivo falla, no se escribe nada.
    webps = [leer_y_convertir(archivo, con_nombre=True) for archivo in archivos]
    urls = [guardar_webp(producto.id, webp) for webp in webps]
    producto.imagenes.extend(ProductoImagen(url=url) for url in urls)
    sincronizar_imagen_principal(producto)
    try:
        db.commit()
    except Exception:
        db.rollback()
        for url in urls:
            borrar_foto_subida(url)
        raise
    db.refresh(producto)
    return producto


@app.put(
    "/api/productos/{producto_id}/imagenes/orden",
    response_model=ProductoOut,
    dependencies=[Depends(requiere_admin)],
)
def reordenar_imagenes_producto(producto_id: IdBD, datos: OrdenImagenes, db: DB):
    """Cambia el orden de la galería (RF-19); la primera foto pasa a ser la principal.

    La lista tiene que traer cada foto del producto una sola vez: si no, 422 sin cambiar nada.
    No crea ni borra archivos.
    """
    producto = db.get(Producto, producto_id)
    if producto is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Producto no encontrado")
    ids = datos.imagen_ids
    if len(ids) != len(set(ids)) or set(ids) != {imagen.id for imagen in producto.imagenes}:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "El orden debe incluir cada foto del producto una sola vez",
        )
    # Se ordena la propia lista: sincronizar_imagen_principal reescribe `orden` según la posición
    # en ella, así que cambiar solo los campos `orden` devolvería el orden anterior. sort() no
    # quita ni añade elementos, así que no activa delete-orphan.
    posicion = {imagen_id: n for n, imagen_id in enumerate(ids)}
    producto.imagenes.sort(key=lambda imagen: posicion[imagen.id])
    sincronizar_imagen_principal(producto)
    db.commit()
    db.refresh(producto)
    return producto


@app.delete(
    "/api/productos/{producto_id}/imagenes/{imagen_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(requiere_admin)],
)
def eliminar_imagen_producto(producto_id: IdBD, imagen_id: IdBD, db: DB) -> None:
    """Quita una foto de la galería (RF-18 CA4); si era la principal, pasa la siguiente."""
    producto = db.get(Producto, producto_id)
    if producto is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Producto no encontrado")
    imagen = next((i for i in producto.imagenes if i.id == imagen_id), None)
    if imagen is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Foto no encontrada")
    url = imagen.url  # se lee antes del commit: después, la fila ya no existe
    producto.imagenes.remove(imagen)  # delete-orphan borra la fila
    sincronizar_imagen_principal(producto)
    db.commit()
    borrar_fotos_huerfanas(producto, [url])


@app.delete(
    "/api/productos/{producto_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(requiere_admin)],
)
def eliminar_producto(producto_id: IdBD, db: DB) -> None:
    """Borrado lógico: el producto deja de verse en la tienda, pero los pedidos lo conservan.

    Se reactiva con `PATCH /api/productos/{id}` y `{"activo": true}`.
    """
    producto = db.get(Producto, producto_id)
    if producto is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Producto no encontrado")
    producto.activo = False
    db.commit()


PRODUCTO_CON_PEDIDOS = (
    "No se puede eliminar: el producto aparece en pedidos. "
    "Déjalo desactivado para conservar el historial"
)


@app.delete(
    "/api/productos/{producto_id}/definitivo",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(requiere_admin)],
)
def eliminar_producto_definitivo(producto_id: IdBD, db: DB) -> None:
    """Borra la fila, la galería y sus archivos (RF-20). Es irreversible.

    Da 409 si el producto sigue activo o si tiene pedidos, porque sus líneas apuntan a él.
    """
    producto = db.get(Producto, producto_id)
    if producto is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Producto no encontrado")
    if producto.activo:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "El producto está activo. Desactívalo antes de eliminarlo definitivamente",
        )
    if db.scalar(select(PedidoItem.id).where(PedidoItem.producto_id == producto_id).limit(1)):
        raise HTTPException(status.HTTP_409_CONFLICT, PRODUCTO_CON_PEDIDOS)

    urls = {imagen.url for imagen in producto.imagenes} | {producto.imagen_url}
    db.delete(producto)  # la cascada de `imagenes` borra las filas de producto_imagenes
    try:
        db.commit()
    except IntegrityError:  # entró un pedido entre la comprobación y el borrado
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, PRODUCTO_CON_PEDIDOS) from None

    # Los archivos se borran después del commit, salvo los que use otro producto.
    en_uso = set(db.scalars(select(ProductoImagen.url).where(ProductoImagen.url.in_(urls))))
    for url in urls - en_uso:
        borrar_foto_subida(url)


# ---------- Configuración (RF-14) ----------


def numero_whatsapp(db: Session) -> str:
    """Número de la tienda guardado en la BD; vacío si no está configurado."""
    ajuste = db.get(Configuracion, CLAVE_WHATSAPP)
    return ajuste.valor if ajuste else ""


def ajustes_guardados(db: Session) -> dict[str, str]:
    return {a.clave: a.valor for a in db.scalars(select(Configuracion))}


def leer_configuracion(db: Session) -> ConfiguracionOut:
    guardados = ajustes_guardados(db)
    return ConfiguracionOut(**{c: guardados.get(c, "") for c in ConfiguracionOut.model_fields})


def leer_vendedor(db: Session) -> VendedorOut:
    guardados = ajustes_guardados(db)
    return VendedorOut(
        vendedor_tipo=guardados.get("vendedor_tipo") or "natural",
        vendedor_nombre=guardados.get("vendedor_nombre", ""),
        vendedor_nit=formatear_nit(guardados.get("vendedor_nit", "")),
    )


def validar_nit(db: Session, cambios: dict[str, str]) -> None:
    """Deja el NIT normalizado en `cambios`, o responde 422 (RF-24 CA8).

    Se valida contra el tipo que quedará guardado; si solo cambia el tipo, contra el NIT ya guardado.
    """
    if "vendedor_nit" not in cambios and "vendedor_tipo" not in cambios:
        return
    guardados = ajustes_guardados(db)
    nit = cambios.get("vendedor_nit", guardados.get("vendedor_nit", ""))
    if not nit:  # vacío: se permite siempre y borra el dato
        return
    try:
        normalizado = normalizar_nit(nit, cambios.get("vendedor_tipo") or guardados.get("vendedor_tipo") or "natural")
    except ValueError as err:
        # HTTPException y no un error de Pydantic, que repetiría lo recibido en la respuesta.
        detalle = str(err) if "vendedor_nit" in cambios else f"Corrige o borra el NIT guardado. {err}"
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detalle) from None
    if "vendedor_nit" in cambios:
        cambios["vendedor_nit"] = normalizado


@app.get("/api/configuracion", response_model=ConfiguracionOut)
def obtener_configuracion(db: DB):
    """Público: el WhatsApp del detalle (RF-14) y los datos del negocio del pie de página (RF-24)."""
    return leer_configuracion(db)


@app.get(
    "/api/configuracion/vendedor",
    response_model=VendedorOut,
    dependencies=[Depends(requiere_admin)],
)
def obtener_vendedor(db: DB):
    return leer_vendedor(db)


@app.patch(
    "/api/configuracion",
    response_model=ConfiguracionOut,
    dependencies=[Depends(requiere_admin)],
)
def actualizar_configuracion(datos: ConfiguracionActualizar, db: DB):
    """Cambia solo lo enviado y se aplica de inmediato, sin reiniciar.

    La respuesta es la pública: nunca lleva los datos del vendedor (RF-24 CA9).
    """
    cambios = datos.model_dump(exclude_unset=True)
    validar_nit(db, cambios)  # antes de escribir nada
    for clave, valor in cambios.items():
        ajuste = db.get(Configuracion, clave)
        if ajuste is None:
            db.add(Configuracion(clave=clave, valor=valor))
        else:
            ajuste.valor = valor
    db.commit()
    return leer_configuracion(db)


# ---------- Pedidos ----------


def url_whatsapp(pedido: Pedido, numero: str) -> str:
    # Sin emojis ni otros caracteres de 4 bytes en UTF-8: la redirección de wa.me a
    # api.whatsapp.com los convierte en "�" (RF-7 CA3).
    lineas = [
        f"*Nuevo pedido #{pedido.id}*",
        f"Cliente: {pedido.cliente}",
        f"Teléfono: {pedido.telefono}",
        "",
        *(
            f"• {i.cantidad} x {i.nombre} — {formato_cop(i.subtotal)}"
            for i in pedido.items
        ),
        "",
        f"*Total: {formato_cop(pedido.total)} COP*",
    ]
    return f"https://wa.me/{numero}?text={quote(chr(10).join(lineas))}"


@intenciones.rutas.post("/consultar", dependencies=[Depends(intenciones.protocolo)])
def consultar_intento(request: Request, db: DB) -> intenciones.EstadoIntento:
    """V1 requiere las tres cabeceras. Una ausencia no descarta un envío en curso."""
    return intenciones.estado_actual(db, request)


@intenciones.rutas.post("/cerrar", dependencies=[Depends(intenciones.protocolo)])
def cerrar_intento(request: Request, db: DB) -> intenciones.EstadoIntento:
    """V1 requiere las tres cabeceras. Solo tras confirmación expresa del usuario."""
    with db.begin():
        intenciones.reclamar(db, request.state.huella)
        return intenciones.estado_actual(db, request)


@intenciones.rutas.post(
    "",
    response_model=intenciones.PedidoV1 | PedidoOut,
    dependencies=[Depends(intenciones.protocolo_opcional)],
    status_code=status.HTTP_201_CREATED,
    responses={
        200: {"model": intenciones.PedidoV1, "description": "Repetición vigente"},
        400: {
            "model": intenciones.Rechazo | intenciones.RechazoTradicional,
            "description": "Rechazo tradicional con detail o rechazo v1 con cierre confirmado",
        },
        409: {"description": "Intento no recuperable o datos distintos"},
    },
)
def crear_pedido(datos: PedidoIn, request: Request, response: Response, db: DB):
    """V1 lleva Idempotency-Key y X-Pedido-Referencia UUIDv4 distintas y X-Pedido-Version 1.

    V1 está deshabilitado por defecto. Sin las tres cabeceras se conserva el alta tradicional.
    """
    if getattr(request.state, "solo_recuperar", False):
        pedido = intenciones.recuperar_en_pausa(db, request.state.huella, datos)
        response.status_code = 200
        return intenciones.PedidoV1(
            **respuesta_pedido(db, pedido).model_dump(), referencia=request.state.referencia,
            repetido=True, vence_en=intenciones.vencimiento(pedido.creado_en),
        )
    with SessionLocal() as previa:
        caducar_pendientes(previa)
    if not hasattr(request.state, "huella"):
        with db.begin():
            return respuesta_pedido(db, reservar(db, datos))

    intento, nueva = intenciones.reclamar(db, request.state.huella)
    referencia = request.state.referencia
    if nueva:
        try:
            with db.begin_nested():
                pedido = reservar(db, datos)
                intento.pedido_id = pedido.id
        except HTTPException as exc:
            if exc.status_code != 400:
                raise
            db.commit()
            rechazo = intenciones.Rechazo(referencia=referencia)
            return Response(rechazo.model_dump_json(), 400, media_type="application/json")
    else:
        try:
            pedido = intenciones.recuperar(db, intento, datos)
        except HTTPException:
            db.commit()  # conserva la caducidad reevaluada después de esperar
            raise
        response.status_code = 200

    resultado = intenciones.PedidoV1(
        **respuesta_pedido(db, pedido).model_dump(), referencia=referencia,
        repetido=not nueva, vence_en=intenciones.vencimiento(pedido.creado_en),
    )
    db.commit()
    return resultado


app.include_router(intenciones.rutas)


def reservar(db: Session, datos: PedidoIn) -> Pedido:
    cantidades = intenciones.cantidades(datos)

    productos = {
        p.id: p for p in db.scalars(select(Producto).where(Producto.id.in_([i for i in cantidades if cabe_en_bd(i)])))
    }
    if faltantes := sorted(set(cantidades) - productos.keys()):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"Productos inexistentes: {faltantes}"
        )
    if inactivos := sorted(p.nombre for p in productos.values() if not p.activo):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"Productos no disponibles: {', '.join(inactivos)}"
        )

    # Los precios salen de la base de datos, nunca del cliente.
    pedido = Pedido(
        cliente=datos.cliente,
        telefono=datos.telefono,
        total=0,
        estado=PENDIENTE,
        # La autorización ya la validó PedidoIn; se guarda cuándo y sobre qué texto (RF-25 CA6).
        autorizacion_en=datetime.now(UTC),
        autorizacion_version=VERSION_PRIVACIDAD,
    )
    sin_stock: list[str] = []
    for producto_id, cantidad in cantidades.items():
        producto = productos[producto_id]
        # Descuento atómico: solo resta si todavía alcanza el stock.
        resultado = db.execute(
            update(Producto)
            .where(Producto.id == producto_id, Producto.stock >= cantidad)
            .values(stock=Producto.stock - cantidad)
        )
        if resultado.rowcount != 1:
            sin_stock.append(f"{producto.nombre} (disponibles: {producto.stock})")
            continue
        subtotal = producto.precio * cantidad
        pedido.items.append(
            PedidoItem(
                producto_id=producto_id,
                nombre=producto.nombre,
                precio_unitario=producto.precio,
                cantidad=cantidad,
                subtotal=subtotal,
            )
        )
        pedido.total += subtotal

    if sin_stock:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"Stock insuficiente: {', '.join(sin_stock)}"
        )

    db.add(pedido)
    db.flush()
    return pedido


def respuesta_pedido(db: Session, pedido: Pedido) -> PedidoOut:
    return PedidoOut(
        id=pedido.id,
        cliente=pedido.cliente,
        telefono=pedido.telefono,
        items=[PedidoItemOut.model_validate(i) for i in pedido.items],
        total=pedido.total,
        creado_en=pedido.creado_en.replace(tzinfo=UTC),
        whatsapp_url=url_whatsapp(pedido, numero_whatsapp(db)),
    )


# ---------- Gestión de pedidos (RF-26) ----------


def pedido_out(pedido: Pedido, modelo: type[PedidoResumenOut]) -> PedidoResumenOut:
    salida = modelo.model_validate(pedido, from_attributes=True)
    if pedido.estado == PENDIENTE:
        salida.caduca_en = salida.creado_en + PLAZO_PENDIENTE
    return salida


def obtener_pedido_o_404(db: Session, pedido_id: int) -> Pedido:
    pedido = db.get(Pedido, pedido_id, populate_existing=True)
    if pedido is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pedido no encontrado")
    return pedido


@app.get(
    "/api/pedidos",
    response_model=list[PedidoResumenOut],
    dependencies=[Depends(requiere_admin)],
)
def listar_pedidos(db: DB):
    caducar_pendientes(db)
    pedidos = db.scalars(select(Pedido).order_by(Pedido.creado_en.desc(), Pedido.id.desc()))
    return [pedido_out(p, PedidoResumenOut) for p in pedidos]


@app.get(
    "/api/pedidos/{pedido_id}",
    response_model=PedidoDetalleOut,
    dependencies=[Depends(requiere_admin)],
)
def obtener_pedido(pedido_id: IdBD, db: DB):
    caducar_pendientes(db)
    return pedido_out(obtener_pedido_o_404(db, pedido_id), PedidoDetalleOut)


@app.patch(
    "/api/pedidos/{pedido_id}",
    response_model=PedidoDetalleOut,
    dependencies=[Depends(requiere_admin)],
)
def cambiar_estado_pedido(pedido_id: IdBD, datos: CambioEstadoIn, db: DB):
    caducar_pendientes(db)  # un pendiente vencido ya no se cancela: caducó y devolvió su stock
    obtener_pedido_o_404(db, pedido_id)
    try:
        cambiar_estado(db, pedido_id, datos.estado)
    except CambioNoPermitido as err:
        raise HTTPException(status.HTTP_409_CONFLICT, str(err)) from None
    return pedido_out(obtener_pedido_o_404(db, pedido_id), PedidoDetalleOut)


@app.post(
    "/api/pedidos/{pedido_id}/anonimizar",
    response_model=PedidoDetalleOut,
    dependencies=[Depends(requiere_admin)],
)
def anonimizar_pedido(pedido_id: IdBD, db: DB):
    """Borra el nombre y el teléfono de un pedido cancelado, caducado o anterior (RF-29)."""
    caducar_pendientes(db)  # un pendiente vencido ya es `caducado` y admite el borrado
    obtener_pedido_o_404(db, pedido_id)
    try:
        anonimizar(db, pedido_id)
    except CambioNoPermitido as err:
        raise HTTPException(status.HTTP_409_CONFLICT, str(err)) from None
    return pedido_out(obtener_pedido_o_404(db, pedido_id), PedidoDetalleOut)
