"""Memoria persistente: notas compartidas y notas propias de cada asistente.

- ``memoria.md``: notas compartidas por toda la oficina (lo que ya existía).
- ``memorias/<id>.md``: memoria propia de cada agente (MisterBot, ABET, tus
  colaboradores…). Así cada asistente recuerda sus preferencias y proyectos sin
  mezclarlos con los de otro.
- Además de la herramienta ``recordar``, la app puede extraer y guardar
  automáticamente datos duraderos al terminar cada turno.
"""

from __future__ import annotations

import datetime
import json
import logging
import re
from pathlib import Path

from .config import RAIZ
from .registry import herramienta, params

log = logging.getLogger(__name__)

RUTA_MEMORIA = RAIZ / "memoria.md"
DIR_MEMORIAS = RAIZ / "memorias"
_config = None
_agente_actual = "nexo"


def configurar(config) -> None:
    global _config
    _config = config


def configurar_agente(agente_id: str) -> None:
    """Fija el asistente en cuyo nombre se guardarán las notas."""
    global _agente_actual
    _agente_actual = _seguro(agente_id or "nexo")


def agente_actual() -> str:
    return _agente_actual


def _seguro(identificador: str) -> str:
    limpio = re.sub(r"[^A-Za-z0-9_\-]", "_", str(identificador or "").strip())
    return limpio or "nexo"


def ruta_agente(agente_id: str | None = None) -> Path:
    return DIR_MEMORIAS / f"{_seguro(agente_id or _agente_actual)}.md"


def _anexar(texto: str, ruta: Path | None = None, marca: str = "") -> None:
    destino = ruta or RUTA_MEMORIA
    destino.parent.mkdir(parents=True, exist_ok=True)
    fecha = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    etiqueta = f"[{fecha}{' · ' + marca if marca else ''}]"
    with destino.open("a", encoding="utf-8") as f:
        f.write(f"- {etiqueta} {texto}\n")


def _leer_archivo(ruta: Path, limite: int = 3000) -> str:
    try:
        if ruta.exists():
            return ruta.read_text(encoding="utf-8").strip()[-limite:]
    except OSError:
        pass
    return ""


def leer_compartida(limite: int = 3000) -> str:
    return _leer_archivo(RUTA_MEMORIA, limite)


def leer_agente(agente_id: str | None = None, limite: int = 3000) -> str:
    return _leer_archivo(ruta_agente(agente_id), limite)


def leer_para(
    agente_id: str | None = None,
    limite_agente: int = 3000,
    limite_compartida: int = 2000,
) -> str:
    """Texto para el mensaje de sistema: notas del agente + notas compartidas."""
    partes: list[str] = []
    propio = leer_agente(agente_id, limite_agente)
    if propio:
        partes.append("Notas de este asistente:\n" + propio)
    compartido = leer_compartida(limite_compartida)
    if compartido:
        partes.append("Notas compartidas de la oficina:\n" + compartido)
    return "\n\n".join(partes)


def limpiar_agente(agente_id: str | None = None) -> bool:
    ruta = ruta_agente(agente_id)
    try:
        if ruta.exists():
            ruta.unlink()
            return True
    except OSError:
        log.warning("No se pudo borrar la memoria de %s", agente_id)
    return False


def guardar_hechos(hechos: list[str], agente_id: str | None = None) -> int:
    """Añade hechos duraderos a la memoria del agente, sin duplicados."""
    actual = ruta_agente(agente_id)
    existente = _leer_archivo(actual, 60000).lower()
    guardados = 0
    for hecho in hechos or []:
        dato = " ".join(str(hecho or "").split())
        if len(dato) < 4 or len(dato) > 300:
            continue
        if dato.lower() in existente:
            continue
        _anexar(dato, ruta=actual, marca="auto")
        existente += "\n" + dato.lower()
        guardados += 1
        if guardados >= 3:
            break
    return guardados


