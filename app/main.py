import secrets
from contextlib import asynccontextmanager
from typing import Annotated
from urllib.parse import quote

from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import ADMIN_TOKEN, STATIC_DIR, WHATSAPP_NUMBER
from .database import SessionLocal, get_db, normalizar
from .migraciones import migrar_bd
from .models import Categoria, Pedido, PedidoItem, Producto
from .schemas import (
    CategoriaIn,
    CategoriaOut,
    PedidoIn,
    PedidoItemOut,
    PedidoOut,
    ProductoActualizar,
    ProductoCrear,
    ProductoOut,
)
from .seed import imagen_placeholder, sembrar_productos


@asynccontextmanager
async def lifespan(_app: FastAPI):
    migrar_bd()  # alembic upgrade head: crea o actualiza el esquema sin perder datos
    with SessionLocal() as db:
        sembrar_productos(db)
    yield


app = FastAPI(title="Tienda Acuarios", version="0.1.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

DB = Annotated[Session, Depends(get_db)]


def requiere_admin(x_admin_token: Annotated[str | None, Header()] = None) -> None:
    """Protección mínima: solo se activa si la variable ADMIN_TOKEN está definida."""
    if ADMIN_TOKEN and not secrets.compare_digest(x_admin_token or "", ADMIN_TOKEN):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token de administración inválido")


def formato_cop(valor: int) -> str:
    return f"${valor:,}".replace(",", ".")


# ---------- Páginas ----------


@app.get("/", include_in_schema=False)
def pagina_tienda() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/admin", include_in_schema=False)
def pagina_admin() -> FileResponse:
    return FileResponse(STATIC_DIR / "admin.html")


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
def renombrar_categoria(categoria_id: int, datos: CategoriaIn, db: DB):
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
def eliminar_categoria(categoria_id: int, db: DB) -> None:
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
    db: DB,
    categoria: str | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    incluir_inactivos: bool = False,
    x_admin_token: Annotated[str | None, Header()] = None,
):
    """Catálogo público: solo productos activos. El panel de admin pide también los inactivos.

    `categoria` filtra por el nombre de la categoría.
    """
    consulta = (
        select(Producto)
        .join(Producto.categoria)
        .order_by(Categoria.nombre, Producto.nombre)
    )
    if incluir_inactivos:
        requiere_admin(x_admin_token)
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
    valores["imagen_url"] = valores["imagen_url"] or imagen_placeholder(datos.nombre)
    producto = Producto(**valores)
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
def actualizar_producto(producto_id: int, cambios: ProductoActualizar, db: DB):
    producto = db.get(Producto, producto_id)
    if producto is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Producto no encontrado")
    exigir_categoria_existente(db, cambios.categoria_id)
    for campo, valor in cambios.model_dump(exclude_unset=True).items():
        if valor is None:
            continue  # ningún campo del producto admite nulos
        setattr(producto, campo, valor)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Ya existe un producto con ese nombre")
    db.refresh(producto)  # la relación categoria puede haber cambiado
    return producto


@app.delete(
    "/api/productos/{producto_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(requiere_admin)],
)
def eliminar_producto(producto_id: int, db: DB) -> None:
    """Borrado lógico: el producto deja de verse en la tienda, pero los pedidos lo conservan.

    Se reactiva con `PATCH /api/productos/{id}` y `{"activo": true}`.
    """
    producto = db.get(Producto, producto_id)
    if producto is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Producto no encontrado")
    producto.activo = False
    db.commit()


# ---------- Pedidos ----------


def url_whatsapp(pedido: Pedido) -> str:
    lineas = [
        f"*Nuevo pedido #{pedido.id}* 🐠",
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
    return f"https://wa.me/{WHATSAPP_NUMBER}?text={quote(chr(10).join(lineas))}"


@app.post("/api/pedidos", response_model=PedidoOut, status_code=status.HTTP_201_CREATED)
def crear_pedido(datos: PedidoIn, db: DB):
    # Agrupa líneas repetidas del mismo producto.
    cantidades: dict[int, int] = {}
    for item in datos.items:
        cantidades[item.producto_id] = cantidades.get(item.producto_id, 0) + item.cantidad

    productos = {
        p.id: p for p in db.scalars(select(Producto).where(Producto.id.in_(cantidades)))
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
    pedido = Pedido(cliente=datos.cliente, telefono=datos.telefono, total=0)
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
        db.rollback()
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"Stock insuficiente: {', '.join(sin_stock)}"
        )

    db.add(pedido)
    db.commit()

    return PedidoOut(
        id=pedido.id,
        cliente=pedido.cliente,
        telefono=pedido.telefono,
        items=[PedidoItemOut.model_validate(i) for i in pedido.items],
        total=pedido.total,
        creado_en=pedido.creado_en,
        whatsapp_url=url_whatsapp(pedido),
    )
