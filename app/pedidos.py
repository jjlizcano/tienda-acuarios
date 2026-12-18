"""Estados de los pedidos, caducidad y devolución del stock (RF-26).

Todo cambio de estado es un `UPDATE … WHERE estado IN (…)`: solo quien cambia la fila mueve el stock,
en la misma transacción. Así una cancelación y la caducidad a la vez devuelven el stock una sola vez.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .models import Pedido, PedidoItem, Producto

PLAZO_PENDIENTE = timedelta(hours=12)

PENDIENTE = "pendiente"
CONFIRMADO = "confirmado"
ENTREGADO = "entregado"
CANCELADO = "cancelado"
CADUCADO = "caducado"
ANTERIOR = "anterior"  # pedidos previos a la migración 0009: no caducan ni mueven stock
ESTADOS = (PENDIENTE, CONFIRMADO, ENTREGADO, CANCELADO, CADUCADO, ANTERIOR)

# Desde qué estados se puede pedir cada cambio. `caducado` solo lo pone la caducidad.
ORIGENES = {
    CONFIRMADO: (PENDIENTE, CADUCADO),
    ENTREGADO: (CONFIRMADO,),
    CANCELADO: (PENDIENTE, CONFIRMADO),
}


class CambioNoPermitido(Exception):
    """El pedido no admite ese cambio desde su estado actual, o no alcanza el stock."""


def ahora() -> datetime:
    return datetime.now(UTC)


def _cambiar(db: Session, pedido_id: int, origen: str, nuevo: str) -> bool:
    """Cambia el estado solo si sigue siendo `origen`; False si otra petición se adelantó."""
    resultado = db.execute(
        update(Pedido).where(Pedido.id == pedido_id, Pedido.estado == origen).values(estado=nuevo)
    )
    return resultado.rowcount == 1


def _lineas(db: Session, pedido_id: int) -> list[tuple[int, str, int]]:
    consulta = select(PedidoItem.producto_id, PedidoItem.nombre, PedidoItem.cantidad).where(
        PedidoItem.pedido_id == pedido_id
    )
    return [tuple(fila) for fila in db.execute(consulta)]


def _devolver_stock(db: Session, pedido_id: int) -> None:
    for producto_id, _nombre, cantidad in _lineas(db, pedido_id):
        db.execute(update(Producto).where(Producto.id == producto_id).values(stock=Producto.stock + cantidad))


def _reservar_stock(db: Session, pedido_id: int) -> None:
    """Todo o nada: quien llama revierte la transacción si salta CambioNoPermitido."""
    faltan = []
    for producto_id, nombre, cantidad in _lineas(db, pedido_id):
        resultado = db.execute(
            update(Producto)
            .where(Producto.id == producto_id, Producto.stock >= cantidad)
            .values(stock=Producto.stock - cantidad)
        )
        if resultado.rowcount != 1:
            disponibles = db.scalar(select(Producto.stock).where(Producto.id == producto_id))
            faltan.append(f"{nombre} (pedidas: {cantidad}, disponibles: {disponibles})")
    if faltan:
        raise CambioNoPermitido(f"Stock insuficiente para confirmar el pedido: {', '.join(faltan)}")


def caducar_pendientes(db: Session) -> None:
    """Pasa a `caducado` los pendientes con 12 h o más y devuelve su stock. Hace su propio commit."""
    limite = ahora() - PLAZO_PENDIENTE
    vencidos = db.scalars(
        select(Pedido.id).where(Pedido.estado == PENDIENTE, Pedido.creado_en <= limite)
    ).all()
    if not vencidos:  # sin escrituras: consultar el catálogo no bloquea la BD
        return
    for pedido_id in vencidos:
        if _cambiar(db, pedido_id, PENDIENTE, CADUCADO):
            _devolver_stock(db, pedido_id)
    db.commit()


def cambiar_estado(db: Session, pedido_id: int, nuevo: str) -> None:
    """Aplica un cambio pedido desde /admin y mueve el stock que corresponda. Hace su propio commit."""
    for origen in ORIGENES[nuevo]:
        if not _cambiar(db, pedido_id, origen, nuevo):
            continue
        try:
            if nuevo == CANCELADO:
                _devolver_stock(db, pedido_id)
            elif origen == CADUCADO:
                _reservar_stock(db, pedido_id)
        except CambioNoPermitido:
            db.rollback()
            raise
        db.commit()
        return
    db.rollback()
    actual = db.scalar(select(Pedido.estado).where(Pedido.id == pedido_id))
    raise CambioNoPermitido(f"Un pedido {actual} no se puede pasar a {nuevo}")
