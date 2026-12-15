"""Memoria persistente del asistente: notas que sobreviven entre sesiones."""

from __future__ import annotations

import datetime
import logging
from pathlib import Path

from .config import RAIZ
from .registry import herramienta, params

log = logging.getLogger(__name__)

RUTA_MEMORIA = RAIZ / "memoria.md"
_config = None


def configurar(config) -> None:
    global _config
    _config = config


def _anexar(texto: str) -> None:
    RUTA_MEMORIA.parent.mkdir(parents=True, exist_ok=True)
    marca = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    with RUTA_MEMORIA.open("a", encoding="utf-8") as f:
        f.write(f"- [{marca}] {texto}\n")


@herramienta(
    nombre="recordar",
    descripcion=(
        "Guarda una nota permanente sobre el usuario o su entorno (preferencias, rutas "
        "habituales, nombres de proyectos, cosas que pidió recordar). Úsala cuando el "
        "usuario diga 'recuerda que...' o cuando descubras un dato útil para el futuro."
    ),
    parametros=params(
        {
            "dato": {
                "type": "string",
                "description": "La nota a guardar, redactada como una frase corta y clara.",
            },
            "categoria": {
                "type": "string",
                "description": "Tema de la nota: preferencia, proyecto, ruta, persona u otro.",
            },
        },
        requeridos=["dato"],
    ),
)
def recordar(dato: str, categoria: str = "general") -> str:
    dato = " ".join(str(dato or "").split())
    if not dato:
        return "ERROR: la nota está vacía."
    _anexar(f"({categoria}) {dato}")
    return f"Nota guardada en la memoria: {dato}"


@herramienta(
    nombre="consultar_memoria",
    descripcion="Devuelve todas las notas guardadas en la memoria permanente del asistente.",
    parametros=params({}),
)
def consultar_memoria() -> str:
    try:
        if not RUTA_MEMORIA.exists():
            return "La memoria está vacía todavía."
        contenido = RUTA_MEMORIA.read_text(encoding="utf-8").strip()
        if not contenido:
            return "La memoria está vacía todavía."
        return contenido[-6000:]
    except OSError as exc:
        return f"ERROR al leer la memoria: {exc}"


@herramienta(
    nombre="olvidar_memoria",
    descripcion=(
        "Borra una nota de la memoria. Usa `texto` para localizarla: se eliminan las "
        "líneas que lo contengan."
    ),
    parametros=params(
        {"texto": {"type": "string", "description": "Fragmento de la nota a borrar."}},
        requeridos=["texto"],
    ),
    confirmar=True,
    descripcion_confirmacion="Se borrarán de la memoria las notas que contengan: {texto}",
)
def olvidar_memoria(texto: str) -> str:
    if not RUTA_MEMORIA.exists():
        return "La memoria ya está vacía."
    lineas = RUTA_MEMORIA.read_text(encoding="utf-8").splitlines(keepends=True)
    restantes = [l for l in lineas if texto.lower() not in l.lower()]
    borradas = len(lineas) - len(restantes)
    RUTA_MEMORIA.write_text("".join(restantes), encoding="utf-8")
    return f"Se borraron {borradas} nota(s) que contenían «{texto}»."
