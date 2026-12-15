"""Modo consola de Nexo: sirve para probar y como respaldo si la ventana falla."""

from __future__ import annotations

import logging
import sys

from . import registry, rutas
from .agent import Agente
from .config import Config

log = logging.getLogger(__name__)

AYUDA = """Comandos disponibles:
  /ayuda     muestra esta ayuda
  /limpiar   borra el contexto de la conversación
  /herramientas  lista las herramientas disponibles
  /salir     cierra el asistente
"""


def _confirmador(nombre: str, resumen: str) -> bool:
    print(f"\n  ┌─ Permiso requerido: {nombre}")
    for linea in (resumen or "").splitlines():
        print(f"  │ {linea}")
    print("  └─ ¿Permitir esta acción? [s/N] ", end="", flush=True)
    try:
        return input().strip().lower() in ("s", "si", "sí", "y", "yes")
    except (EOFError, KeyboardInterrupt):
        return False


def main() -> int:
    config = Config.cargar()
    rutas.configurar(config)
    nombre = config.nombre_asistente or "Nexo"

    def emitir(tipo: str, datos=None) -> None:
        if tipo == "herramienta":
            resumen = datos.get("resumen", "") if isinstance(datos, dict) else ""
            print(f"  ⚙ {datos.get('nombre', '?') if isinstance(datos, dict) else '?'}  {resumen}")
        elif tipo == "resultado":
            print(f"    ↳ {str(datos.get('resumen', ''))[:200]}")
        elif tipo == "error":
            print(f"\n⚠ {datos}")
        elif tipo == "estado":
            print(f"\r  {datos}…" + " " * 30, end="", flush=True)

    agente = Agente(config, emit=emitir)
    registry.set_confirmador(_confirmador if config.confirmar_acciones else None)

    print(f"\n{nombre} en modo consola. {len(registry.todas())} herramientas cargadas.")
    if not config.tiene_clave:
        print("AVISO: falta la clave API. Edita config.json o usa la interfaz gráfica (Ajustes).")
    print("Escribe /ayuda para ver los comandos.\n")

    while True:
        try:
            entrada = input("Tú › ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nHasta luego.")
            return 0
        if not entrada:
            continue
        if entrada.lower() in ("/salir", "/exit", "/quit"):
            print("Hasta luego.")
            return 0
        if entrada.lower() == "/ayuda":
            print(AYUDA)
            continue
        if entrada.lower() == "/limpiar":
            agente.limpiar()
            print("Contexto borrado.\n")
            continue
        if entrada.lower() == "/herramientas":
            for h in sorted(registry.todas(), key=lambda x: x.nombre):
                marca = " [pide permiso]" if h.confirmar else ""
                print(f"  · {h.nombre}{marca}: {h.descripcion[:90]}")
            print()
            continue

        print()
        texto = agente.responder(entrada)
        if not texto:
            print(f"  (sin respuesta de texto)\n")
        print()


if __name__ == "__main__":
    sys.exit(main())
