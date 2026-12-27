"""RF-36. Protocolo opcional hasta el corte coordinado."""

import hashlib
import os
import sqlite3
from collections.abc import Mapping
from datetime import UTC, datetime
from enum import Enum, auto
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as ErrorHTTP

from . import capacidad, pedidos
from .limites import limitar_pedidos
from .models import IntencionPedido, Pedido
from .schemas import PedidoIn, PedidoOut


class Fase(Enum):
    TRADICIONAL = auto()
    ENSAYO_OPCIONAL = auto()
    PAUSA_PREVIA = auto()
    PAUSA = auto()
    OBLIGATORIA = auto()
    TIENDA = auto()


def configuracion_inicial(entorno: Mapping[str, str]) -> tuple[Fase, capacidad.Presupuesto | None]:
    valores = {k: v for k, v in entorno.items() if k.startswith("PEDIDOS_V1_")}
    if not valores:
        return Fase.TRADICIONAL, None

    permitidas = (Fase.PAUSA_PREVIA, Fase.OBLIGATORIA, Fase.TIENDA, Fase.PAUSA)
    nombre = valores.pop("PEDIDOS_V1_FASE", None)
    if nombre not in {f.name for f in permitidas}:
        raise ValueError("PEDIDOS_V1_FASE ausente o no permitida")

    def limite(campo: str) -> int:
        variable = "PEDIDOS_V1_" + campo
        valor = valores.pop(variable, "")
        if not (1 <= len(valor) <= 19 and valor.isascii() and valor.isdecimal()
                and 0 < int(valor) < 2**63):
            raise ValueError(f"{variable} ausente o fuera de rango")
        return int(valor)

    def ventana(grupo: str) -> capacidad.Ventana:
        return capacidad.Ventana(limite(grupo + "_CLAVE"), limite(grupo + "_IP"),
                                 limite(grupo + "_GLOBAL"))

    presupuesto = capacidad.Presupuesto(
        nuevas=ventana("NUEVAS"), consultas=ventana("CONSULTAS"),
        existentes=ventana("EXISTENTES"), diario=limite("DIARIO"),
        total=limite("TOTAL"), reserva_bytes=limite("RESERVA_BYTES"),
    )
    if valores:
        raise ValueError("Variable PEDIDOS_V1_ desconocida")
    return Fase[nombre], presupuesto


fase, capacidad.presupuesto = configuracion_inicial(os.environ)


def controlar_entrada(request: Request):
    # Durante la transición se conserva exactamente el contador anterior.
    if fase in (Fase.TRADICIONAL, Fase.ENSAYO_OPCIONAL) or request.scope["route"].path == "/api/pedidos":
        limitar_pedidos(request)
    if fase in (Fase.PAUSA_PREVIA, Fase.PAUSA) and not request.url.path.endswith("/consultar"):
        if fase == Fase.PAUSA_PREVIA or request.url.path.endswith("/cerrar"):
            raise capacidad.ocupado()
        request.state.solo_recuperar = True


class EstadoIntento(BaseModel):
    version: Literal[1] = 1
    referencia: str
    estado: Literal["ausente", "cerrada", "creada"]
    recuperable: bool = False
    vence_en: datetime | None = None


class PedidoV1(PedidoOut, EstadoIntento):
    estado: Literal["creada"] = "creada"
    recuperable: Literal[True] = True
    vence_en: datetime
    repetido: bool


class RechazoTradicional(BaseModel):
    detail: str


class Rechazo(EstadoIntento):
    estado: Literal["cerrada"] = "cerrada"
    detail: str = "No se pudo reservar la cesta. Revisa los productos y las cantidades."


def _uuid(valor: str | None) -> UUID:
    try:
        clave = UUID(valor or "")
        if clave.version == 4 and str(clave) == valor:
            return clave
    except ValueError:
        pass
    raise HTTPException(422, "Se requiere una UUIDv4 canónica. Recarga la tienda.")


def protocolo_opcional(
    request: Request,
    clave: str | None = Header(None, alias="Idempotency-Key"),
    version: str | None = Header(None, alias="X-Pedido-Version"),
    referencia: str | None = Header(None, alias="X-Pedido-Referencia"),
) -> None:
    if clave is version is referencia is None:
        if getattr(request.state, "solo_recuperar", False):
            raise capacidad.ocupado()
        if fase not in (Fase.TRADICIONAL, Fase.ENSAYO_OPCIONAL):
            raise HTTPException(422, "Recarga la tienda. Si perdiste una respuesta anterior, "
                                     "verifica la compra con la tienda antes de repetirla.")
        return
    protocolo(request, clave, version, referencia)


def protocolo(
    request: Request,
    clave: str = Header(alias="Idempotency-Key"),
    version: str = Header(alias="X-Pedido-Version"),
    referencia: str = Header(alias="X-Pedido-Referencia"),
) -> None:
    nombres = ("Idempotency-Key", "X-Pedido-Version", "X-Pedido-Referencia")
    if version != "1" or any(len(request.headers.getlist(n)) != 1 for n in nombres):
        raise HTTPException(422, "Faltan cabeceras de pedido v1 o están repetidas. Recarga la tienda.")
    identificador = _uuid(clave)
    if _uuid(referencia) == identificador:
        raise HTTPException(422, "Usa una referencia independiente de la clave.")
    if fase == Fase.TRADICIONAL:
        raise HTTPException(403, "El protocolo de pedidos v1 todavía no está disponible.")
    request.state.referencia = referencia
    request.state.huella = hashlib.sha256(identificador.bytes).digest()
    capacidad.limitar(request, request.url.path.endswith("/consultar"))


