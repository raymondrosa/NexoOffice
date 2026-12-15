"""Pruebas del modo intérprete (detección de idioma, limpieza y alternancia).

Ejecutar:  python -m pruebas.test_interprete
"""

from __future__ import annotations

import sys
import threading
import time
import traceback
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from nexo.config import Config  # noqa: E402
from nexo.interprete import (  # noqa: E402
    IDIOMAS,
    IDIOMAS_INTERPRETE,
    Interprete,
    Traductor,
    detectar_idioma,
    limpiar_traduccion,
    normalizar_numero,
    numeros_de,
    numeros_faltantes,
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


# ----------------------------------------------------------------------
class ClienteFalso:
    def __init__(self, respuesta="", error: Exception | None = None, respuestas=None):
        self.respuesta = respuesta
        self.error = error
        self.respuestas = list(respuestas) if respuestas is not None else None
        self.mensajes = None
        self.llamadas = 0
        self.max_tokens = None

    def conversar(self, mensajes, herramientas=None, on_delta=None, max_tokens=None):
        self.llamadas += 1
        self.mensajes = mensajes
        self.max_tokens = max_tokens
        if self.error is not None:
            raise self.error
        texto = self.respuesta
        if self.respuestas is not None:
            texto = self.respuestas.pop(0) if self.respuestas else ""
        return {
            "mensaje": {"role": "assistant", "content": texto},
            "contenido": texto,
            "tool_calls": [],
            "uso": 1,
        }


class TraductorFalso:
    def __init__(self, prefijo="TRAD", respuesta_vacia=False):
        self.llamadas: list[tuple[str, str, str | None]] = []
        self.respuesta_vacia = respuesta_vacia

    def disponible(self) -> bool:
        return True

    def traducir(self, texto, destino, origen=None):
        self.llamadas.append((texto, destino, origen))
        if self.respuesta_vacia:
            return ""
        return f"[{destino}] {texto}"


class MotorFalso:
    def __init__(self, respuestas):
        self.respuestas = list(respuestas)
        self.escuchas = 0
        self.hablados: list[str] = []
        self.idiomas: list[object] = []
        self.detenciones = 0
        self._lock = threading.Lock()

    def escuchar(self, segundos_max=9.0, silencio_fin=1.3, idioma=None, cancelar=None):
        with self._lock:
            self.escuchas += 1
            self.idiomas.append(idioma)
            return self.respuestas.pop(0) if self.respuestas else ""

    def hablar(self, texto, al_terminar=None):
        self.hablados.append(str(texto))

    def esperar(self, timeout=30.0):
        return None

    def detener(self):
        self.detenciones += 1


def _esperar_fin(interprete: Interprete, limite: float = 8.0) -> None:
    fin = time.monotonic() + limite
    while interprete.activo and time.monotonic() < fin:
        time.sleep(0.02)


def _config_con_clave() -> Config:
    return Config({"api_key": "sk-prueba", "interprete_a": "es", "interprete_b": "en"})


# ----------------------------------------------------------------------
@prueba("detectar_idioma reconoce español e inglés")
def _detectar_es_en():
    assert detectar_idioma("Hola, ¿cómo estás? Gracias por la ayuda") == "es"
    assert detectar_idioma("I am fine, thanks. How are you?") == "en"
    assert detectar_idioma("Hello, what is the weather like today") == "en"
    return "ok"


@prueba("detectar_idioma reconoce portugués, francés y alemán")
def _detectar_otros():
    assert detectar_idioma("Olá, obrigado pela ajuda, tudo bem?") == "pt"
    assert detectar_idioma("Bonjour, merci beaucoup, comment ça va ?") == "fr"
    assert detectar_idioma("Hallo, danke sehr, wie geht es dir?") == "de"
    return "ok"


@prueba("detectar_idioma devuelve None sin pistas")
def _detectar_nada():
    assert detectar_idioma("") is None
    assert detectar_idioma("   ") is None
    assert detectar_idioma("123 456") is None
    assert detectar_idioma("xy") is None
    return "ok"


@prueba("detectar_idioma respeta los candidatos")
def _detectar_candidatos():
    # Texto inglés pero solo se puede elegir entre español y portugués:
    # debe devolver None en lugar de un idioma fuera del par.
    resultado = detectar_idioma("I am fine, thanks", ["es", "pt"])
    assert resultado in (None, "es", "pt"), resultado
    assert detectar_idioma("Hola, ¿cómo estás?", ["es", "en"]) == "es"
    assert detectar_idioma("Hola, ¿cómo estás?", ["fr", "de"]) is None
    return "ok"


@prueba("limpiar_traduccion quita comillas, etiquetas y espacios")
def _limpiar():
    assert limpiar_traduccion('"Hello, how are you?"') == "Hello, how are you?"
    assert limpiar_traduccion("Traducción: Hola, ¿cómo estás?") == "Hola, ¿cómo estás?"
    assert limpiar_traduccion("English: I am fine") == "I am fine"
    assert limpiar_traduccion("  «Bonjour»  ") == "Bonjour"
    assert limpiar_traduccion("Hola\n\nmundo") == "Hola mundo"
    assert limpiar_traduccion("") == ""
    return "ok"


@prueba("Traductor: pide la traducción y la devuelve limpia")
def _traductor():
    cliente = ClienteFalso(respuesta='  "Hello, how are you?"  ')
    traductor = Traductor(_config_con_clave(), cliente=cliente)
    assert traductor.disponible() is True
    resultado = traductor.traducir("Hola, ¿cómo estás?", "en", "es")
    assert resultado == "Hello, how are you?", resultado
    assert cliente.mensajes is not None
    sistema = cliente.mensajes[0]["content"].lower()
    assert "intérprete" in sistema and "inglés" in sistema, sistema
    return resultado


@prueba("Traductor: en error devuelve cadena vacía")
def _traductor_error():
    traductor = Traductor(_config_con_clave(), cliente=ClienteFalso(error=RuntimeError("sin red")))
    assert traductor.traducir("hola", "en") == ""
    assert traductor.traducir("", "en") == ""
    return "ok"


@prueba("Traductor: sin clave API no está disponible")
def _traductor_sin_clave():
    traductor = Traductor(Config({"api_key": ""}))
    assert traductor.disponible() is False
    return "ok"


@prueba("Interprete alterna los idiomas y habla cada traducción")
def _alternancia():
    motor = MotorFalso(["hola, ¿cómo estás?", "I am fine, thanks"])
    traductor = TraductorFalso()
    pares: list[tuple[str, str, str, str]] = []

    def on_texto(origen, texto, destino, traduccion):
        pares.append((origen, texto, destino, traduccion))

    interprete = Interprete(
        motor,
        _config_con_clave(),
        idioma_a="es",
        idioma_b="en",
        on_texto=on_texto,
        traductor=traductor,
        max_silencios=1,
    )
    assert interprete.idioma_escucha == "es"
    assert interprete.iniciar() is True
    _esperar_fin(interprete)

    assert traductor.llamadas == [
        ("hola, ¿cómo estás?", "en", "es"),
        ("I am fine, thanks", "es", "en"),
    ], traductor.llamadas
    assert motor.hablados == [
        "[en] hola, ¿cómo estás?",
        "[es] I am fine, thanks",
    ], motor.hablados
    assert len(pares) == 2, pares
    assert pares[0][0] == "es" and pares[0][2] == "en", pares[0]
    assert pares[1][0] == "en" and pares[1][2] == "es", pares[1]
    # El reconocimiento empieza en español y, tras oír inglés, cambia a inglés.
    assert motor.idiomas[0] == IDIOMAS["es"]["reconocimiento"], motor.idiomas
    assert IDIOMAS["en"]["reconocimiento"] in motor.idiomas, motor.idiomas
    return f"{len(traductor.llamadas)} turnos"


@prueba("Interprete se queda en el idioma que se habla (sin alternar a la fuerza)")
def _mismo_idioma():
    # Tres frases seguidas en español: debe traducirlas todas es->en y seguir
    # escuchando en español.
    motor = MotorFalso(
        ["buenos días", "necesito un taxi", "¿cuánto cuesta el viaje?"]
    )
    traductor = TraductorFalso()
    interprete = Interprete(
        motor, _config_con_clave(), idioma_a="es", idioma_b="en",
        traductor=traductor, max_silencios=1,
    )
    interprete.iniciar()
    _esperar_fin(interprete)
    assert [llamada[1] for llamada in traductor.llamadas] == ["en", "en", "en"], traductor.llamadas
    assert [llamada[2] for llamada in traductor.llamadas] == ["es", "es", "es"], traductor.llamadas
    assert interprete.idioma_escucha == "es", interprete.idioma_escucha
    return "3 turnos en español"


@prueba("Interprete habla cada idioma con su propia voz")
def _voz_por_idioma():
    # Traducción al inglés -> voz inglesa.
    motor = MotorFalso(["hola, ¿cómo estás?"])
    interprete = Interprete(
        motor, _config_con_clave(), idioma_a="es", idioma_b="en", max_silencios=1
    )
    assert interprete._voz_salida() == IDIOMAS["en"]["voz"]
    interprete.iniciar()
    _esperar_fin(interprete)
    assert interprete._voz_salida() == IDIOMAS["en"]["voz"], interprete._voz_salida()

    # Traducción al español -> voz española.
    motor2 = MotorFalso(["I am fine, thanks"])
    interprete2 = Interprete(
        motor2, _config_con_clave(), idioma_a="en", idioma_b="es", max_silencios=1
    )
    interprete2.iniciar()
    _esperar_fin(interprete2)
    assert interprete2._voz_salida() == IDIOMAS["es"]["voz"], interprete2._voz_salida()

    assert IDIOMAS["en"]["voz"] == "en-US-AriaNeural", IDIOMAS["en"]["voz"]
    assert IDIOMAS["es"]["voz"] == "es-MX-DaliaNeural", IDIOMAS["es"]["voz"]
    return "en-US-AriaNeural / es-MX-DaliaNeural"


@prueba("Interprete reconoce el audio en los dos idiomas a la vez")
def _doble_reconocimiento():
    motor = MotorFalso([])
    interprete = Interprete(motor, _config_con_clave(), idioma_a="es", idioma_b="en")
    idiomas = interprete._idiomas_escucha()
    assert idiomas == ["es-ES", "en-US"], idiomas
    # Si el último turno fue en inglés, se mantiene el inglés como principal.
    interprete._escucha = "en"
    assert interprete._idiomas_escucha() == ["en-US", "es-ES"]
    return "es-ES/en-US"


@prueba("Interprete invierte la dirección si el idioma detectado es el otro")
def _invierte():
    motor = MotorFalso(["Hola, buenos días"])  # el primero habla en español
    traductor = TraductorFalso()
    interprete = Interprete(
        motor,
        _config_con_clave(),
        idioma_a="en",
        idioma_b="es",
        traductor=traductor,
        max_silencios=1,
    )
    # Empieza escuchando en inglés, pero el texto es español: debe traducir es->en.
    interprete.iniciar()
    _esperar_fin(interprete)
    assert traductor.llamadas == [("Hola, buenos días", "en", "es")], traductor.llamadas
    return "ok"


@prueba("Interprete termina con una frase de parada")
def _parada():
    motor = MotorFalso(["hola", "adiós"])
    traductor = TraductorFalso()
    interprete = Interprete(
        motor, _config_con_clave(), traductor=traductor, max_silencios=3
    )
    interprete.iniciar()
    _esperar_fin(interprete)
    assert len(traductor.llamadas) == 1, traductor.llamadas
    assert interprete.activo is False
    return "ok"


@prueba("Interprete avisa si no pudo traducir")
def _sin_traduccion():
    motor = MotorFalso(["hola"])
    interprete = Interprete(
        motor,
        _config_con_clave(),
        traductor=TraductorFalso(respuesta_vacia=True),
        max_silencios=1,
    )
    interprete.iniciar()
    _esperar_fin(interprete)
    assert motor.hablados, "no habló nada"
    assert "no pude traducir" in motor.hablados[0].lower(), motor.hablados
    return "ok"


@prueba("Interprete no arranca sin clave API")
def _sin_clave():
    motor = MotorFalso(["hola"])
    interprete = Interprete(motor, Config({"api_key": ""}))
    assert interprete.iniciar() is False
    assert interprete.activo is False
    return "ok"


@prueba("Interprete.detener() corta el bucle")
def _detener():
    motor = MotorFalso([])
    interprete = Interprete(
        motor, _config_con_clave(), traductor=TraductorFalso(), max_silencios=50
    )
    assert interprete.iniciar() is True
    time.sleep(0.1)
    interprete.detener()
    interprete.esperar(3.0)
    assert interprete.activo is False
    assert motor.detenciones >= 1
    return "detenido"


@prueba("El interprete queda limitado a espanol e ingles")
def _idiomas():
    assert set(IDIOMAS_INTERPRETE) == {"es", "en"}, IDIOMAS_INTERPRETE
    for codigo, datos in IDIOMAS_INTERPRETE.items():
        assert datos["nombre"], codigo
        assert "-" in datos["reconocimiento"], datos
        assert datos["voz"].endswith("Neural"), datos
    motor = MotorFalso([])
    interprete = Interprete(motor, _config_con_clave(), idioma_a="de", idioma_b="fr")
    assert interprete.idioma_a == "es", interprete.idioma_a
    assert interprete.idioma_b == "en", interprete.idioma_b
    return "es, en"


@prueba("Números: extracción y comparación entre formatos")
def _numeros():
    assert numeros_de("Son 25 kilos y 3,5 dólares a las 10:30") == ["25", "3,5", "10:30"]
    assert numeros_de("sin números") == []
    assert normalizar_numero("3,5") == normalizar_numero("3.5") == "3.5"
    assert normalizar_numero("1.500") == normalizar_numero("1,500") == "1500"
    assert normalizar_numero("10:30") == "10:30"
    # El mismo valor en otro formato no cuenta como faltante.
    assert numeros_faltantes("cuesta 3,5 dólares", "costs 3.5 dollars") == []
    assert numeros_faltantes("son 25 kilos", "weighs 25 kilos") == []
    assert numeros_faltantes("son 25 kilos", "weighs a lot") == ["25"]
    assert numeros_faltantes("el 15 de marzo", "on March 15") == []
    return "formatos equivalentes"


@prueba("Traductor: conserva los números a la primera")
def _traductor_numeros_ok():
    cliente = ClienteFalso(respuesta="The package weighs 25 kilos and costs 3.5 dollars")
    traductor = Traductor(_config_con_clave(), cliente=cliente)
    resultado = traductor.traducir("El paquete pesa 25 kilos y cuesta 3,5 dólares", "en", "es")
    assert "25" in resultado and "3.5" in resultado, resultado
    assert cliente.llamadas == 1, f"no debía corregir: {cliente.llamadas} llamadas"
    return "1 llamada"


@prueba("Traductor: pide corrección si se pierden números")
def _traductor_numeros_corrige():
    cliente = ClienteFalso(
        respuestas=[
            "The package weighs a lot and costs some dollars",  # sin números
            "The package weighs 25 kilos and costs 3.5 dollars",  # corregida
        ]
    )
    traductor = Traductor(_config_con_clave(), cliente=cliente)
    resultado = traductor.traducir("El paquete pesa 25 kilos y cuesta 3,5 dólares", "en", "es")
    assert cliente.llamadas == 2, cliente.llamadas
    assert "25" in resultado and "3.5" in resultado, resultado
    assert "25" in str(cliente.mensajes), cliente.mensajes
    return "2 llamadas, números recuperados"


@prueba("Traductor: si la corrección no mejora, conserva la primera")
def _traductor_numeros_sin_mejora():
    cliente = ClienteFalso(respuestas=["weighs a lot", "still weighs something"])
    traductor = Traductor(_config_con_clave(), cliente=cliente)
    resultado = traductor.traducir("El paquete pesa 25 kilos", "en", "es")
    assert resultado == "weighs a lot", resultado
    assert cliente.llamadas == 2
    return "conservó la primera"


@prueba("Intérprete: ignora el eco de su propia voz")
def _eco():
    motor = MotorFalso([])
    traductor = TraductorFalso()
    interprete = Interprete(motor, _config_con_clave(), traductor=traductor)
    interprete._ultima_traduccion = "Hello, how are you today my friend"
    resultado = interprete._procesar("hello how are you today")
    assert resultado == "", resultado
    assert traductor.llamadas == [], "tradujo el eco"
    # Una frase distinta sí se procesa.
    resultado = interprete._procesar("I need a taxi to the airport")
    assert resultado != "", resultado
    assert traductor.llamadas, "no tradujo una frase distinta"
    return "eco descartado"


@prueba("Intérprete: una sola palabra no invierte la dirección")
def _sin_invertir():
    motor = MotorFalso([])
    traductor = TraductorFalso()
    interprete = Interprete(
        motor, _config_con_clave(), idioma_a="es", idioma_b="en", traductor=traductor
    )
    interprete._procesar("hello")
    texto, destino, origen = traductor.llamadas[-1]
    assert origen == "es" and destino == "en", traductor.llamadas[-1]
    # Con dos palabras en inglés sí debe invertir.
    interprete._procesar("hello my friend")
    texto, destino, origen = traductor.llamadas[-1]
    assert origen == "en" and destino == "es", traductor.llamadas[-1]
    return "guardia de una palabra"


@prueba("Intérprete: el estado indica el idioma de escucha")
def _estado_idioma():
    avisos: list[str] = []
    motor = MotorFalso([])
    interprete = Interprete(motor, _config_con_clave(), on_estado=avisos.append)
    interprete._estado("Escuchando…")
    assert avisos[-1] == "Escuchando en Español…", avisos
    interprete._escucha = "en"
    interprete._estado("Escuchando…")
    assert avisos[-1] == "Escuchando en Inglés…", avisos
    interprete._estado("Hablando…")
    assert avisos[-1] == "Traduciendo en voz alta…", avisos
    return "ok"


@prueba("Intérprete: es más tolerante antes de abandonar")
def _tolerancia():
    motor = MotorFalso([])
    interprete = Interprete(motor, _config_con_clave())
    assert interprete._bucle.max_silencios >= 5, interprete._bucle.max_silencios
    assert interprete._bucle.pausa_eco >= 0.3, "pausa de eco demasiado corta"
    return f"{interprete._bucle.max_silencios} silencios"


def resumen() -> int:
    total = len(_resultados)
    bien = sum(1 for _, ok, _ in _resultados if ok)
    mal = total - bien
    print("\n" + "=" * 60)
    print(f"RESUMEN INTERPRETE: {bien}/{total} correctas" + (f", {mal} fallidas" if mal else ""))
    for nombre, ok, detalle in _resultados:
        if not ok:
            print(f"  · FALLÓ {nombre}: {detalle[:250]}")
    print("=" * 60)
    return 0 if mal == 0 else 1


if __name__ == "__main__":
    sys.exit(resumen())
