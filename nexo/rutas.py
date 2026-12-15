"""Resolución de rutas compartida por todas las herramientas."""

from __future__ import annotations

import os
from pathlib import Path

_carpeta: Path = Path.home() / "Documents"
_config = None


def configurar(config) -> None:
    """La app llama a esto al arrancar y cada vez que cambian los ajustes."""
    global _carpeta, _config
    _config = config
    try:
        _carpeta = config.carpeta_trabajo
    except Exception:  # noqa: BLE001
        _carpeta = Path.home() / "Documents"


def config_actual():
    """Devuelve el objeto Config compartido (o None si aún no se configuró)."""
    return _config


def carpeta_trabajo() -> Path:
    global _carpeta
    try:
        _carpeta.mkdir(parents=True, exist_ok=True)
    except OSError:
        _carpeta = Path.home()
    return _carpeta


def resolver(ruta, con_extension: str | None = None) -> Path:
    """Convierte lo que escribe el modelo en una ruta absoluta utilizable."""
    texto = str(ruta or "").strip().strip('"').strip("'")
    if not texto:
        p = carpeta_trabajo()
    else:
        texto = os.path.expandvars(os.path.expanduser(texto))
        p = Path(texto)
        if not p.is_absolute():
            p = carpeta_trabajo() / p
    if con_extension and p.suffix.lower() != con_extension.lower():
        p = p.with_suffix(con_extension)
    try:
        return p.resolve()
    except OSError:
        return p


def sin_sobrescribir(ruta: Path) -> Path:
    """Si el archivo existe, devuelve `nombre (2).ext`, `nombre (3).ext`, ..."""
    if not ruta.exists():
        return ruta
    carpeta = ruta.parent
    tallo, sufijo = ruta.stem, ruta.suffix
    for i in range(2, 1000):
        candidato = carpeta / f"{tallo} ({i}){sufijo}"
        if not candidato.exists():
            return candidato
    return carpeta / f"{tallo} ({os.getpid()}){sufijo}"


def asegurar_carpeta(ruta: Path) -> Path:
    destino = ruta if ruta.suffix == "" else ruta.parent
    try:
        destino.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return ruta


def tamano_legible(bytes_: float) -> str:
    for unidad in ("B", "KB", "MB", "GB", "TB"):
        if bytes_ < 1024 or unidad == "TB":
            return f"{bytes_:.0f} {unidad}" if unidad == "B" else f"{bytes_:.1f} {unidad}"
        bytes_ /= 1024
    return f"{bytes_:.1f} TB"
