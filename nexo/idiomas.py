"""Detección y puntuación de idiomas con pistas locales (sin red).

Se usa para dos cosas:
  * elegir qué transcripción es la buena cuando se reconoce el audio en varios
    idiomas a la vez (modo intérprete), y
  * adivinar el idioma del texto para orientar la traducción.
"""

from __future__ import annotations

import functools
import logging
import re
from typing import Optional, Sequence

log = logging.getLogger(__name__)

IDIOMAS_SOPORTADOS = ("es", "en", "pt", "fr", "de")

# Detector estadístico opcional (mucho más fiable que las listas de palabras).
try:  # pragma: no cover - depende del entorno
    from langdetect import DetectorFactory
    from langdetect import detect_langs as _detect_langs

    DetectorFactory.seed = 0
    _HAY_LANGDETECT = True
except Exception:  # noqa: BLE001
    _detect_langs = None  # type: ignore[assignment]
    _HAY_LANGDETECT = False


@functools.lru_cache(maxsize=512)
def probabilidades_idioma(texto: str) -> dict[str, float]:
    """Probabilidades por idioma según langdetect (vacío si no está instalado).

    Se cachea: en el intérprete el mismo texto se puntúa varias veces.
    """
    if not _HAY_LANGDETECT or _detect_langs is None:
        return {}
    limpio = str(texto or "").strip()
    if len(limpio) < 3:
        return {}
    try:
        return {
            str(item.lang).split("-")[0]: float(item.prob)
            for item in _detect_langs(limpio)
        }
    except Exception:  # noqa: BLE001 - texto sin letras, etc.
        return {}

_PISTAS: dict[str, dict[str, object]] = {
    "es": {
        "letras": "ñ¿¡",
        "palabras": {
            "el", "la", "los", "las", "un", "una", "de", "que", "y", "en", "es", "por",
            "para", "con", "no", "si", "hola", "gracias", "como", "estas", "esta", "bien",
            "muy", "pero", "esto", "eso", "quiero", "necesito", "tengo", "puedes", "ayuda",
            "donde", "cuando", "porque", "tambien", "hacer", "dime", "favor", "buenos",
            "buenas", "dias", "tardes", "noches", "usted", "estoy", "soy", "hay", "más",
        },
    },
    "en": {
        "letras": "",
        "palabras": {
            "the", "and", "is", "are", "am", "you", "your", "what", "how", "hello", "hi",
            "thanks", "thank", "please", "yes", "good", "want", "need", "have", "for",
            "with", "this", "that", "not", "i", "my", "me", "can", "could", "would", "do",
            "does", "where", "when", "because", "also", "make", "tell", "morning",
            "afternoon", "evening", "fine", "sorry", "help", "there", "here", "very",
        },
    },
    "pt": {
        "letras": "ãõ",
        "palabras": {
            "não", "nao", "você", "voce", "obrigado", "obrigada", "bom", "dia", "olá", "ola",
            "sim", "tudo", "bem", "como", "está", "esta", "porque", "também", "tambem",
            "para", "com", "uma", "dos", "das", "muito", "ajuda", "favor",
        },
    },
    "fr": {
        "letras": "çèêëîïôûù",
        "palabras": {
            "bonjour", "merci", "oui", "non", "vous", "nous", "est", "avec", "pour", "très",
            "tres", "bien", "comment", "ça", "ca", "va", "je", "tu", "il", "elle", "et",
            "pas", "aide", "s'il", "plaît", "plait",
        },
    },
    "de": {
        "letras": "ßäöü",
        "palabras": {
            "hallo", "danke", "bitte", "ja", "nein", "ich", "du", "sie", "ist", "und",
            "nicht", "wie", "geht", "guten", "tag", "morgen", "sehr", "gut", "hilfe",
        },
    },
}


def palabras_de(texto: str) -> list[str]:
    """Divide el texto en palabras normalizadas (sin signos ni números sueltos)."""
    limpio = re.sub(r"[^\wáéíóúüñãõçèêëîïôûùßäöàâ]+", " ", str(texto or "").lower())
    return [
        palabra
        for palabra in limpio.split()
        if palabra and any(caracter.isalpha() for caracter in palabra)
    ]


# Alias histórico (se usaba como función privada dentro del intérprete).
_palabras = palabras_de


