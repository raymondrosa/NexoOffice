"""Peticiones de cambio de modo de voz hechas por el propio asistente.

El modelo no puede tocar la interfaz desde su hilo: cuando el usuario le pide
«ayúdame de intérprete», deja una solicitud aquí y la interfaz la ejecuta al
terminar el turno (así no se cortan la respuesta ni el audio a mitad).
"""

from __future__ import annotations

import logging
import threading
from typing import Callable, Optional

log = logging.getLogger(__name__)

_bloqueo = threading.Lock()
_solicitud: Optional[dict] = None
_ejecutor: Optional[Callable[[dict], None]] = None


def configurar_ejecutor(funcion: Optional[Callable[[dict], None]]) -> None:
    """La interfaz registra aquí cómo quiere enterarse de las solicitudes."""
    global _ejecutor
    _ejecutor = funcion


def solicitar_modo(tipo: str, **datos) -> dict:
    """Deja una solicitud pendiente (solo queda la última)."""
    global _solicitud
    pedido = {"tipo": str(tipo), **datos}
    with _bloqueo:
        _solicitud = pedido
    ejecutor = _ejecutor
    if ejecutor is not None:
        try:
            ejecutor(dict(pedido))
        except Exception:  # noqa: BLE001 - avisar no debe romper nada
            log.debug("El ejecutor de modos falló", exc_info=True)
    return dict(pedido)


def tomar_solicitud() -> Optional[dict]:
    """Devuelve la solicitud pendiente (y la borra)."""
    global _solicitud
    with _bloqueo:
        actual = _solicitud
        _solicitud = None
    return actual


def solicitud_pendiente() -> Optional[dict]:
    with _bloqueo:
        return dict(_solicitud) if _solicitud else None


def hay_solicitud() -> bool:
    with _bloqueo:
        return _solicitud is not None


def limpiar() -> None:
    global _solicitud
    with _bloqueo:
        _solicitud = None
