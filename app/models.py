from datetime import UTC, datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


class CupoIntenciones(Base):
    """Una fila, actualizada bajo el mismo bloqueo que la huella nueva."""

    __tablename__ = "cupo_intenciones"
    __table_args__ = (CheckConstraint("id = 1 AND total >= diario AND diario >= 0"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    dia: Mapped[str] = mapped_column(String(10))
    diario: Mapped[int]
    total: Mapped[int]


class Categoria(Base):
    """Categorías del catálogo (RF-11), gestionadas desde /admin."""

    __tablename__ = "categorias"

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(40), unique=True)


class Configuracion(Base):
    """Ajustes de la tienda editables desde /admin, como clave-valor (RF-14)."""

    __tablename__ = "configuracion"

    clave: Mapped[str] = mapped_column(String(50), primary_key=True)
    valor: Mapped[str] = mapped_column(String(500))


class Producto(Base):
    __tablename__ = "productos"
    __table_args__ = (
        CheckConstraint("precio > 0", name="ck_precio_positivo"),
        CheckConstraint("stock >= 0", name="ck_stock_no_negativo"),
        # AUTOINCREMENT: el id de un producto eliminado no se reutiliza (RF-20).
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120), unique=True)
    # Sin ON DELETE: una categoría con productos (activos o inactivos) no se puede borrar.
    categoria_id: Mapped[int] = mapped_column(
        ForeignKey("categorias.id", name="fk_productos_categoria_id"), index=True
    )
    # RF-35: la primera línea es el resumen; lo que sigue, la descripción completa.
    descripcion: Mapped[str] = mapped_column(String(2000))
    precio: Mapped[int] = mapped_column(Integer)  # COP, sin decimales
    stock: Mapped[int] = mapped_column(Integer, default=0)
    imagen_url: Mapped[str] = mapped_column(String(500))
    # Borrado lógico (RF-10): los inactivos no salen en la tienda, pero conservan su historial.
    activo: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())

    categoria: Mapped[Categoria] = relationship(lazy="joined")
    # Galería (RF-18): imagen_url guarda siempre la primera foto, o un placeholder si no hay.
    imagenes: Mapped[list["ProductoImagen"]] = relationship(
        order_by="ProductoImagen.orden",
        lazy="selectin",
        cascade="all, delete-orphan",
    )


class ProductoImagen(Base):
    """Fotos de un producto, en orden (RF-18). La de `orden` 0 es la principal."""

    __tablename__ = "producto_imagenes"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Sin ON DELETE: la cascada de Producto.imagenes las borra con el producto (RF-20).
    producto_id: Mapped[int] = mapped_column(
        ForeignKey("productos.id", name="fk_producto_imagenes_producto_id"), index=True
    )
    url: Mapped[str] = mapped_column(String(500))
    orden: Mapped[int] = mapped_column(Integer, default=0)


class Pedido(Base):
    __tablename__ = "pedidos"
    __table_args__ = (
        CheckConstraint(
            "estado IN ('pendiente', 'confirmado', 'entregado', 'cancelado', 'caducado', 'anterior')",
            name="ck_pedidos_estado",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    cliente: Mapped[str] = mapped_column(String(100))
    telefono: Mapped[str] = mapped_column(String(30))
    total: Mapped[int] = mapped_column(Integer)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    # Autorización de datos (RF-25). NULL en los pedidos anteriores: no se registró ninguna.
    autorizacion_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    autorizacion_version: Mapped[str | None] = mapped_column(String(20))
    # RF-26, ver app/pedidos.py. `anterior` son los pedidos previos a la migración 0009.
    estado: Mapped[str] = mapped_column(String(12), default="pendiente")
    # RF-29: cuándo se borraron el nombre y el teléfono (`anonimizar` en app/pedidos.py).
    anonimizado_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    items: Mapped[list["PedidoItem"]] = relationship(
        back_populates="pedido", cascade="all, delete-orphan"
    )


class PedidoItem(Base):
    __tablename__ = "pedido_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    pedido_id: Mapped[int] = mapped_column(ForeignKey("pedidos.id", ondelete="CASCADE"))
    producto_id: Mapped[int] = mapped_column(ForeignKey("productos.id"))
    # Copia del nombre y precio al momento de la compra: el catálogo puede cambiar después.
    nombre: Mapped[str] = mapped_column(String(120))
    precio_unitario: Mapped[int] = mapped_column(Integer)
    cantidad: Mapped[int] = mapped_column(Integer)
    subtotal: Mapped[int] = mapped_column(Integer)

    pedido: Mapped[Pedido] = relationship(back_populates="items")


class IntencionPedido(Base):
    __tablename__ = "intenciones_pedido"

    huella: Mapped[bytes] = mapped_column(primary_key=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    pedido_id: Mapped[int | None] = mapped_column(ForeignKey("pedidos.id"), unique=True)
