"""RF-36. Presupuesto durable y ventanas de tráfico entre procesos de una misma SQLite."""
import logging
import math
import shutil
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from .database import engine
from .limites import PEDIDOS, identificar_cliente
from .models import CupoIntenciones, IntencionPedido

log = logging.getLogger("uvicorn.error")


@dataclass(frozen=True)
class Ventana:
    clave: int
    ip: int
    global_: int


@dataclass(frozen=True)
class Presupuesto:
    nuevas: Ventana
    consultas: Ventana
    existentes: Ventana
    diario: int
    total: int
    reserva_bytes: int


# Sin valores operativos hasta aprobar mediciones y coordinación de clientes.
presupuesto: Presupuesto | None = None
archivo_marcas = Path(engine.url.database + ".limites.db")


def ocupado():
    return HTTPException(503, "Sin capacidad. Consulta el mismo intento más tarde.",
                         headers={"Retry-After": "2"})


def reservar(db: Session, ahora: datetime):
    # El INSERT anterior ya obtuvo el bloqueo de escritura. Cualquier fallo
    # revierte también la huella, incluso en el cierre y el rechazo comercial.
    p = presupuesto
    fila = db.get(CupoIntenciones, 1)
    if not p or not fila or p.reserva_bytes <= 0:
        raise ocupado()
    dia = ahora.date().isoformat()
    if dia > fila.dia:
        fila.dia, fila.diario = dia, 0
    try:
        libre = shutil.disk_usage(Path(db.get_bind().url.database).parent).free
    except OSError:
        log.warning("RF-36: espacio libre desconocido")
        raise ocupado() from None
    if libre <= p.reserva_bytes:
        log.warning("RF-36: reserva de disco alcanzada")
        raise ocupado()
    if fila.diario >= p.diario or fila.total >= p.total:
        log.warning("RF-36: cupo agotado")
        raise ocupado()
    fila.diario += 1
    fila.total += 1
    if fila.diario * 5 >= p.diario * 4 or fila.total * 5 >= p.total * 4:
        log.warning("RF-36: cupo al 80 %% o más, día %d, total %d", fila.diario, fila.total)


def limitar(request: Request, consulta: bool):
    """La clasificación solo reserva tráfico. La decisión de alta la toma reclamar."""
    p = presupuesto
    if not p:
        raise ocupado()
    huella = request.state.huella
    with Session(engine) as db:
        existe = db.get(IntencionPedido, huella) is not None
    if existe:
        grupo, ventana = "existentes", p.existentes
    elif consulta:
        grupo, ventana = "consultas", p.consultas
    else:
        grupo, ventana = "nuevas", p.nuevas

    ip = identificar_cliente(request)
    topes = [(grupo, b"global", ventana.global_), (grupo, b"k" + huella, ventana.clave)]
    if ip is not None:
        origen = b"i" + sha256(ip.encode()).digest()
        topes.append((grupo, origen, ventana.ip))
        if request.scope["route"].path == "/api/pedidos":
            topes.append(("altas", origen, PEDIDOS.maximo))

    # Base auxiliar acotada por las ventanas globales. Consultar no obtiene
    # el bloqueo de escritura del catálogo ni modifica la historia de pedidos.
    try:
        with closing(sqlite3.connect(archivo_marcas)) as con, con:
            con.execute("BEGIN IMMEDIATE")
            con.execute("PRAGMA secure_delete=ON")
            con.execute("CREATE TABLE IF NOT EXISTS marcas (grupo TEXT, identidad BLOB, hora REAL)")
            con.execute("CREATE INDEX IF NOT EXISTS buscar ON marcas(grupo, identidad, hora)")
            con.execute("CREATE INDEX IF NOT EXISTS expirar ON marcas(hora)")
            ahora = time.time()
            con.execute("DELETE FROM marcas WHERE hora <= ?", (ahora - PEDIDOS.segundos,))
            for nombre, identidad, maximo in topes:
                if maximo <= 0:
                    raise ocupado()
                primera = con.execute(
                    "SELECT hora FROM marcas WHERE grupo=? AND identidad=? "
                    "ORDER BY hora DESC LIMIT 1 OFFSET ?", (nombre, identidad, maximo - 1)
                ).fetchone()
                if primera:
                    espera = max(1, math.ceil(primera[0] + PEDIDOS.segundos - ahora))
                    raise HTTPException(429, "Demasiadas solicitudes. Espera para reintentar.",
                                        headers={"Retry-After": str(espera)})
            con.executemany("INSERT INTO marcas VALUES (?, ?, ?)",
                            [(n, i, ahora) for n, i, _ in topes])
    except sqlite3.Error:
        raise ocupado() from None