def detectar_idioma(texto: str, candidatos: Optional[Sequence[str]] = None) -> Optional[str]:
    """Adivina el idioma con pistas locales. Devuelve código corto o None."""
    crudo = str(texto or "").strip()
    if not crudo:
        return None

    permitidos = []
    for candidato in candidatos or list(_PISTAS):
        corto = str(candidato or "").split("-")[0].strip().lower()
        if corto in _PISTAS and corto not in permitidos:
            permitidos.append(corto)
    if not permitidos:
        return None

    palabras = palabras_de(crudo)

    # 1) Detector estadístico (fiable con frases completas).
    probabilidades = probabilidades_idioma(crudo)
    if probabilidades:
        candidatas = [(codigo, probabilidades[codigo]) for codigo in permitidos if codigo in probabilidades]
        if candidatas:
            mejor_codigo, mejor_prob = max(candidatas, key=lambda par: par[1])
            exigencia = 0.5 if len(palabras) >= 4 else 0.85
            if mejor_prob >= exigencia:
                return mejor_codigo

    # 2) Respaldo heurístico por vocabulario y letras propias.
    bajo = crudo.lower()
    puntajes: dict[str, float] = {}
    for codigo in permitidos:
        pistas = _PISTAS[codigo]
        vocabulario = pistas["palabras"]
        letras = str(pistas["letras"] or "")
        puntaje = 0.0
        for palabra in palabras:
            if palabra in vocabulario:  # type: ignore[operator]
                puntaje += 2.0
        if letras:
            puntaje += min(3.0, sum(bajo.count(letra) for letra in letras) * 0.5)
        if codigo == "es" and any(c in bajo for c in "áéíóú") and puntaje >= 2.0:
            puntaje += 0.5
        puntajes[codigo] = puntaje

    mejor = max(puntajes.items(), key=lambda par: par[1])
    if mejor[1] < 2.0:
        return None
    return mejor[0]


def puntuar_texto(texto: str, idioma: str) -> float:
    """Cuánto se parece ``texto`` al idioma ``idioma`` (para elegir transcripción)."""
    limpio = str(texto or "").strip()
    if not limpio:
        return -1000.0
    palabras = palabras_de(limpio)
    if not palabras:
        return -500.0

    codigo = str(idioma or "").split("-")[0].strip().lower()
    pistas = _PISTAS.get(codigo)
    puntaje = 0.0
    if pistas:
        vocabulario = pistas["palabras"]
        coincidencias = sum(1 for palabra in palabras if palabra in vocabulario)  # type: ignore[operator]
        puntaje += 3.0 * (coincidencias / len(palabras))
        puntaje += min(1.0, len(palabras) / 8.0)
        letras = str(pistas["letras"] or "")
        if letras:
            puntaje += min(0.6, sum(limpio.lower().count(letra) for letra in letras) * 0.2)

    # El detector estadístico pesa fuerte: es el que mejor distingue idiomas
    # parecidos (español/portugués, español/inglés con frases cortas).
    probabilidades = probabilidades_idioma(limpio)
    if probabilidades:
        puntaje += 3.0 * float(probabilidades.get(codigo, 0.0))

    detectado = detectar_idioma(limpio)
    if detectado == codigo:
        puntaje += 0.8
    elif detectado:
        puntaje -= 0.6
    return puntaje


def elegir_transcripcion(candidatos: Sequence[tuple[str, str]]) -> tuple[str, str]:
    """Elige la mejor transcripción entre varias hechas en idiomas distintos.

    :param candidatos: lista de ``(idioma, texto)`` en orden de preferencia.
    :return: ``(idioma_elegido, texto)``; si todo viene vacío, devuelve ``("", "")``.
    """
    mejor_idioma = ""
    mejor_texto = ""
    mejor_puntaje = float("-inf")
    for idioma, texto in candidatos:
        limpio = " ".join(str(texto or "").split())
        if not limpio:
            continue
        puntaje = puntuar_texto(limpio, str(idioma))
        if puntaje > mejor_puntaje:
            mejor_puntaje = puntaje
            mejor_idioma = str(idioma)
            mejor_texto = limpio
    if not mejor_texto and candidatos:
        return str(candidatos[0][0] or ""), ""
    return mejor_idioma, mejor_texto
