"""Modo reunión: toma apuntes de una conversación sin interrumpir.

Puede escuchar el micrófono, el audio del sistema (lo que sale por los
altavoces/auriculares, útil en videollamadas con el micrófono silenciado) o
ambos a la vez. Guarda cada intervención con su hora y origen, y al terminar
entrega la transcripción para que se genere un acta en Word.
"""

from __future__ import annotations

import difflib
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
        motor_sistema=None,
        idiomas: Sequence[str] = ("es", "en"),
        silencio_fin: float = 1.3,
        segundos_max: float = 16.0,
        on_texto: Optional[Callable[[str, str], None]] = None,
        on_texto_origen: Optional[Callable[[str, str, str], None]] = None,
        on_estado: Optional[Callable[[str], None]] = None,
        on_fin: Optional[Callable[[str, str], None]] = None,
    ):
        self.motor = motor
        self.motor_sistema = motor_sistema
        self.config = config
        self.idiomas = list(idiomas) or ["es", "en"]
        self.silencio_fin = float(silencio_fin)
        self.segundos_max = float(segundos_max)
        self._on_texto = on_texto
        self._on_texto_origen = on_texto_origen
        self._on_estado = on_estado
        self._on_fin = on_fin
        self._parar = threading.Event()
        self._hilo: Optional[threading.Thread] = None
        self._lineas: list[dict] = []
        self._motivo = "detenido"
        self._fuentes: list[tuple[str, object]] = []
        self._bloqueo = threading.Lock()

    @property
    def activo(self) -> bool:
        return bool(self._hilo is not None and self._hilo.is_alive())

    def iniciar(self) -> bool:
        if self.activo:
            return False
        fuentes: list[tuple[str, object]] = []
        for origen, motor in (("microfono", self.motor), ("sistema", self.motor_sistema)):
            if motor is None:
                continue
            try:
                if hasattr(motor, "stt_disponible") and not motor.stt_disponible():
                    continue
            except Exception:  # noqa: BLE001
                log.debug("No se pudo comprobar la fuente %s", origen, exc_info=True)
            fuentes.append((origen, motor))
        if not fuentes:
            return False
        self._parar.clear()
        self._lineas = []
        self._motivo = "detenido"
        self._fuentes = fuentes
        self._hilo = threading.Thread(target=self._coordinar, name="nexo-reunion", daemon=True)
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

    def _coordinar(self) -> None:
        """Lanza una escucha por fuente y avisa al final (una sola vez)."""
        hilos: list[threading.Thread] = []
        try:
            for origen, motor in self._fuentes:
                hilo = threading.Thread(
                    target=self._bucle_fuente,
                    args=(origen, motor),
                    name=f"nexo-reunion-{origen}",
                    daemon=True,
                )
                hilo.start()
                hilos.append(hilo)
            for hilo in hilos:
                hilo.join()
        finally:
            transcripcion = self.transcripcion()
            if callable(self._on_fin):
                try:
                    self._on_fin(transcripcion, self._motivo)
                except Exception:  # noqa: BLE001
                    log.exception("El callback final del modo reunión falló")

    def _bucle_fuente(self, origen: str, motor) -> None:
        while not self._parar.is_set():
            try:
                idioma, texto = motor.escuchar_idiomas(
                    idiomas=self.idiomas,
                    segundos_max=self.segundos_max,
                    silencio_fin=self.silencio_fin,
                    cancelar=self._parar,
                )
            except Exception:  # noqa: BLE001
                log.exception("Fallo al escuchar en modo reunión (%s)", origen)
                time.sleep(0.4)
                continue
            if self._parar.is_set():
                break
            limpio = " ".join(str(texto or "").split())
            if not limpio:
                # Evita un bucle a toda velocidad con motores que responden vacío.
                time.sleep(0.05)
                continue
            if origen == "microfono" and es_fin_reunion(limpio):
                self._motivo = "frase_parada"
                self._parar.set()
                break
            self._registrar(origen, str(idioma or "es"), limpio)

    def _registrar(self, origen: str, idioma: str, texto: str) -> None:
        """Guarda una intervención, evitando duplicados entre micrófono y sistema."""
        normal = normalizar(texto)
        ahora = time.monotonic()
        with self._bloqueo:
            for previo in self._lineas[-8:]:
                if previo["origen"] == origen or (ahora - previo["t"]) > 10:
                    continue
                otro = normalizar(previo["texto"])
                if not otro:
                    continue
                if normal == otro or normal in otro or otro in normal:
                    log.debug("Intervención duplicada entre fuentes; se ignora.")
                    return
                try:
                    if difflib.SequenceMatcher(None, normal, otro).ratio() >= 0.85:
                        log.debug("Intervención muy parecida entre fuentes; se ignora.")
                        return
                except Exception:  # noqa: BLE001
                    pass
            self._lineas.append(
                {
                    "origen": origen,
                    "idioma": idioma,
                    "texto": texto,
                    "hora": time.strftime("%H:%M"),
                    "t": ahora,
                }
            )
        self._estado("Escuchando… habla cualquiera")
        if callable(self._on_texto_origen):
            try:
                self._on_texto_origen(str(idioma or "es"), texto, origen)
            except Exception:  # noqa: BLE001
                log.debug("El callback de texto con origen falló", exc_info=True)
        elif callable(self._on_texto):
            try:
                self._on_texto(str(idioma or "es"), texto)
            except Exception:  # noqa: BLE001
                log.debug("El callback de texto falló", exc_info=True)

    def transcripcion(self) -> str:
        """Transcripción con hora, idioma y origen (solo si hay varias fuentes)."""
        with self._bloqueo:
            lineas = list(self._lineas)
        varias = len(self._fuentes) > 1
        salida = []
        for item in lineas:
            idioma = item["idioma"]
            etiqueta = "ES" if str(idioma).lower().startswith("es") else "EN"
            origen = item["origen"]
            if origen == "sistema":
                etiqueta += " · Sistema"
            elif varias:
                etiqueta += " · Micrófono"
            salida.append(f"[{item['hora']}] ({etiqueta}) {item['texto']}")
        return "\n".join(salida)
