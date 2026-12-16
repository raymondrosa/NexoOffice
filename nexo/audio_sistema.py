"""Captura del audio del sistema (WASAPI loopback) para el modo Reunión.

En una videollamada el micrófono puede estar silenciado, pero las voces de los
demás salen por los altavoces/auriculares. Windows permite "escuchar" esa salida
con WASAPI loopback. Esta clase graba ese audio, detecta voz y lo transcribe con
el mismo motor de reconocimiento que usa el micrófono.

La captura es local: no se guarda audio, solo el texto transcrito.
"""

from __future__ import annotations

import logging
import time
from collections import deque
from typing import Optional, Sequence

try:
    import numpy as _np
except Exception:  # noqa: BLE001
    _np = None
try:
    import pyaudiowpatch as _pyaudio
except Exception:  # noqa: BLE001
    _pyaudio = None
try:
    import speech_recognition as _sr
except Exception:  # noqa: BLE001
    _sr = None

from .voz import _rms, amplificar_audio, codigo_reconocimiento

log = logging.getLogger(__name__)

MUESTREO = 16000
BLOQUE_MS = 100
UMBRAL_DEFECTO = 0.004


def disponible() -> bool:
    """True si están las librerías necesarias para capturar audio del sistema."""
    return bool(_pyaudio is not None and _np is not None and _sr is not None)


def _limpiar_nombre(nombre: str) -> str:
    texto = " ".join(str(nombre or "").split())
    texto = texto.replace("[Loopback]", "").strip()
    return texto or "salida de audio"


def _abrir_loopback():
    """Abre PyAudio y devuelve el dispositivo loopback de la salida predeterminada."""
    if _pyaudio is None:
        raise RuntimeError("falta la librería pyaudiowpatch (ejecuta instalar.bat)")
    pa = _pyaudio.PyAudio()
    try:
        dispositivo = pa.get_default_wasapi_loopback()
    except Exception:
        pa.terminate()
        raise
    return pa, dispositivo


def loopback_disponible() -> bool:
    """True si hay una salida WASAPI que se pueda escuchar en loopback."""
    if not disponible():
        return False
    pa = None
    try:
        pa, dispositivo = _abrir_loopback()
        return bool(dispositivo and int(dispositivo.get("maxInputChannels") or 0) > 0)
    except Exception as exc:  # noqa: BLE001
        log.debug("No hay audio del sistema disponible: %s", exc)
        return False
    finally:
        if pa is not None:
            try:
                pa.terminate()
            except Exception:  # noqa: BLE001
                pass


def nombre_salida() -> str:
    """Nombre legible de la salida que se está escuchando ("" si no hay)."""
    pa = None
    try:
        pa, dispositivo = _abrir_loopback()
        return _limpiar_nombre(dispositivo.get("name", ""))
    except Exception:  # noqa: BLE001
        return ""
    finally:
        if pa is not None:
            try:
                pa.terminate()
            except Exception:  # noqa: BLE001
                pass


