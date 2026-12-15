"""Arranque común: registro en archivo y punto de entrada de la aplicación."""

from __future__ import annotations

import logging
import sys
import traceback
from pathlib import Path

from .config import RAIZ


def ruta_log() -> Path:
    return RAIZ / "logs" / "nexo.log"


def configurar_logging(nivel: int = logging.INFO) -> Path:
    carpeta = RAIZ / "logs"
    try:
        carpeta.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    ruta = ruta_log()

    raiz = logging.getLogger()
    raiz.setLevel(nivel)
    for manejador in list(raiz.handlers):
        raiz.removeHandler(manejador)
    try:
        manejador = logging.FileHandler(ruta, encoding="utf-8")
        manejador.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
        )
        raiz.addHandler(manejador)
    except OSError:
        pass

    if sys.stderr is not None:
        try:
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
        consola = logging.StreamHandler()
        consola.setLevel(logging.WARNING)
        consola.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
        raiz.addHandler(consola)
    return ruta


def _identidad_windows() -> None:
    """Hace que la barra de tareas use el icono propio de Nexo."""
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Nexo.Asistente.1")
    except Exception:  # noqa: BLE001
        pass


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    ruta = configurar_logging()
    _identidad_windows()
    log = logging.getLogger("nexo")
    log.info("=== Inicio de Nexo (args=%s) ===", argv)

    if any(a in ("--cli", "-c") for a in argv):
        from .cli import main as cli_main

        return cli_main()

    try:
        from .gui import iniciar

        iniciar()
        return 0
    except Exception:
        log.exception("Fallo fatal en la interfaz gráfica")
        detalle = traceback.format_exc()
        try:
            if sys.stderr is not None:
                print("Nexo no pudo abrir la ventana. Detalle:\n" + detalle, file=sys.stderr)
            print(f"\nEl registro completo está en: {ruta}")
        except Exception:  # noqa: BLE001
            pass
        return 1
