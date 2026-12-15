"""Pruebas del detector de idioma y del selector de transcripciones.

Ejecutar:  python -m pruebas.test_idiomas
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from nexo.idiomas import (  # noqa: E402
    detectar_idioma,
    elegir_transcripcion,
    palabras_de,
    probabilidades_idioma,
    puntuar_texto,
)

_resultados: list[tuple[str, bool, str]] = []


def prueba(nombre: str):
    def decorador(fn):
        try:
            detalle = fn() or ""
            _resultados.append((nombre, True, str(detalle)))
            print(f"OK     {nombre}" + (f"  ({detalle})" if detalle else ""))
        except Exception as exc:  # noqa: BLE001
            _resultados.append((nombre, False, str(exc)))
            print(f"FALLO  {nombre}: {type(exc).__name__}: {exc}")
            traceback.print_exc()
        return fn

    return decorador


@prueba("palabras_de separa y normaliza")
def _palabras():
    assert palabras_de("Hola, ¿cómo estás?") == ["hola", "cómo", "estás"]
    assert palabras_de("") == []
    assert palabras_de("123 ...") == []
    return "ok"


@prueba("detectar_idioma reconoce frases en cinco idiomas")
def _detectar():
    assert detectar_idioma("Hola, ¿cómo estás? Gracias por la ayuda") == "es"
    assert detectar_idioma("I am fine, thanks. How are you?") == "en"
    assert detectar_idioma("Bonjour, merci beaucoup, comment ça va ?") == "fr"
    assert detectar_idioma("Hallo, danke sehr, wie geht es dir?") == "de"
    return "es, en, fr, de"


@prueba("detectar_idioma devuelve None sin pistas suficientes")
def _sin_pistas():
    assert detectar_idioma("") is None
    assert detectar_idioma("   ") is None
    assert detectar_idioma("123 456") is None
    assert detectar_idioma("xy") is None
    return "ok"


@prueba("detectar_idioma respeta los candidatos y códigos largos")
def _candidatos():
    assert detectar_idioma("Hola, ¿cómo estás?", ["es", "en"]) == "es"
    assert detectar_idioma("Hola, ¿cómo estás?", ["fr", "de"]) is None
    # También acepta códigos completos ("es-ES").
    assert detectar_idioma("I am fine, thanks", ["es-ES", "en-US"]) == "en"
    return "ok"


@prueba("probabilidades_idioma da la mayor probabilidad al idioma correcto")
def _probabilidades():
    probabilidades = probabilidades_idioma("I would like a coffee please")
    if not probabilidades:
        return "langdetect no instalado (se usa la heurística)"
    mejor = max(probabilidades, key=probabilidades.get)
    assert mejor == "en", probabilidades
    assert probabilidades["en"] > 0.5, probabilidades
    return f"en={probabilidades['en']:.2f}"


@prueba("puntuar_texto prefiere el idioma que corresponde")
def _puntuar():
    assert puntuar_texto("I need a taxi to the airport", "en-US") > puntuar_texto(
        "I need a taxi to the airport", "es-ES"
    )
    assert puntuar_texto("necesito un taxi", "es") > puntuar_texto("necesito un taxi", "en")
    assert puntuar_texto("", "es") < -100
    return "ok"


@prueba("elegir_transcripcion acierta con transcripciones deformadas")
def _elegir():
    # Audio en español: el reconocedor inglés devuelve una deformación.
    elegido, texto = elegir_transcripcion(
        [("es-ES", "necesito un taxi al aeropuerto"), ("en-US", "nesesito un taksi al aeropuerto")]
    )
    assert elegido == "es-ES", (elegido, texto)
    # Audio en inglés: el reconocedor español devuelve una deformación.
    elegido, texto = elegir_transcripcion(
        [("es-ES", "ai niid a taksi tu de erport"), ("en-US", "I need a taxi to the airport")]
    )
    assert elegido == "en-US", (elegido, texto)
    # Si el reconocimiento esperado falla, gana el otro.
    elegido, texto = elegir_transcripcion([("es-ES", ""), ("en-US", "good morning")])
    assert elegido == "en-US" and texto == "good morning", (elegido, texto)
    return "3 casos"


@prueba("elegir_transcripcion con todo vacío no rompe")
def _elegir_vacio():
    assert elegir_transcripcion([]) == ("", "")
    elegido, texto = elegir_transcripcion([("es-ES", ""), ("en-US", "   ")])
    assert texto == "", texto
    return "ok"


def resumen() -> int:
    total = len(_resultados)
    bien = sum(1 for _, ok, _ in _resultados if ok)
    mal = total - bien
    print("\n" + "=" * 60)
    print(f"RESUMEN IDIOMAS: {bien}/{total} correctas" + (f", {mal} fallidas" if mal else ""))
    for nombre, ok, detalle in _resultados:
        if not ok:
            print(f"  · FALLÓ {nombre}: {detalle[:250]}")
    print("=" * 60)
    return 0 if mal == 0 else 1


if __name__ == "__main__":
    sys.exit(resumen())
