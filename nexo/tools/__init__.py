"""Carga de los módulos de herramientas registrados."""

from __future__ import annotations

import importlib
import logging

log = logging.getLogger(__name__)

# Módulos dentro de este paquete (nexo.tools.<nombre>)
MODULOS = ("archivos", "sistema", "web", "office", "modo_voz", "vision")
# Módulos que viven fuera del paquete y también registran herramientas
MODULOS_EXTERNOS = ("nexo.memoria",)

_cargadas: set[str] = set()


def cargar_todas(forzar: bool = False) -> list[str]:
    """Importa los módulos de herramientas. Devuelve la lista de módulos fallidos.

    Un módulo que falla al importar no rompe la app: se registra el aviso y sigue.
    """
    fallidos: list[str] = []
    for nombre in MODULOS:
        if nombre in _cargadas and not forzar:
            continue
        try:
            importlib.import_module(f".{nombre}", __name__)
            _cargadas.add(nombre)
        except Exception as exc:  # noqa: BLE001 - nunca tumbes la app por un módulo
            fallidos.append(nombre)
            log.warning("No se pudo cargar el módulo de herramientas '%s': %s", nombre, exc)

    for ruta in MODULOS_EXTERNOS:
        if ruta in _cargadas and not forzar:
            continue
        try:
            importlib.import_module(ruta)
            _cargadas.add(ruta)
        except Exception as exc:  # noqa: BLE001
            fallidos.append(ruta)
            log.warning("No se pudo cargar el módulo '%s': %s", ruta, exc)
    return fallidos
