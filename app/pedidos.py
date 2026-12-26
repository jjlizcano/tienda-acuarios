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


# RF-29: estados cuyos datos personales se pueden borrar. Un `entregado` es una venta y se conserva.
ANONIMIZABLES = (CANCELADO, CADUCADO, ANTERIOR)
DATOS_ELIMINADOS = "Datos eliminados"
MOTIVOS_SIN_ANONIMIZAR = {
    PENDIENTE: "Cancela el pedido antes de borrar sus datos",
    CONFIRMADO: "Cancela el pedido antes de borrar sus datos",
    ENTREGADO: "Es una venta: sus datos se conservan el tiempo que exija la ley",
}


class CambioNoPermitido(Exception):
    """El pedido no admite ese cambio desde su estado actual, o no alcanza el stock."""


def ahora() -> datetime:
    return datetime.now(UTC)


def _cambiar(db: Session, pedido_id: int, origen: str, nuevo: str) -> bool:
    """Cambia el estado solo si sigue siendo `origen`; False si otra petición se adelantó.

    Un pedido anonimizado (RF-29) ya no cambia de estado: confirmar un `caducado` sin datos
    del cliente daría un pedido imposible de atender.
    """
    resultado = db.execute(
        update(Pedido)
        .where(Pedido.id == pedido_id, Pedido.estado == origen, Pedido.anonimizado_en.is_(None))
        .values(estado=nuevo)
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
    if caducar_en_transaccion(db, ahora()):
        db.commit()


def caducar_en_transaccion(db: Session, instante: datetime) -> bool:
    """Reevaluar tras adquirir el escritor, sin confirmar la intención en curso."""
    limite = instante - PLAZO_PENDIENTE
    vencidos = db.scalars(
        select(Pedido.id).where(Pedido.estado == PENDIENTE, Pedido.creado_en <= limite)
    ).all()
    for pedido_id in vencidos:
        if _cambiar(db, pedido_id, PENDIENTE, CADUCADO):
            _devolver_stock(db, pedido_id)
    return bool(vencidos)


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
    actual, anonimizado = db.execute(
        select(Pedido.estado, Pedido.anonimizado_en).where(Pedido.id == pedido_id)
    ).one()
    if anonimizado is not None:
        raise CambioNoPermitido("Los datos del cliente se borraron: el pedido ya no cambia de estado")
    raise CambioNoPermitido(f"Un pedido {actual} no se puede pasar a {nuevo}")


def anonimizar(db: Session, pedido_id: int) -> None:
    """Borra el nombre y el teléfono del cliente (RF-29). Hace su propio commit.

    No toca estado, stock, total, líneas ni autorización. Como `_cambiar`, es un `UPDATE … WHERE`
    condicional: si a la vez se confirma un `caducado`, solo una de las dos peticiones cambia la fila.
    Repetirlo sobre un pedido ya anonimizado no cambia nada (ni la fecha) y no es un error.
    """
    resultado = db.execute(
        update(Pedido)
        .where(
            Pedido.id == pedido_id,
            Pedido.estado.in_(ANONIMIZABLES),
            Pedido.anonimizado_en.is_(None),
        )
        .values(cliente=DATOS_ELIMINADOS, telefono="", anonimizado_en=ahora())
    )
    if resultado.rowcount == 1:
        db.commit()
        return
    db.rollback()
    actual, anonimizado = db.execute(
        select(Pedido.estado, Pedido.anonimizado_en).where(Pedido.id == pedido_id)
    ).one()
    if anonimizado is None:
        raise CambioNoPermitido(
            MOTIVOS_SIN_ANONIMIZAR.get(actual, f"Un pedido {actual} no admite borrar sus datos")
        )