class RutaPrivada(APIRoute):
    """Incluye fallos de validación, serialización y commit sin propagar parámetros al log."""

    def get_route_handler(self):
        ejecutar = super().get_route_handler()

        async def responder(request: Request):
            try:
                respuesta = await ejecutar(request)
            except RequestValidationError as exc:
                errores = [
                    {k: e[k] for k in ("type", "loc", "msg")} for e in exc.errors()
                ]
                respuesta = JSONResponse({"detail": errores}, 422)
            except ErrorHTTP as exc:
                respuesta = JSONResponse({"detail": exc.detail}, exc.status_code, headers=exc.headers)
            except OperationalError as exc:
                codigo = getattr(exc.orig, "sqlite_errorcode", 0) & 255
                if codigo in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED, sqlite3.SQLITE_FULL):
                    respuesta = JSONResponse(
                        {"detail": "Servicio ocupado. Consulta el mismo intento."},
                        503, headers={"Retry-After": "2"},
                    )
                else:
                    respuesta = error_interno()
            except Exception:
                respuesta = error_interno()
            respuesta.headers["Cache-Control"] = "no-store"
            if hasattr(request.state, "referencia"):
                respuesta.headers["X-Pedido-Version"] = "1"
                respuesta.headers["X-Pedido-Referencia"] = request.state.referencia
            return respuesta

        return responder


def error_interno():
    return JSONResponse({"detail": "No se pudo verificar el resultado del pedido."}, 500)


rutas = APIRouter(
    prefix="/api/pedidos", route_class=RutaPrivada,
    dependencies=[Depends(controlar_entrada)],
    responses={
        403: {"description": "Protocolo v1 deshabilitado durante la transición"},
        422: {"description": "Solicitud o cabeceras inválidas"},
        429: {"description": "Límite de solicitudes. Respetar Retry-After"},
        503: {"description": "Resultado incierto. Consultar tras Retry-After"},
    },
)


def reclamar(db: Session, huella: bytes) -> tuple[IntencionPedido, bool]:
    # Primer SQL de la sesión. Incluso el conflicto serializa con los demás escritores.
    alta = db.execute(
        insert(IntencionPedido).values(huella=huella, creado_en=pedidos.ahora())
        .on_conflict_do_nothing(index_elements=[IntencionPedido.huella])
    )
    instante = pedidos.ahora()
    if alta.rowcount:
        capacidad.reservar(db, instante)
    pedidos.caducar_en_transaccion(db, instante)
    intento = db.get_one(IntencionPedido, huella)
    if alta.rowcount:
        intento.creado_en = instante
    return intento, bool(alta.rowcount)


def vencimiento(creado: datetime) -> datetime:
    return creado.replace(tzinfo=UTC) + pedidos.PLAZO_PENDIENTE


def estado_actual(db: Session, request: Request) -> EstadoIntento:
    # Una sola instantánea, sin cargar datos personales ni ejecutar la caducidad.
    fila = db.execute(
        select(IntencionPedido.pedido_id, Pedido.estado, Pedido.creado_en)
        .outerjoin(Pedido).where(IntencionPedido.huella == request.state.huella)
    ).one_or_none()
    referencia = request.state.referencia
    if fila is None or fila.pedido_id is None:
        return EstadoIntento(referencia=referencia, estado="ausente" if fila is None else "cerrada")
    vence = vencimiento(fila.creado_en)
    vigente = fila.estado == pedidos.PENDIENTE and pedidos.ahora() < vence
    return EstadoIntento(
        referencia=referencia, estado="creada", recuperable=vigente,
        vence_en=vence if vigente else None,
    )


def cantidades(datos: PedidoIn) -> dict[int, int]:
    total = {}
    for item in datos.items:
        total[item.producto_id] = total.get(item.producto_id, 0) + item.cantidad
    return total


def recuperar_en_pausa(db: Session, huella: bytes, datos: PedidoIn) -> Pedido:
    # sqlite3 en modo legado no abre una instantánea al ejecutar SELECT.
    # Leer huella, pedido y líneas sin reclamar, caducar ni ajustar stock.
    db.connection().exec_driver_sql("BEGIN")
    intento = db.get(IntencionPedido, huella)
    if intento is None:
        raise capacidad.ocupado()
    return recuperar(db, intento, datos)


def recuperar(db: Session, intento: IntencionPedido, datos: PedidoIn) -> Pedido:
    pedido = db.get(Pedido, intento.pedido_id) if intento.pedido_id is not None else None
    if (
        pedido is None or pedido.estado != pedidos.PENDIENTE
        or pedidos.ahora() >= vencimiento(pedido.creado_en)
        or pedido.cliente != datos.cliente or pedido.telefono != datos.telefono
        or cantidades(datos) != {i.producto_id: i.cantidad for i in pedido.items}
    ):
        raise HTTPException(409, "No se puede recuperar el pedido. Consulta el intento o contacta con la tienda.")
    return pedido
