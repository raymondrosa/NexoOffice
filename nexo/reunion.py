"""Modo reunión: toma apuntes de una conversación sin interrumpir.

Escucha en español e inglés, guarda cada intervención con su hora y, al
terminar, entrega la transcripción para que se genere un acta en Word.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable, Optional, Sequence

from .conversacion import normalizar

log = logging.getLogger(__name__)

FRASES_FIN_REUNION = (
    "terminar reunion",
    "terminar la reunion",
    "fin de la reunion",
    "detener reunion",
    "parar reunion",
    "terminar apuntes",
    "fin de los apuntes",
    "terminar de grabar",
    "terminar la grabacion",
)


def es_fin_reunion(texto: str) -> bool:
    """True si la frase pide terminar la reunión (y no es una frase larga)."""
    normal = normalizar(texto)
    if not normal or len(normal.split()) > 12:
        return False
    return any(frase in normal for frase in FRASES_FIN_REUNION)


class ModoReunion:
    """Bucle de escucha que solo transcribe, sin responder en voz alta."""

    def __init__(
        self,
        motor,
        config=None,
        *,
        idiomas: Sequence[str] = ("es", "en"),
        silencio_fin: float = 1.3,
        segundos_max: float = 16.0,
        on_texto: Optional[Callable[[str, str], None]] = None,
        on_estado: Optional[Callable[[str], None]] = None,
        on_fin: Optional[Callable[[str, str], None]] = None,
    ):
        self.motor = motor
        self.config = config
        self.idiomas = list(idiomas) or ["es", "en"]
        self.silencio_fin = float(silencio_fin)
        self.segundos_max = float(segundos_max)
        self._on_texto = on_texto
        self._on_estado = on_estado
        self._on_fin = on_fin
        self._parar = threading.Event()
        self._hilo: Optional[threading.Thread] = None
        self._lineas: list[tuple[str, str, str]] = []
        self._motivo = "detenido"

    @property
    def activo(self) -> bool:
        return bool(self._hilo is not None and self._hilo.is_alive())

    def iniciar(self) -> bool:
        if self.activo:
            return False
        try:
            if hasattr(self.motor, "stt_disponible") and not self.motor.stt_disponible():
                return False
        except Exception:  # noqa: BLE001
            pass
        self._parar.clear()
        self._lineas = []
        self._motivo = "detenido"
        self._hilo = threading.Thread(target=self._bucle, name="nexo-reunion", daemon=True)
        self._hilo.start()
        return True

    def detener(self) -> None:
        self._parar.set()

    def esperar(self, timeout: float = 5.0) -> None:
        if self._hilo is not None:
            self._hilo.join(timeout)

    # ------------------------------------------------------------------
    def _estado(self, texto: str) -> None:
        if callable(self._on_estado):
            try:
                self._on_estado(texto)
            except Exception:  # noqa: BLE001
                log.debug("El callback de estado falló", exc_info=True)

    def _bucle(self) -> None:
        try:
            self._estado("Escuchando… habla cualquiera")
            while not self._parar.is_set():
                try:
                    idioma, texto = self.motor.escuchar_idiomas(
                        idiomas=self.idiomas,
                        segundos_max=self.segundos_max,
                        silencio_fin=self.silencio_fin,
                        cancelar=self._parar,
                    )
                except Exception:  # noqa: BLE001
                    log.exception("Fallo al escuchar en modo reunión")
                    time.sleep(0.4)
                    continue
                if self._parar.is_set():
                    break
                limpio = " ".join(str(texto or "").split())
                if not limpio:
                    continue
                if es_fin_reunion(limpio):
                    self._motivo = "frase_parada"
                    break
                self._lineas.append((str(idioma or "es"), limpio, time.strftime("%H:%M")))
                self._estado("Escuchando… habla cualquiera")
                if callable(self._on_texto):
                    try:
                        self._on_texto(str(idioma or "es"), limpio)
                    except Exception:  # noqa: BLE001
                        log.debug("El callback de texto falló", exc_info=True)
        finally:
            transcripcion = self.transcripcion()
            if callable(self._on_fin):
                try:
                    self._on_fin(transcripcion, self._motivo)
                except Exception:  # noqa: BLE001
                    log.exception("El callback final del modo reunión falló")

    def transcripcion(self) -> str:
        """Transcripción con hora e idioma por intervención."""
        lineas = []
        for idioma, texto, hora in self._lineas:
            etiqueta = "ES" if str(idioma).lower().startswith("es") else "EN"
            lineas.append(f"[{hora}] ({etiqueta}) {texto}")
        return "\n".join(lineas)