def extraer_hechos(texto_usuario: str, respuesta: str, config=None, cliente=None) -> list[str]:
    """Pide al modelo que extraiga datos duraderos del turno (JSON)."""
    try:
        if cliente is None:
            from .llm import ClienteLLM

            cliente = ClienteLLM(config)
        sistema = (
            "Eres el archivista de memoria de un asistente personal. A partir del turno, "
            "extrae SOLO datos duraderos y útiles para futuras conversaciones sobre el "
            "usuario o su entorno: nombre, rol, preferencias, proyectos, rutas, decisiones "
            "estables. No guardes saludos, preguntas, contenido temporal ni lo que el "
            "asistente dijo por su cuenta. Responde SOLO con JSON válido, sin texto extra: "
            '{"hechos": ["frase corta", ...]}. Si no hay nada duradero, {"hechos": []}. '
            "Máximo 3 hechos, en español, cada uno de una frase."
        )
        contenido = (
            "Mensaje del usuario:\n"
            + str(texto_usuario or "")[:1500]
            + "\n\nRespuesta del asistente:\n"
            + str(respuesta or "")[:1200]
        )
        respuesta_llm = cliente.conversar(
            [
                {"role": "system", "content": sistema},
                {"role": "user", "content": contenido},
            ],
            herramientas=None,
            max_tokens=300,
        )
        texto = str((respuesta_llm or {}).get("contenido") or "").strip()
    except Exception as exc:  # noqa: BLE001 - la memoria nunca debe romper el turno
        log.debug("No se pudieron extraer hechos de memoria: %s", exc)
        return []

    texto = re.sub(r"^```(?:json)?\s*|\s*```$", "", texto, flags=re.I | re.S)
    datos = None
    try:
        datos = json.loads(texto)
    except (json.JSONDecodeError, TypeError):
        inicio, fin = texto.find("{"), texto.rfind("}")
        if inicio != -1 and fin > inicio:
            try:
                datos = json.loads(texto[inicio : fin + 1])
            except (json.JSONDecodeError, TypeError):
                datos = None
    if isinstance(datos, dict):
        hechos = datos.get("hechos") or datos.get("facts") or []
    elif isinstance(datos, list):
        hechos = datos
    else:
        hechos = []
    if isinstance(hechos, str):
        hechos = [hechos]
    limpios: list[str] = []
    for hecho in hechos or []:
        dato = " ".join(str(hecho or "").split())
        if dato and dato not in limpios:
            limpios.append(dato)
    return limpios[:3]


# ----------------------------------------------------------------------
#  Herramientas que usa el modelo
# ----------------------------------------------------------------------
@herramienta(
    nombre="recordar",
    descripcion=(
        "Guarda una nota permanente en la memoria de ESTE asistente (preferencias, rutas "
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
    _anexar(f"({categoria}) {dato}", ruta=ruta_agente(_agente_actual))
    return f"Nota guardada en la memoria de este asistente ({_agente_actual}): {dato}"


@herramienta(
    nombre="consultar_memoria",
    descripcion="Devuelve las notas guardadas en la memoria de este asistente y la compartida.",
    parametros=params({}),
)
def consultar_memoria() -> str:
    contenido = leer_para(_agente_actual, limite_agente=6000, limite_compartida=6000)
    return contenido or "La memoria está vacía todavía."


@herramienta(
    nombre="olvidar_memoria",
    descripcion=(
        "Borra una nota de la memoria. Usa `texto` para localizarla: se eliminan las "
        "líneas que lo contengan (del asistente actual y de la memoria compartida)."
    ),
    parametros=params(
        {"texto": {"type": "string", "description": "Fragmento de la nota a borrar."}},
        requeridos=["texto"],
    ),
    confirmar=True,
    descripcion_confirmacion="Se borrarán de la memoria las notas que contengan: {texto}",
)
def olvidar_memoria(texto: str) -> str:
    buscado = str(texto or "").lower()
    borradas = 0
    for ruta in (ruta_agente(_agente_actual), RUTA_MEMORIA):
        if not ruta.exists():
            continue
        lineas = ruta.read_text(encoding="utf-8").splitlines(keepends=True)
        restantes = [linea for linea in lineas if buscado not in linea.lower()]
        borradas += len(lineas) - len(restantes)
        try:
            ruta.write_text("".join(restantes), encoding="utf-8")
        except OSError:
            log.warning("No se pudo escribir la memoria %s", ruta)
    if borradas == 0:
        return "No encontré notas que contengan ese texto."
    return f"Se borraron {borradas} nota(s) que contenían «{texto}»."
