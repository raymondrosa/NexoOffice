"""Bucle de conversación por voz (modo manos libres).

Encadena escuchar → procesar → hablar → escuchar sin que el usuario pulse nada.
Se usa igual para el diálogo con el asistente y para el modo intérprete.

El bucle corre en su propio hilo; todos los avisos a la interfaz se hacen por
callbacks, y la interfaz es la encargada de marshalearlos a su hilo principal.
"""

from __future__ import annotations

import logging
import threading
import time
import unicodedata
from typing import Callable, Optional, Sequence

log = logging.getLogger(__name__)

# Frases que el usuario puede decir para terminar el modo manos libres.
FRASES_PARADA = (
    "adios",
    "adiós",
    "chao",
    "chau",
    "hasta luego",
    "detente",
    "detente ya",
    "para",
    "alto",
    "termina",
    "terminar",
    "modo manual",
    "cancelar",
    "stop",
    "bye",
)


def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes y sin signos: para comparar frases de parada."""
    limpio = str(texto or "").strip().lower()
    limpio = "".join(
        c for c in unicodedata.normalize("NFD", limpio) if unicodedata.category(c) != "Mn"
    )
    limpio = "".join(c if c.isalnum() or c.isspace() else " " for c in limpio)
    return " ".join(limpio.split())


def es_frase_de_parada(texto: str, frases: Sequence[str] = FRASES_PARADA) -> bool:
    """True si el texto, sin adornos, coincide con una orden de parada."""
    dicho = normalizar(texto)
    if not dicho:
        return False
    return dicho in {normalizar(f) for f in frases}


class BucleVoz:
    """Ciclo continuo de voz: escuchar → procesar → hablar → repetir.

    :param motor: objeto tipo ``MotorVoz`` (escuchar/hablar/esperar/detener).
    :param procesar: recibe el texto dictado y devuelve lo que hay que decir en
        voz alta (o ``None``/"" para no hablar y volver a escuchar).
    :param on_estado: callback con un texto para la barra de estado.
    :param on_fin: callback con el motivo por el que terminó el bucle:
        ``detenido``, ``sin_voz``, ``frase_parada`` o ``error``.
    :param idioma: código de idioma fijo o función que lo calcula en cada turno.
    :param idiomas: lista (o función que la devuelve) de idiomas para reconocer el
        audio en varios a la vez y quedarse con la mejor transcripción.
    :param voz: voz de síntesis fija o función que la calcula en cada turno.
    :param max_silencios: cuántas escuchas seguidas sin voz tolerar antes de salir.
    :param pausa_eco: espera tras hablar para no capturar el eco de los altavoces.
    """

    def __init__(
        self,
        motor,
        procesar: Callable[[str], Optional[str]],
        *,
        on_estado: Optional[Callable[[str], None]] = None,
        on_fin: Optional[Callable[[str], None]] = None,
        idioma=None,
        idiomas=None,
        voz=None,
        segundos_max: float = 20.0,
        silencio_fin: float = 1.6,
        max_silencios: int = 3,
        frases_parada: Sequence[str] = FRASES_PARADA,
        pausa_eco: float = 0.4,
        timeout_habla: float = 90.0,
    ):
        self.motor = motor
        self.procesar = procesar
        self._on_estado = on_estado
        self._on_fin = on_fin
        self._idioma = idioma
        self._idiomas = idiomas
        self._voz = voz
        self.segundos_max = float(segundos_max)
        self.silencio_fin = float(silencio_fin)
        self.max_silencios = max(1, int(max_silencios))
        self.frases_parada = tuple(frases_parada)
        self.pausa_eco = max(0.0, float(pausa_eco))
        self.timeout_habla = float(timeout_habla)

        # Último idioma con el que el motor reconoció el audio (si hubo varios).
        self.ultimo_idioma = ""

        self._parar = threading.Event()
        self._hilo: Optional[threading.Thread] = None
        self._turnos = 0
        self._motivo = ""

    # ------------------------------------------------------------------
    @property
    def activo(self) -> bool:
        return self._hilo is not None and self._hilo.is_alive()

    @property
    def turnos(self) -> int:
        return self._turnos

    @property
    def motivo(self) -> str:
        return self._motivo

    # ------------------------------------------------------------------
    def iniciar(self) -> bool:
        """Arranca el bucle. Devuelve False si ya estaba activo o no hay motor."""
        if self.activo:
            return False
        if self.motor is None or not hasattr(self.motor, "escuchar"):
            return False
        self._parar.clear()
        self._turnos = 0
        self._motivo = ""
        self._hilo = threading.Thread(target=self._bucle, name="nexo-bucle-voz", daemon=True)
        self._hilo.start()
        return True

    def detener(self) -> None:
        """Pide terminar y corta el audio en curso."""
        self._parar.set()
        try:
            self.motor.detener()
        except Exception:  # noqa: BLE001
            log.debug("detener(): el motor falló al cortar el audio", exc_info=True)

    def esperar(self, timeout: float = 5.0) -> None:
        hilo = self._hilo
        if hilo is not None:
            hilo.join(timeout=max(0.0, float(timeout)))

    # ------------------------------------------------------------------
    def _estado(self, texto: str) -> None:
        if self._on_estado is None:
            return
        try:
            self._on_estado(texto)
        except Exception:  # noqa: BLE001
            log.debug("on_estado falló", exc_info=True)

    def _fin(self, motivo: str) -> None:
        self._motivo = motivo
        if self._on_fin is None:
            return
        try:
            self._on_fin(motivo)
        except Exception:  # noqa: BLE001
            log.debug("on_fin falló", exc_info=True)

    def _idioma_actual(self):
        valor = self._idioma
        if callable(valor):
            try:
                return valor()
            except Exception:  # noqa: BLE001
                return None
        return valor

    def _idiomas_actuales(self) -> list[str]:
        valor = self._idiomas
        if callable(valor):
            try:
                valor = valor()
            except Exception:  # noqa: BLE001
                return []
        if not valor:
            return []
        if isinstance(valor, str):
            return [valor]
        try:
            return [str(item) for item in valor if item]
        except TypeError:
            return []

    def _voz_actual(self):
        valor = self._voz
        if callable(valor):
            try:
                return valor()
            except Exception:  # noqa: BLE001
                return None
        return valor

    def _escuchar(self) -> str:
        idiomas = self._idiomas_actuales()
        if idiomas and hasattr(self.motor, "escuchar_idiomas"):
            try:
                elegido, texto = self.motor.escuchar_idiomas(
                    idiomas=idiomas,
                    segundos_max=self.segundos_max,
                    silencio_fin=self.silencio_fin,
                    cancelar=self._parar,
                )
                self.ultimo_idioma = str(elegido or "")
                return texto or ""
            except TypeError:
                pass

        idioma = self._idioma_actual()
        try:
            return self.motor.escuchar(
                segundos_max=self.segundos_max,
                silencio_fin=self.silencio_fin,
                idioma=idioma,
                cancelar=self._parar,
            ) or ""
        except TypeError:
            # Motores antiguos o dobles de prueba sin los parámetros nuevos.
            return self.motor.escuchar(
                segundos_max=self.segundos_max, silencio_fin=self.silencio_fin
            ) or ""

    def _hablar(self, texto: str) -> None:
        """Dice el texto con la voz del turno (si el motor la admite)."""
        voz = self._voz_actual()
        if voz:
            try:
                self.motor.hablar(texto, voz=voz)
                return
            except TypeError:
                pass  # motor o doble de prueba sin voz por idioma
        self.motor.hablar(texto)

    # ------------------------------------------------------------------
    def _bucle(self) -> None:
        motivo = "detenido"
        vacios = 0
        fallos_rapidos = 0
        try:
            while not self._parar.is_set():
                self._estado("Escuchando…")
                inicio_escucha = time.monotonic()
                texto = self._escuchar()
                duracion = time.monotonic() - inicio_escucha

                if self._parar.is_set():
                    motivo = "detenido"
                    break

                texto = " ".join(str(texto or "").split())
                if not texto:
                    # Un fallo inmediato (micrófono ocupado, error del dispositivo) no
                    # debe contarse como silencio: se reintenta un par de veces.
                    if duracion < 0.8 and fallos_rapidos < 3:
                        fallos_rapidos += 1
                        log.debug("Escucha fallida en %.2f s; reintento %d", duracion, fallos_rapidos)
                        self._estado("El micrófono no respondió; reintentando…")
                        time.sleep(0.2)
                        continue
                    fallos_rapidos = 0
                    vacios += 1
                    if vacios >= self.max_silencios:
                        motivo = "sin_voz"
                        self._estado("No escuché nada; salgo del modo manos libres.")
                        break
                    self._estado("No escuché nada. Sigo escuchando…")
                    continue

                fallos_rapidos = 0
                vacios = 0
                if es_frase_de_parada(texto, self.frases_parada):
                    motivo = "frase_parada"
                    self._estado("Modo manos libres desactivado.")
                    break

                self._turnos += 1
                self._estado("Pensando…")
                try:
                    respuesta = self.procesar(texto)
                except Exception:  # noqa: BLE001
                    log.exception("Fallo al procesar el turno de voz")
                    respuesta = "Tuve un problema al procesar eso. ¿Puedes repetirlo?"

                if self._parar.is_set():
                    motivo = "detenido"
                    break

                respuesta = str(respuesta or "").strip()
                if respuesta:
                    self._estado("Hablando…")
                    try:
                        self._hablar(respuesta)
                        self.motor.esperar(timeout=self.timeout_habla)
                    except Exception:  # noqa: BLE001
                        log.exception("Fallo al hablar la respuesta")
                if self.pausa_eco:
                    # También cuando el procesador habló por su cuenta (streaming):
                    # deja que el altavoz se calle antes de volver a escuchar.
                    time.sleep(self.pausa_eco)
        except Exception:  # noqa: BLE001
            log.exception("El bucle de voz terminó por un error")
            motivo = "error"
        finally:
            self._parar.set()
            self._estado("Listo")
            self._fin(motivo)


class HabladorPorFrases:
    """Convierte texto que llega en streaming en trozos y los manda a la voz.

    Hablar la primera frase mientras el modelo sigue generando reduce mucho la
    espera percibida. Pero cada envío independiente crea una pausa audible, así
    que se juntan varias frases cortas en un mismo trozo (``minimo``) y solo se
    parte cuando hay suficiente texto o al llegar a ``maximo``.
    """

    def __init__(self, motor, minimo: int = 90, maximo: int = 320):
        self.motor = motor
        self.minimo = max(0, int(minimo))
        self.maximo = max(self.minimo + 20, int(maximo))
        self.buffer = ""
        self.frases_enviadas = 0
        self._enviado = ""

    def agregar(self, fragmento: str) -> None:
        """Añade texto y envía a la voz las frases que ya estén completas."""
        if not fragmento:
            return
        self.buffer += str(fragmento)
        while True:
            corte = self._buscar_corte()
            if corte is None:
                return
            frase, self.buffer = self.buffer[:corte], self.buffer[corte:]
            self._decir(frase)

    def _buscar_corte(self) -> int | None:
        """Fin de frase solo cuando el trozo ya es lo bastante largo."""
        for posicion, caracter in enumerate(self.buffer):
            if caracter in ".!?…\n":
                fin = posicion + 1
                while fin < len(self.buffer) and self.buffer[fin] in "\"'»”’) ]":
                    fin += 1
                if fin >= self.minimo:
                    return fin
        if len(self.buffer) >= self.maximo:
            corte = self.buffer.rfind(" ", self.minimo, self.maximo)
            if corte > 0:
                return corte + 1
        return None

    def _decir(self, frase: str) -> None:
        limpio = " ".join(str(frase or "").split())
        if not limpio:
            return
        self._enviado += limpio + " "
        self.frases_enviadas += 1
        try:
            self.motor.hablar(limpio)
        except Exception:  # noqa: BLE001
            log.exception("No se pudo encolar la frase en la voz")

    def cerrar(self, esperar: bool = True, timeout: float = 120.0) -> str:
        """Envía el resto pendiente y (opcionalmente) espera a que termine la voz."""
        resto = " ".join(str(self.buffer or "").split())
        self.buffer = ""
        if resto:
            self._decir(resto)
        if esperar:
            try:
                self.motor.esperar(timeout=timeout)
            except Exception:  # noqa: BLE001
                log.debug("La espera de voz falló", exc_info=True)
        return resto

    def texto_enviado(self) -> str:
        return self._enviado.strip()