def _a_16k_mono(raw: bytes, canales: int, frecuencia: int):
    """Convierte PCM int16 (N canales, cualquier frecuencia) a mono 16 kHz."""
    if _np is None:
        return None
    arreglo = _np.frombuffer(raw, dtype=_np.int16).astype(_np.float32)
    if canales > 1:
        arreglo = arreglo[: (len(arreglo) // canales) * canales].reshape(-1, canales).mean(axis=1)
    if frecuencia != MUESTREO and len(arreglo) > 1:
        destino = max(1, int(round(len(arreglo) * MUESTREO / frecuencia)))
        arreglo = _np.interp(
            _np.linspace(0, 1, destino, endpoint=False),
            _np.linspace(0, 1, len(arreglo), endpoint=False),
            arreglo,
        )
    return _np.clip(arreglo, -32768, 32767).astype(_np.int16)


class MotorSistema:
    """Igual que ``MotorVoz`` pero escucha la salida de audio de la PC.

    Expone ``stt_disponible()`` y ``escuchar_idiomas(...)`` con la misma firma
    que el motor del micrófono, para que ``ModoReunion`` pueda usar ambos.
    """

    def __init__(self, motor_voz=None, config=None) -> None:
        self.motor_voz = motor_voz
        self.config = config

    def stt_disponible(self) -> bool:
        return bool(disponible() and loopback_disponible())

    def describir(self) -> str:
        return nombre_salida()

    def escuchar_idiomas(
        self,
        idiomas: Sequence[str] = ("es", "en"),
        segundos_max: float = 16.0,
        silencio_fin: float = 1.3,
        umbral: Optional[float] = None,
        cancelar=None,
    ) -> tuple[str, str]:
        """Graba un tramo del audio del sistema y lo transcribe.

        Detecta el inicio/fin de voz por energía (como el micrófono) y devuelve
        ``(idioma, texto)``. Nunca lanza excepciones.
        """
        lista = [codigo_reconocimiento(idioma) for idioma in (idiomas or []) if idioma]
        lista = list(dict.fromkeys(lista)) or ["es-ES"]
        if not disponible():
            return lista[0], ""
        try:
            maximo = float(segundos_max)
        except (TypeError, ValueError):
            maximo = 16.0
        if not (maximo == maximo) or maximo <= 0:
            maximo = 16.0
        maximo = min(60.0, max(0.5, maximo))
        try:
            silencio = float(silencio_fin)
        except (TypeError, ValueError):
            silencio = 1.3
        if not (silencio == silencio) or silencio <= 0:
            silencio = 1.3
        silencio = min(10.0, max(0.2, silencio))
        umbral_actual = UMBRAL_DEFECTO
        if umbral is not None:
            try:
                valor = float(umbral)
                if valor > 1.0:
                    valor = valor / 32768.0
                umbral_actual = max(0.001, min(0.9, valor))
            except (TypeError, ValueError):
                pass

        pa = None
        flujo = None
        try:
            pa, dispositivo = _abrir_loopback()
            frecuencia = int(dispositivo.get("defaultSampleRate") or 48000)
            canales = max(1, int(dispositivo.get("maxInputChannels") or 1))
            bloque = max(160, int(frecuencia * BLOQUE_MS / 1000))
            flujo = pa.open(
                format=_pyaudio.paInt16,
                channels=canales,
                rate=frecuencia,
                input=True,
                input_device_index=dispositivo["index"],
                frames_per_buffer=bloque,
            )
            bloques_silencio = max(1, int(round(silencio / (BLOQUE_MS / 1000.0))))
            partes: list = []
            previo: deque = deque(maxlen=3)
            hablando = False
            silencio_contado = 0
            inicio = time.monotonic()
            while (time.monotonic() - inicio) < maximo:
                if cancelar is not None and cancelar.is_set():
                    return lista[0], ""
                crudo = flujo.read(bloque, exception_on_overflow=False)
                datos = _a_16k_mono(crudo, canales, frecuencia)
                if datos is None or len(datos) == 0:
                    continue
                nivel = _rms(datos)
                if not hablando:
                    previo.append(datos)
                    if nivel >= umbral_actual:
                        hablando = True
                        partes.extend(previo)
                        previo.clear()
                        silencio_contado = 0
                    continue
                partes.append(datos)
                if nivel < umbral_actual * 0.65:
                    silencio_contado += 1
                else:
                    silencio_contado = 0
                if silencio_contado >= bloques_silencio:
                    break

            if not hablando or not partes:
                return lista[0], ""
            audio = b"".join(datos.tobytes() for datos in partes)
            if len(audio) < MUESTREO * 2 * 0.25:
                return lista[0], ""
            audio = amplificar_audio(audio)
            motor = self.motor_voz
            if motor is None:
                from .voz import MotorVoz

                motor = MotorVoz(self.config)
            if hasattr(motor, "reconocer_audio"):
                idioma, texto = motor.reconocer_audio(audio, MUESTREO, lista)
                return idioma or lista[0], texto
            # Respaldo por si se usa un motor antiguo sin reconocer_audio().
            idioma = lista[0]
            texto = motor._reconocer_varios(audio, MUESTREO, lista) if hasattr(
                motor, "_reconocer_varios"
            ) else ("", "")
            if isinstance(texto, tuple):
                return texto
            return idioma, str(texto or "")
        except Exception as exc:  # noqa: BLE001 - nunca tumbar la reunión
            log.warning("No se pudo capturar el audio del sistema: %s", exc)
            return lista[0], ""
        finally:
            if flujo is not None:
                try:
                    flujo.stop_stream()
                    flujo.close()
                except Exception:  # noqa: BLE001
                    pass
            if pa is not None:
                try:
                    pa.terminate()
                except Exception:  # noqa: BLE001
                    pass
