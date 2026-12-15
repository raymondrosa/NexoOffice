"""Perfiles de personalidad del asistente.

Cada perfil es un archivo Markdown en `perfiles/` con su encabezado (nombre) y una
línea de descripción con `>`. El texto se añade al mensaje de sistema del agente:
así se cambia el carácter y la especialidad sin tocar el código.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .config import RAIZ

log = logging.getLogger(__name__)

CARPETA_PERFILES = RAIZ / "perfiles"


@dataclass(frozen=True)
class Perfil:
    """Un perfil listo para usar en el mensaje de sistema."""

    id: str
    nombre: str
    descripcion: str
    texto: str
    # Herramientas que este perfil no debe ofrecer al modelo (p. ej. PowerShell
    # en el perfil académico, para que no se ponga a explorar el sistema).
    herramientas_ocultas: frozenset[str] = frozenset()

    @property
    def es_general(self) -> bool:
        return not self.texto.strip() or self.id == "general"


PERFIL_GENERAL = Perfil(
    id="general",
    nombre="General (Nexo)",
    descripcion="Asistente personal sin especialidad marcada.",
    texto="",
)

_MARCA_OCULTAR = "ocultar:"


def carpeta_perfiles() -> Path:
    """Carpeta donde viven los perfiles (se crea si no existe)."""
    try:
        CARPETA_PERFILES.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return CARPETA_PERFILES


def _leer_perfil(ruta: Path) -> Optional[Perfil]:
    try:
        contenido = ruta.read_text(encoding="utf-8-sig").strip()
    except (OSError, UnicodeDecodeError) as exc:
        log.warning("No se pudo leer el perfil %s: %s", ruta.name, exc)
        return None
    if not contenido:
        return None

    lineas = contenido.splitlines()
    nombre = ruta.stem.replace("_", " ").replace("-", " ").title()
    descripcion = ""
    if lineas and lineas[0].lstrip().startswith("#"):
        nombre = lineas[0].lstrip("#").strip() or nombre
        lineas = lineas[1:]
    if lineas and lineas[0].lstrip().startswith(">"):
        descripcion = lineas[0].lstrip().lstrip(">").strip()
        lineas = lineas[1:]

    # Metadatos opcionales en comentario HTML: <!-- ocultar: a, b, c -->
    ocultas: set[str] = set()
    limpias: list[str] = []
    for linea in lineas:
        compacta = linea.strip().lower()
        if compacta.startswith("<!--") and _MARCA_OCULTAR in compacta:
            parte = compacta.split(_MARCA_OCULTAR, 1)[1]
            parte = parte.replace("-->", " ")
            ocultas.update(t.strip() for t in parte.split(",") if t.strip())
            continue
        limpias.append(linea)

    return Perfil(
        id=ruta.stem.lower(),
        nombre=nombre,
        descripcion=descripcion,
        texto="\n".join(limpias).strip(),
        herramientas_ocultas=frozenset(ocultas),
    )


def listar_perfiles() -> list[Perfil]:
    """Perfiles disponibles: primero el general y luego los archivos."""
    perfiles: list[Perfil] = [PERFIL_GENERAL]
    try:
        archivos = sorted(carpeta_perfiles().glob("*.md"), key=lambda r: r.name.lower())
    except OSError:
        return perfiles
    for ruta in archivos:
        perfil = _leer_perfil(ruta)
        if perfil is not None:
            perfiles.append(perfil)
    return perfiles


def cargar_perfil(identificador: Optional[str]) -> Perfil:
    """Devuelve el perfil pedido; si no existe, el general (nunca falla)."""
    solicitado = str(identificador or "").strip().lower()
    if not solicitado or solicitado == "general":
        return PERFIL_GENERAL
    for perfil in listar_perfiles():
        if perfil.id == solicitado:
            return perfil
    log.warning("Perfil '%s' no encontrado; se usa el general.", solicitado)
    return PERFIL_GENERAL


def texto_para_sistema(identificador: Optional[str], usuario: str = "el usuario") -> str:
    """Texto del perfil listo para insertar en el mensaje de sistema."""
    perfil = cargar_perfil(identificador)
    if perfil.es_general:
        return ""
    return perfil.texto.replace("{usuario}", usuario)
