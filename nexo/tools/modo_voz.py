"""Herramientas para que Nexo cambie de modo de voz por petición natural.

Permiten decir «Nexo, ayúdame de intérprete» en lugar de buscar un botón: el
modelo reconoce la intención y activa el modo.
"""

from __future__ import annotations

import logging

from .. import modos
from ..registry import herramienta, params

log = logging.getLogger(__name__)

IDIOMAS_VALIDOS = {"es": "Español", "en": "Inglés"}


@herramienta(
    nombre="interpretar_conversacion",
    descripcion=(
        "Activa el modo intérprete para TRADUCIR en vivo una conversación entre dos personas "
        "(solo español e inglés). Úsala solo si piden traducir o hacer de intérprete. "
        "Para tomar apuntes o hacer un acta de una reunión usa iniciar_reunion."
    ),
    parametros=params(
        {
            "idioma_a": {
                "type": "string",
                "description": "Idioma del primer interlocutor: 'es' o 'en'. Por defecto 'es'.",
            },
            "idioma_b": {
                "type": "string",
                "description": "Idioma del segundo interlocutor: 'es' o 'en'. Por defecto 'en'.",
            },
        }
    ),
)
def interpretar_conversacion(idioma_a: str = "es", idioma_b: str = "en") -> str:
    primero = str(idioma_a or "es").strip().lower()[:2]
    segundo = str(idioma_b or "en").strip().lower()[:2]
    if primero not in IDIOMAS_VALIDOS:
        primero = "es"
    if segundo not in IDIOMAS_VALIDOS or segundo == primero:
        segundo = "en" if primero == "es" else "es"
    modos.solicitar_modo("interprete", idioma_a=primero, idioma_b=segundo)
    return (
        f"Modo intérprete solicitado ({IDIOMAS_VALIDOS[primero]} ↔ {IDIOMAS_VALIDOS[segundo]}). "
        "Se activará en cuanto termines de responder; avísale al usuario que puede hablar y "
        "que para salir diga «adiós» o «terminar interpretación»."
    )


@herramienta(
    nombre="iniciar_reunion",
    descripcion=(
        "Empieza a tomar apuntes de una reunión: escucha a todos los presentes (español e "
        "inglés) sin responder y al terminar crea un acta en Word. Úsala si piden «toma "
        "apuntes de la reunión», «haz un acta» o «registro de la reunión». En videollamadas "
        "puede escuchar el audio del sistema (lo que suena en la PC) aunque el micrófono "
        "esté silenciado. NO uses interpretar_conversacion para esto."
    ),
    parametros=params(
        {
            "ruta": {
                "type": "string",
                "description": (
                    "Ruta opcional para guardar el acta (ej. C:\\MisDocumentos\\Acta_Reunion.docx). "
                    "Vacío = se guarda en la carpeta de trabajo."
                ),
            },
            "fuente": {
                "type": "string",
                "enum": ["microfono", "sistema", "ambos"],
                "description": (
                    "Qué escuchar: 'microfono' (por defecto), 'sistema' (audio de la PC: "
                    "videollamadas, videos) o 'ambos'. Usa 'sistema' o 'ambos' si la reunión "
                    "es virtual o el usuario dice que su micrófono estará silenciado."
                ),
            },
        }
    ),
)
def iniciar_reunion(ruta: str = "", fuente: str = "") -> str:
    elegida = str(fuente or "").strip().lower()
    if elegida not in ("microfono", "sistema", "ambos"):
        elegida = ""
    modos.solicitar_modo("reunion", ruta=str(ruta or "").strip(), fuente=elegida)
    extra = {
        "sistema": " Escucharé el audio del sistema (lo que suena en la PC).",
        "ambos": " Escucharé el micrófono y el audio del sistema a la vez.",
    }.get(elegida, "")
    return (
        "Modo reunión solicitado. Se activará al terminar este turno: escucharé a todos los "
        "presentes sin interrumpir y al final crearé el acta en Word." + extra + " Para "
        "terminar, di «terminar reunión» o pulsa Detener. Dilo así al usuario en una frase."
    )


@herramienta(
    nombre="detener_modo_voz",
    descripcion=(
        "Detiene el modo manos libres, el intérprete o la reunión si están activos. "
        "Úsala si el usuario pide «deja de interpretar» o «vuelve al modo normal»."
    ),
    parametros=params({}),
)
def detener_modo_voz() -> str:
    modos.solicitar_modo("detener")
    return "Se solicitará detener el modo de voz al terminar este turno."
