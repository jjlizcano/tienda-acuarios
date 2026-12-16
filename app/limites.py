"""Límites de frecuencia en memoria contra el abuso (RF-27).

El estado es de este proceso: se reinicia con la app y no se comparte entre varios procesos.
"""

import ipaddress
import logging
import math
import threading
import time
from collections import deque

from fastapi import HTTPException, Request, status

log = logging.getLogger("uvicorn.error")

# Redes desde las que puede llegar un proxy propio (Docker, la misma máquina o la red local).
REDES_PRIVADAS = tuple(
    ipaddress.ip_network(red)
    for red in ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "::1/128", "fc00::/7")
)
MAX_CLAVES = 10_000  # tope de memoria: al superarlo se descartan las claves más antiguas


class Limite:
    """Ventana deslizante: como máximo `maximo` anotaciones cada `segundos` por clave."""

    def __init__(self, maximo: int, segundos: int, reloj=time.monotonic):
        self.maximo = maximo
        self.segundos = segundos
        self.reloj = reloj
        self._marcas: dict[str, deque[float]] = {}
        self._candado = threading.Lock()

    def _espera(self, clave: str, ahora: float) -> int:
        marcas = self._marcas.get(clave)
        if marcas is None:
            return 0
        while marcas and marcas[0] <= ahora - self.segundos:
            marcas.popleft()
        if not marcas:
            del self._marcas[clave]
            return 0
        if len(marcas) < self.maximo:
            return 0
        return max(1, math.ceil(marcas[0] + self.segundos - ahora))

    def espera(self, clave: str) -> int:
        """Segundos que faltan para admitir otra anotación; 0 si hay cupo."""
        with self._candado:
            return self._espera(clave, self.reloj())

    def anotar(self, clave: str) -> int:
        """Anota si hay cupo y devuelve 0; si no, no anota y devuelve los segundos de espera."""
        with self._candado:
            ahora = self.reloj()
            if espera := self._espera(clave, ahora):
                return espera
            if clave not in self._marcas and len(self._marcas) >= MAX_CLAVES:
                del self._marcas[next(iter(self._marcas))]
            self._marcas.setdefault(clave, deque()).append(ahora)
            return 0

    def vaciar(self) -> None:
        with self._candado:
            self._marcas.clear()


# Holgados a propósito: con CGNAT, muchos clientes de datos móviles comparten una IP.
PEDIDOS = Limite(maximo=20, segundos=10 * 60)
TOKEN_FALLIDO = Limite(maximo=10, segundos=15 * 60)

_aviso_proxy_dado = False


def _es_privada(host: str) -> bool:
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return any(ip in red for red in REDES_PRIVADAS)


def identificar_cliente(request: Request) -> str | None:
    """IP por la que limitar, o None si no se puede distinguir a un cliente de otro.

    La identidad es siempre `request.client`, que uvicorn solo cambia por la de `X-Forwarded-For`
    si quien conecta está en FORWARDED_ALLOW_IPS. La cabecera solo se mira para detectar un proxy
    sin declarar: entonces todos los clientes traen la IP del proxy y limitarla bloquearía la tienda.
    """
    global _aviso_proxy_dado
    host = request.client.host if request.client else ""
    reenviados = [
        parte.strip()
        for valor in request.headers.getlist("x-forwarded-for")
        for parte in valor.split(",")
    ]
    if reenviados and _es_privada(host) and host not in reenviados:
        if not _aviso_proxy_dado:
            _aviso_proxy_dado = True
            log.warning(
                "Límites por IP desactivados: llega X-Forwarded-For desde %s, que no está en "
                "FORWARDED_ALLOW_IPS. Declara ahí la red del proxy.",
                host,
            )
        return None
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return host
    # En IPv6 un solo abonado suele tener un /64 entero.
    return str(ipaddress.ip_network(f"{ip}/64", strict=False)) if ip.version == 6 else host


def _demasiados(mensaje: str, espera: int) -> HTTPException:
    minutos = math.ceil(espera / 60)
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        f"{mensaje} Espera {minutos} minuto{'s' if minutos != 1 else ''} e inténtalo de nuevo.",
        headers={"Retry-After": str(espera)},
    )


def limitar_pedidos(request: Request) -> None:
    cliente = identificar_cliente(request)
    if cliente is not None and (espera := PEDIDOS.anotar(cliente)):
        raise _demasiados("Se hicieron demasiados pedidos desde tu conexión.", espera)


def comprobar_token(request: Request, correcto: bool, enviado: bool) -> None:
    """429 si la IP agotó sus intentos fallidos, aunque ahora acierte; anota los fallos."""
    cliente = identificar_cliente(request)
    if cliente is None or not enviado:
        return
    espera = TOKEN_FALLIDO.espera(cliente) if correcto else TOKEN_FALLIDO.anotar(cliente)
    if espera:
        raise _demasiados("Demasiados intentos con un token incorrecto.", espera)
