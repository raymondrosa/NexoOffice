"""Pruebas del bucle de conversación continua (manos libres) con un motor falso.

Ejecutar:  python -m pruebas.test_conversacion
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

from nexo.conversacion import (  # noqa: E402
    BucleVoz,
    es_frase_de_parada,
    normalizar,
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


class MotorFalso:
    """Imita a MotorVoz: devuelve guiones preparados y registra lo hablado."""

    def __init__(
        self,
        respuestas,
        bloquear_si_vacio: bool = False,
        fallos_rapidos: int = 0,
        demora_vacio: float = 0.0,
    ):
        self.respuestas = list(respuestas)
        self.bloquear_si_vacio = bloquear_si_vacio
        self.fallos_rapidos = fallos_rapidos
        self.demora_vacio = demora_vacio
        self.escuchas = 0
        self.hablados: list[str] = []
        self.idiomas: list[object] = []
        self.detenciones = 0
        self._lock = threading.Lock()

    def escuchar(self, segundos_max=9.0, silencio_fin=1.3, idioma=None, cancelar=None):
        with self._lock:
            self.escuchas += 1
            self.idiomas.append(idioma)
            if self.fallos_rapidos > 0:
                # Falla al instante, como cuando el micrófono está ocupado.
                self.fallos_rapidos -= 1
                return ""
            respuesta = self.respuestas.pop(0) if self.respuestas else ""
        if not respuesta and self.demora_vacio:
            # Una escucha real sin voz tarda: así se distingue del fallo instantáneo.
            time.sleep(self.demora_vacio)
        if not respuesta and self.bloquear_si_vacio:
            for _ in range(200):
                if cancelar is not None and cancelar.is_set():
                    return ""
                time.sleep(0.01)
        return respuesta

    def hablar(self, texto, al_terminar=None):
        self.hablados.append(str(texto))
        if callable(al_terminar):
            al_terminar()

    def esperar(self, timeout=30.0):
        return None

    def detener(self):
        self.detenciones += 1


def _esperar_fin(bucle: BucleVoz, limite: float = 8.0) -> None:
    fin = time.monotonic() + limite
    while bucle.activo and time.monotonic() < fin:
        time.sleep(0.02)


@prueba("normalizar y frases de parada")
def _paradas():
    assert normalizar("  ¡ADIÓS!  ") == "adios"
    assert normalizar("¿Para?") == "para"
    assert es_frase_de_parada("Adiós.") is True
    assert es_frase_de_parada("¡para!") is True
    assert es_frase_de_parada("para mí eso está bien") is False
    assert es_frase_de_parada("") is False
    return "ok"


@prueba("Encadena escuchar -> procesar -> hablar sin pulsar nada")
def _bucle_basico():
    motor = MotorFalso(["hola", "¿qué hora es?"], demora_vacio=0.9)
    procesados: list[str] = []
    estados: list[str] = []

    def procesar(texto):
        procesados.append(texto)
        return f"respuesta a {texto}"

    bucle = BucleVoz(
        motor,
        procesar,
        on_estado=estados.append,
        max_silencios=1,
        pausa_eco=0.0,
        segundos_max=0.2,
    )
    assert bucle.iniciar() is True
    _esperar_fin(bucle)
    assert procesados == ["hola", "¿qué hora es?"], procesados
    assert motor.hablados == ["respuesta a hola", "respuesta a ¿qué hora es?"], motor.hablados
    assert motor.escuchas == 3, motor.escuchas  # dos turnos + una escucha vacía
    assert bucle.motivo == "sin_voz", bucle.motivo
    assert "Escuchando…" in estados and "Hablando…" in estados, estados
    assert bucle.activo is False
    return f"{len(procesados)} turnos, motivo={bucle.motivo}"


@prueba("Se detiene al decir una frase de parada")
def _frase_parada():
    motor = MotorFalso(["hola", "adiós"])
    procesados: list[str] = []

    def procesar(texto):
        procesados.append(texto)
        return "ok"

    bucle = BucleVoz(motor, procesar, max_silencios=3, pausa_eco=0.0, segundos_max=0.2)
    bucle.iniciar()
    _esperar_fin(bucle)
    assert procesados == ["hola"], procesados
    assert bucle.motivo == "frase_parada", bucle.motivo
    assert motor.hablados == ["ok"], motor.hablados
    return "terminó por voz"


@prueba("Salen tras varios silencios seguidos")
def _sin_voz():
    motor = MotorFalso([], demora_vacio=0.9)
    bucle = BucleVoz(motor, lambda t: "no debería", max_silencios=2, pausa_eco=0.0, segundos_max=0.2)
    bucle.iniciar()
    _esperar_fin(bucle)
    assert motor.escuchas == 2, motor.escuchas
    assert bucle.motivo == "sin_voz", bucle.motivo
    assert motor.hablados == [], motor.hablados
    return "2 intentos"


@prueba("detener() corta el bucle en curso")
def _detener():
    motor = MotorFalso([], bloquear_si_vacio=True)
    bucle = BucleVoz(motor, lambda t: "x", max_silencios=5, pausa_eco=0.0, segundos_max=0.2)
    bucle.iniciar()
    time.sleep(0.15)
    assert bucle.activo is True
    bucle.detener()
    bucle.esperar(3.0)
    assert bucle.activo is False, "el bucle siguió activo tras detener()"
    assert motor.detenciones >= 1
    assert bucle.motivo == "detenido", bucle.motivo
    return "detenido"


@prueba("Si procesar() falla, avisa y no se cae")
def _error_procesar():
    motor = MotorFalso(["hola"])
    hablados = []

    def procesar(_texto):
        raise RuntimeError("fallo simulado")

    bucle = BucleVoz(
        motor,
        procesar,
        max_silencios=1,
        pausa_eco=0.0,
        segundos_max=0.2,
    )
    bucle.iniciar()
    _esperar_fin(bucle)
    assert motor.hablados, "no avisó del problema"
    assert "problema" in motor.hablados[0].lower(), motor.hablados
    return "avisó sin caerse"


@prueba("El idioma de escucha puede ser fijo o función")
def _idiomas():
    motor = MotorFalso(["uno", "dos"])
    bucle = BucleVoz(
        motor,
        lambda t: "vale",
        idioma="en-US",
        max_silencios=1,
        pausa_eco=0.0,
        segundos_max=0.2,
    )
    bucle.iniciar()
    _esperar_fin(bucle)
    assert motor.idiomas[0] == "en-US", motor.idiomas

    motor2 = MotorFalso(["uno", "dos"])
    contador = {"n": 0}

    def idioma_dinamico():
        contador["n"] += 1
        return "es-ES" if contador["n"] % 2 else "en-US"

    bucle2 = BucleVoz(
        motor2,
        lambda t: "vale",
        idioma=idioma_dinamico,
        max_silencios=1,
        pausa_eco=0.0,
        segundos_max=0.2,
    )
    bucle2.iniciar()
    _esperar_fin(bucle2)
    assert motor2.idiomas[0] == "es-ES", motor2.idiomas
    return f"{motor.idiomas}, {motor2.idiomas}"


@prueba("No se puede iniciar dos veces el mismo bucle")
def _doble_inicio():
    motor = MotorFalso([], bloquear_si_vacio=True)
    bucle = BucleVoz(motor, lambda t: "x", max_silencios=5, pausa_eco=0.0, segundos_max=0.2)
    assert bucle.iniciar() is True
    assert bucle.iniciar() is False, "permitió dos bucles a la vez"
    bucle.detener()
    bucle.esperar(3.0)
    assert bucle.iniciar() is True, "no se pudo reiniciar tras detener"
    bucle.detener()
    bucle.esperar(3.0)
    return "ok"


@prueba("Sin motor no arranca")
def _sin_motor():
    bucle = BucleVoz(None, lambda t: "x")
    assert bucle.iniciar() is False
    bucle.detener()
    return "ok"


@prueba("Reintenta cuando el micrófono falla al instante")
def _fallos_rapidos():
    motor = MotorFalso(["hola"], fallos_rapidos=2)
    procesados: list[str] = []

    def procesar(texto):
        procesados.append(texto)
        return "vale"

    bucle = BucleVoz(motor, procesar, max_silencios=1, pausa_eco=0.0, segundos_max=0.2)
    bucle.iniciar()
    _esperar_fin(bucle)
    assert procesados == ["hola"], procesados
    assert motor.escuchas >= 4, motor.escuchas  # 2 fallos + la buena + el cierre
    assert bucle.motivo == "sin_voz", bucle.motivo
    return "2 reintentos y siguió"


@prueba("Los fallos rápidos repetidos no dejan el bucle colgado")
def _fallos_persistentes():
    motor = MotorFalso([], fallos_rapidos=10)
    bucle = BucleVoz(motor, lambda t: "x", max_silencios=1, pausa_eco=0.0, segundos_max=0.2)
    bucle.iniciar()
    _esperar_fin(bucle, limite=6.0)
    assert bucle.activo is False, "el bucle no terminó"
    assert bucle.motivo == "sin_voz", bucle.motivo
    return f"{motor.escuchas} intentos y salió"


@prueba("Usa el reconocimiento en varios idiomas y la voz del turno")
def _idiomas_y_voz():
    class MotorBilingue:
        def __init__(self):
            self.idiomas_pedidos: list[list[str]] = []
            self.hablados: list[tuple[str, object]] = []
            self.escuchas = 0
            self.respuestas = ["hello my friend"]

        def escuchar_idiomas(self, idiomas=None, segundos_max=9.0, silencio_fin=1.3,
                             umbral=None, cancelar=None):
            self.idiomas_pedidos.append(list(idiomas or []))
            self.escuchas += 1
            if self.respuestas:
                return "en-US", self.respuestas.pop(0)
            time.sleep(0.9)  # escucha sin voz realista
            return "en-US", ""

        def escuchar(self, **kwargs):  # no debería usarse
            raise AssertionError("no debía usar escuchar() si hay escuchar_idiomas()")

        def hablar(self, texto, al_terminar=None, voz=None):
            self.hablados.append((str(texto), voz))

        def esperar(self, timeout=30.0):
            return None

        def detener(self):
            return None

    motor = MotorBilingue()
    bucle = BucleVoz(
        motor,
        lambda t: "hola amigo",
        idiomas=lambda: ["es-ES", "en-US"],
        voz=lambda: "es-MX-DaliaNeural",
        max_silencios=1,
        pausa_eco=0.0,
        segundos_max=0.2,
    )
    bucle.iniciar()
    _esperar_fin(bucle)
    assert motor.idiomas_pedidos and motor.idiomas_pedidos[0] == ["es-ES", "en-US"], motor.idiomas_pedidos
    assert motor.hablados == [("hola amigo", "es-MX-DaliaNeural")], motor.hablados
    assert bucle.ultimo_idioma == "en-US", bucle.ultimo_idioma
    return "reconocio en 2 idiomas y uso la voz pedida"


def resumen() -> int:
    total = len(_resultados)
    bien = sum(1 for _, ok, _ in _resultados if ok)
    mal = total - bien
    print("\n" + "=" * 60)
    print(f"RESUMEN CONVERSACION: {bien}/{total} correctas" + (f", {mal} fallidas" if mal else ""))
    for nombre, ok, detalle in _resultados:
        if not ok:
            print(f"  · FALLÓ {nombre}: {detalle[:250]}")
    print("=" * 60)
    return 0 if mal == 0 else 1


if __name__ == "__main__":
    sys.exit(resumen())
