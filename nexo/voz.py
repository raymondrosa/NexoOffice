"""Motor de voz de Nexo: texto a voz (TTS) y voz a texto (STT).

Diseño general
--------------
* **TTS principal:** ``edge-tts`` genera un MP3 con una voz neuronal en línea
  (español) dentro de una carpeta temporal; el MP3 se reproduce con
  ``pygame.mixer``. En este equipo sólo hay voces SAPI en inglés, por eso la
  voz local es únicamente un respaldo.
* **TTS de respaldo:** ``pyttsx3`` (SAPI de Windows) se usa cuando no hay
  Internet o cuando ``edge-tts`` falla, registrando el problema con
  ``logging.warning``.
* **STT:** ``sounddevice`` graba a 16 kHz mono int16, se detecta el final de la
  frase por energía (RMS en ventanas de 100 ms) y ``SpeechRecognition``
  transcribe el WAV temporal con Google en ``es-ES``.

El módulo importa las librerías de terceros de forma defensiva: **importarlo
nunca lanza excepciones**. Si falta una dependencia el motor se degrada a
"mudo" y el problema se registra con :mod:`logging` (nunca con ``print``).

Seguridad de hilos: :meth:`MotorVoz.hablar` sólo encola y vuelve de inmediato;
un hilo demonio consume la cola; :meth:`MotorVoz.detener` corta el audio en
curso; :meth:`MotorVoz.escuchar` es bloqueante y nunca propaga excepciones.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import queue
import re
import shutil
import tempfile
import threading
import time
import uuid
import wave
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

# pygame imprime un saludo publicitario al importarse; la aplicación corre con
# pythonw (sin consola), así que se silencia antes de importarlo.
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

log = logging.getLogger(__name__)

#: Voz neuronal en línea que se usa cuando la configuración no indica otra.
VOZ_PREDETERMINADA = "es-MX-DaliaNeural"

#: Alternativas preferentes, en orden de preferencia (todas en español).
VOCES_PREFERIDAS: tuple[str, ...] = (
    VOZ_PREDETERMINADA,
    "es-PE-CamilaNeural",
    "es-ES-ElviraNeural",
    "es-AR-ElenaNeural",
    "es-MX-JorgeNeural",
)

#: Velocidad de referencia de ``config.voz_velocidad`` que equivale a ``+0%``.
_VELOCIDAD_NEUTRA = 175.0

# --- Importaciones tolerantes a fallos ------------------------------------
# Fallos aquí se registran a nivel DEBUG: importar el módulo debe ser silencioso
# (la aplicación no debe ensuciar la consola ni fallar por una dependencia).

try:
    import edge_tts as _edge_tts
except Exception:  # noqa: BLE001 - cualquier fallo de importación se degrada
    _edge_tts = None
    log.debug("No se pudo importar edge-tts; el TTS neuronal no estará disponible.")

try:
    import pygame as _pygame
except Exception:  # noqa: BLE001
    _pygame = None
    log.debug("No se pudo importar pygame; no habrá reproducción de MP3.")

try:
    import numpy as _np
except Exception:  # noqa: BLE001
    _np = None
    log.debug("No se pudo importar numpy; el reconocimiento de voz quedará apagado.")

try:
    import sounddevice as _sounddevice
except Exception:  # noqa: BLE001
    _sounddevice = None
    log.debug("No se pudo importar sounddevice; no habrá grabación de micrófono.")


# ---------------------------------------------------------------------------
# Micrófonos
# ---------------------------------------------------------------------------
# Entradas que no son micrófonos reales (mezcladores y dispositivos virtuales).
_NOMBRES_IGNORADOS = (
    "asignador de sonido",
    "sound mapper",
    "controlador primario",
    "primary sound capture",
    "stereo mix",
    "mezcladora",
    "mixer",
)


def _limpiar_nombre_microfono(nombre: str) -> str:
    """Nombre legible del micrófono; "" si es una entrada que no sirve."""
    limpio = " ".join(str(nombre or "").split())
    if not limpio or limpio.lower() in ("input ()", "input", "()") :
        return ""
    bajo = limpio.lower()
    if any(patron in bajo for patron in _NOMBRES_IGNORADOS):
        return ""
    # Entradas manos libres de Bluetooth: traen la ruta del driver y el nombre
    # del aparato al final entre paréntesis, p. ej. «…bthhfenum.sys,#2;%1…;(XG92)».
    if "bthhfenum" in bajo or "@system32" in bajo:
        aparato = limpio.rsplit(";", 1)[-1].strip().strip("()").strip()
        if not aparato:
            return ""
        tipo = "Micrófono" if limpio.lower().startswith("input") else "Headset"
        return f"{tipo} ({aparato})"
    return limpio


def entradas_microfono() -> list[dict]:
    """Micrófonos disponibles, con nombres legibles y sin duplicados."""
    if _sounddevice is None:
        return []
    try:
        dispositivos = _sounddevice.query_devices()
    except Exception:  # noqa: BLE001
        log.debug("No se pudieron enumerar los micrófonos", exc_info=True)
        return []
    entradas: list[dict] = []
    vistos: set[str] = set()
    for indice, datos in enumerate(dispositivos):
        try:
            canales = int(datos.get("max_input_channels") or 0)
        except (TypeError, ValueError, AttributeError):
            continue
        if canales <= 0:
            continue
        nombre = _limpiar_nombre_microfono(str(datos.get("name") or ""))
        if not nombre:
            continue
        clave = nombre.lower()
        if clave in vistos:
            continue
        vistos.add(clave)
        try:
            frecuencia = int(float(datos.get("default_samplerate") or 16000))
        except (TypeError, ValueError):
            frecuencia = 16000
        entradas.append(
            {
                "indice": indice,
                "nombre": nombre,
                "canales": canales,
                "frecuencia": frecuencia,
            }
        )
    return entradas


def microfono_bluetooth() -> Optional[dict]:
    """Detecta el micrófono de un auricular Bluetooth (o ``None`` si no hay).

    Windows lo expone como «Headset (XG92)» (o «Micrófono (…)» en el perfil
    manos libres). La primera entrada de tipo Headset suele ser la correcta.
    """
    entradas = entradas_microfono()
    for entrada in entradas:
        nombre = entrada["nombre"].lower()
        if nombre.startswith("headset") or nombre.startswith("auricular"):
            return entrada
    for entrada in entradas:  # manos libres de otros aparatos
        nombre = entrada["nombre"].lower()
        if nombre.startswith("micrófono (") or "bluetooth" in nombre or " bt" in f" {nombre}":
            if "realtek" not in nombre and "hd audio" not in nombre:
                return entrada
    return None


def dispositivo_entrada(preferido: str = "") -> Optional[int]:
    """Índice del micrófono configurado; ``None`` = predeterminado de Windows.

    Acepta el valor especial ``"bluetooth"`` (busca el auricular Bluetooth) o
    el nombre concreto de un dispositivo.
    """
    elegido = str(preferido or "").strip()
    if not elegido:
        return None
    if elegido.lower() == "bluetooth":
        auricular = microfono_bluetooth()
        if auricular is None:
            log.warning("No hay un micrófono Bluetooth conectado; se usa el predeterminado.")
            return None
        return auricular["indice"]
    entradas = entradas_microfono()
    for entrada in entradas:
        if entrada["nombre"].lower() == elegido.lower():
            return entrada["indice"]
    clave = elegido.lower()
    for entrada in entradas:  # tolera cambios de mayúsculas o sufijos
        if clave in entrada["nombre"].lower():
            return entrada["indice"]
    log.warning("El micrófono %r no está disponible; se usa el predeterminado.", elegido)
    return None


@contextlib.contextmanager
def abrir_microfono(device: Optional[int] = None, **opciones):
    """Abre el micrófono indicado y, si falla, vuelve al predeterminado."""
    if _sounddevice is None:
        raise RuntimeError("sounddevice no está instalado")
    try:
        flujo = _sounddevice.InputStream(device=device, **opciones)
        flujo.__enter__()
    except Exception as exc:  # noqa: BLE001 - dispositivo ocupado, sin permisos...
        if device is None:
            raise
        log.warning(
            "El micrófono configurado no se pudo abrir (%s); se usa el predeterminado.", exc
        )
        flujo = _sounddevice.InputStream(**opciones)
        flujo.__enter__()
    try:
        yield flujo
    finally:
        try:
            flujo.__exit__(None, None, None)
        except Exception:  # noqa: BLE001
            log.debug("No se pudo cerrar el micrófono", exc_info=True)

try:
    import speech_recognition as _sr
except Exception:  # noqa: BLE001
    _sr = None
    log.debug("No se pudo importar SpeechRecognition; no habrá transcripción.")

try:
    import pyttsx3 as _pyttsx3
except Exception:  # noqa: BLE001
    _pyttsx3 = None
    log.debug("No se pudo importar pyttsx3; no habrá voz local de respaldo.")


_CENTINELA = object()

# Códigos que espera el reconocedor de Google para cada idioma corto.
_IDIOMAS_RECONOCIMIENTO = {
    "es": "es-ES",
    "en": "en-US",
    "pt": "pt-BR",
    "fr": "fr-FR",
    "de": "de-DE",
    "it": "it-IT",
    "ru": "ru-RU",
    "zh": "zh-CN",
    "ja": "ja-JP",
}


def codigo_reconocimiento(idioma: Any, por_defecto: str = "es-ES") -> str:
    """Normaliza un idioma a código de reconocimiento («es» -> «es-ES»).

    Acepta códigos cortos, completos o nombres; si no lo reconoce usa el idioma
    por defecto (español) para no romper la transcripción.
    """
    texto = str(idioma or "").strip()
    if not texto:
        return por_defecto
    if "-" in texto:
        return texto
    return _IDIOMAS_RECONOCIMIENTO.get(texto.lower(), por_defecto)


VOZ_INGLES = "en-US-AriaNeural"


def idioma_de_texto(texto: str) -> str:
    """Idioma («es» o «en») de un texto para elegir la voz; "" si no hay señal.

    Con menos de tres palabras la detección no es fiable (un «sí» o un «ok»
    no debe cambiar la voz), así que se deja decidir al contexto.
    """
    palabras = [
        palabra for palabra in str(texto or "").split() if any(c.isalpha() for c in palabra)
    ]
    if len(palabras) < 3:
        return ""
    try:
        from .idiomas import detectar_idioma

        idioma = detectar_idioma(" ".join(palabras), ["es", "en"])
    except Exception:  # noqa: BLE001
        return ""
    return idioma if idioma in ("es", "en") else ""


@dataclass(frozen=True)
class _Trabajo:
    """Una petición de lectura en voz alta pendiente en la cola."""

    texto: str
    al_terminar: Optional[Callable[[], None]] = None
    voz: Optional[str] = None


def _rms(datos: Any) -> float:
    """Energía (RMS, escala 0.0-1.0) de un bloque de audio int16."""
    if _np is None:
        return 0.0
    try:
        arreglo = _np.asarray(datos, dtype=_np.float32) / 32768.0
        if arreglo.size == 0:
            return 0.0
        return float(_np.sqrt(_np.mean(arreglo * arreglo)))
    except Exception:  # noqa: BLE001 - un bloque raro no debe tumbar la escucha
        return 0.0


def _umbral_desde_ruido(ruido: float) -> float:
    """Umbral de voz a partir del ruido ambiente (sirve para micrófonos flojos).

    Los auriculares Bluetooth y los micrófonos con ganancia baja tienen un
    ruido de fondo muy pequeño; con un mínimo alto nunca se detectaba la voz.
    """
    try:
        ruido = float(ruido)
    except (TypeError, ValueError):
        ruido = 0.0
    if ruido != ruido or ruido < 0:  # NaN o negativo
        ruido = 0.0
    return max(0.004, min(0.08, ruido * 3.0))


def amplificar_audio(
    datos: bytes, objetivo: float = 0.25, ganancia_max: float = 10.0
) -> bytes:
    """Sube el volumen de una grabación muy floja antes de transcribirla.

    No toca los silencios (pico < 200 en int16) y limita la ganancia para no
    amplificar solo el ruido. Devuelve el mismo ``bytes`` si no hace falta.
    """
    if _np is None or not datos:
        return datos
    try:
        arreglo = _np.frombuffer(datos, dtype=_np.int16).astype(_np.float32)
    except Exception:  # noqa: BLE001
        return datos
    if arreglo.size == 0:
        return datos
    pico = float(_np.max(_np.abs(arreglo)))
    if pico < 200:  # silencio o ruido: no se amplifica
        return datos
    objetivo_pico = max(800.0, min(32767.0, float(objetivo) * 32767.0))
    if pico >= objetivo_pico:
        return datos
    ganancia = min(float(ganancia_max), objetivo_pico / pico)
    if ganancia <= 1.2:
        return datos
    ampliado = _np.clip(arreglo * ganancia, -32768, 32767).astype(_np.int16)
    return ampliado.tobytes()


_REGLAS_VOZ = (
    (re.compile(r"```.*?```", re.S), " "),  # bloques de código
    (re.compile(r"`([^`]*)`"), r"\1"),  # código en línea
    (re.compile(r"!\[[^\]]*\]\([^)]*\)"), " "),  # imágenes
    (re.compile(r"\[([^\]]+)\]\([^)]*\)"), r"\1"),  # enlaces
    (re.compile(r"^\s{0,3}#{1,6}\s*", re.M), ""),  # títulos
    (re.compile(r"\*\*|__|~~"), ""),  # negritas
    (re.compile(r"(?<![\w*])\*(?=[^\s*])|(?<=[^\s*])\*(?![\w*])"), ""),  # cursivas
    (re.compile(r"^\s*[-*+•]\s+", re.M), ""),  # viñetas
    (re.compile(r"^\s*\|?\s*-{3,}.*$", re.M), " "),  # tablas / separadores
    (re.compile(r"\|"), " "),  # barras de tabla
    (
        re.compile(
            r"[\U0001F300-\U0001FAFF\U00002700-\U000027BF\u2600-\u26FF\uFE0F\u200D]"
        ),
        "",
    ),  # emojis
)


def limpiar_para_voz(texto: str) -> str:
    """Quita markdown y símbolos para que la voz suene natural.

    Sin esto, el motor lee «asterisco asterisco» o «almohadilla» en lugar de
    decir la frase. También se aplica a las respuestas completas.
    """
    limpio = str(texto or "")
    if not limpio.strip():
        return ""
    for patron, reemplazo in _REGLAS_VOZ:
        limpio = patron.sub(reemplazo, limpio)
    limpio = limpio.replace("_", " ")
    limpio = re.sub(r"[ \t]+", " ", limpio)
    limpio = re.sub(r"\n{2,}", ". ", limpio)
    limpio = re.sub(r"\n", " ", limpio)
    return limpio.strip(" .-\t\n") or ""


def pitido(tipo: str = "inicio") -> None:
    """Aviso sonoro breve para saber cuándo Nexo te escucha.

    ``inicio`` (tono agudo) cuando empieza a escuchar; ``capturado`` (tono
    grave) cuando ya detectó tu voz y está grabando.
    """
    tonos = {"inicio": (880, 70), "capturado": (620, 70)}
    frecuencia, duracion = tonos.get(str(tipo), tonos["inicio"])
    try:
        import winsound  # solo Windows; en otros sistemas no hay aviso

        winsound.Beep(int(frecuencia), int(duracion))
    except Exception:  # noqa: BLE001 - sin altavoz o sin winsound: silencio
        pass


def _es_error_de_red(exc: BaseException) -> bool:
    """True si la excepción parece un problema de red (no de la voz pedida)."""
    texto = f"{type(exc).__name__} {exc}".lower()
    pistas = (
        "connect",
        "connection",
        "timeout",
        "timed out",
        "noaudioreceived",
        "network",
        "getaddrinfo",
        "name resolution",
        "ssl",
        "clientconnector",
        "serverdisconnected",
        "unreachable",
        "dns",
    )
    return any(pista in texto for pista in pistas)


class MotorVoz:
    """Motor de voz del asistente.

    La API pública está pensada para usarse de forma concurrente:

    * :meth:`hablar` encola un texto y regresa de inmediato.
    * :meth:`detener` corta la reproducción actual y vacía la cola.
    * :meth:`esperar` bloquea hasta que no queden lecturas pendientes.
    * :meth:`escuchar` graba del micrófono y devuelve el texto reconocido.

    Ningún método lanza excepciones hacia afuera por problemas de audio o red;
    los fallos se registran con :mod:`logging`.
    """

    def __init__(self, config: Any = None) -> None:
        """Guarda la configuración y prepara el estado interno (sin tocar audio).

        :param config: objeto de configuración de Nexo (acceso por atributo o
            un diccionario). Se tolera ``None`` o una configuración incompleta.
        """
        self._config = config
        self._bloqueo = threading.Lock()
        self._cond = threading.Condition(self._bloqueo)
        self._cola: "queue.Queue[Any]" = queue.Queue()
        self._pendientes = 0
        self._hilo: Optional[threading.Thread] = None
        self._corte = threading.Event()
        self._cerrado = False

        self._bloqueo_audio = threading.Lock()
        self._bloqueo_mezclador = threading.Lock()
        self._mezclador_estado: Optional[bool] = None

        self._bloqueo_temp = threading.Lock()
        self._carpeta: Optional[Path] = None

        self._bloqueo_stt = threading.Lock()
        # Idioma con el que se aceptó la última transcripción múltiple.
        self._ultimo_idioma_reconocido = ""
        # Idioma detectado del último texto leído (para elegir castellano o inglés).
        self._idioma_voz_actual = ""
        self._stt_cache: Optional[bool] = None

        self._bloqueo_avisos = threading.Lock()
        self._avisos: set[str] = set()

        # ¿Existe al menos una ruta de TTS (neuronal o local)?
        self._tts_disponible = bool(
            (_edge_tts is not None and _pygame is not None) or _pyttsx3 is not None
        )

    # ------------------------------------------------------------------
    # Estado general
    # ------------------------------------------------------------------
    @property
    def disponible(self) -> bool:
        """``True`` si el motor puede leer texto en voz alta con algún método."""
        return bool(self._tts_disponible and not self._cerrado)

    def voces_disponibles(self) -> list[str]:
        """Voces que ofrece el motor, en orden de preferencia.

        Son las voces neuronales en línea en español: la configurada en
        ``config.voz_nombre`` (si es válida) primero y después las alternativas
        preferentes. Las voces SAPI locales sólo se usan como respaldo
        automático, porque en este equipo son en inglés.
        """
        try:
            voces = self._voces_candidatas()
        except Exception:  # noqa: BLE001 - la interfaz nunca debe romperse por esto
            log.debug("No se pudieron calcular las voces; se usa la lista fija.")
            voces = []
        return voces or list(VOCES_PREFERIDAS)

    # ------------------------------------------------------------------
    # Texto a voz
    # ------------------------------------------------------------------
    def hablar(
        self,
        texto: str,
        al_terminar: Optional[Callable[[], None]] = None,
        voz: Optional[str] = None,
    ) -> None:
        """Encola ``texto`` para leerlo en voz alta y regresa de inmediato.

        :param voz: voz neuronal concreta para este texto (por ejemplo
            ``en-US-AriaNeural`` para inglés). Si se omite, se usa la voz de
            la configuración.

        No bloquea y es seguro llamarlo desde cualquier hilo. El callback
        ``al_terminar`` (sin argumentos) se invoca cuando la lectura de ese
        texto termina, falla o se cancela con :meth:`detener`.

        Se respeta ``config.voz_activa``: si la voz está desactivada no se
        reproduce nada, pero el callback se invoca igualmente para no dejar
        colgada a la interfaz.
        """
        try:
            # Sin markdown: el motor leería «asterisco asterisco» en voz alta.
            limpio = limpiar_para_voz(str(texto or ""))
        except Exception:  # noqa: BLE001
            limpio = str(texto or "").strip()
        if not limpio:
            log.debug("hablar(): texto vacío; se ignora.")
            return

        # Voz automática por idioma: si el texto es inglés claro, se lee con voz
        # inglesa (la elegida o una del mismo género que la voz española).
        if not voz:
            idioma_detectado = idioma_de_texto(limpio)
            if idioma_detectado:
                self._idioma_voz_actual = idioma_detectado
            if self._idioma_voz_actual == "en":
                voz = self._voz_ingles_actual()

        with self._cond:
            if self._cerrado:
                log.debug("hablar(): el motor de voz está cerrado; texto descartado.")
                return
            if not self._voz_activa():
                log.debug("hablar(): la voz está desactivada en la configuración.")
                self._invocar(al_terminar)
                return
            self._corte.clear()
            self._pendientes += 1
            self._asegurar_hilo()
            preferida = str(voz or "").strip()
            self._cola.put(
                _Trabajo(
                    limpio,
                    al_terminar if callable(al_terminar) else None,
                    preferida if self._voz_valida(preferida) else None,
                )
            )
            self._cond.notify_all()
        log.debug("hablar(): encolado (%d caracteres, %d pendientes).", len(limpio), self._pendientes)

    def detener(self) -> None:
        """Corta la reproducción actual y vacía la cola de textos pendientes."""
        with self._cond:
            self._corte.set()
            self._cond.notify_all()
        self._parar_audio()
        for callback in self._drenar_cola():
            self._invocar(callback)
        log.debug("detener(): reproducción cancelada y cola vaciada.")

    def esperar(self, timeout: float = 30.0) -> None:
        """Espera hasta que no queden textos pendientes de leer.

        :param timeout: segundos máximos a esperar (no lanza si se agota).
        """
        try:
            limite = float(timeout)
        except (TypeError, ValueError):
            limite = 30.0
        if limite < 0.0:
            limite = 0.0
        fin = time.monotonic() + limite
        with self._cond:
            while self._pendientes > 0:
                restante = fin - time.monotonic()
                if restante <= 0.0:
                    log.debug("esperar(): se agotó el tiempo con %d pendientes.", self._pendientes)
                    return
                self._cond.wait(restante)

    def probar_tts(self, texto: str = "Hola, soy tu asistente.") -> bool:
        """Reproduce ``texto`` de forma síncrona para comprobar la voz.

        Pensado para un botón "Probar voz" de la interfaz. Devuelve ``True`` si
        se pudo sintetizar y reproducir con alguna de las voces disponibles.
        No lanza excepciones.
        """
        if self._cerrado:
            log.debug("probar_tts(): el motor está cerrado.")
            return False
        if not self.disponible:
            self._avisar("tts_ausente", "probar_tts(): no hay ninguna voz disponible.")
            return False
        try:
            limpio = str(texto or "").strip() or "Hola, soy tu asistente."
            # Silenciar lo que hubiera en curso y habilitar la reproducción.
            self.detener()
            with self._cond:
                self._corte.clear()

            ruta: Optional[str] = None
            try:
                ruta = self._generar_mp3(limpio)
            except Exception as exc:  # noqa: BLE001 - se intenta la voz local
                self._avisar(
                    "tts_neuronal",
                    f"La voz neuronal falló ({type(exc).__name__}: {exc}); se usa la voz local.",
                )
                ruta = None

            if ruta:
                try:
                    return bool(self._reproducir(ruta))
                finally:
                    self._borrar(ruta)
            return bool(self._hablar_local(limpio))
        except Exception as exc:  # noqa: BLE001 - la interfaz espera un booleano
            log.warning("probar_tts() no pudo completarse: %s", exc)
            return False

    # ------------------------------------------------------------------
    # Voz a texto
    # ------------------------------------------------------------------
    def escuchar(
        self,
        segundos_max: float = 30.0,
        silencio_fin: float = 2.0,
        umbral: Optional[float] = None,
        idioma: Optional[str] = None,
        cancelar: Optional[threading.Event] = None,
    ) -> str:
        """Graba del micrófono y devuelve el texto reconocido (bloqueante).

        La grabación termina cuando se detecta ``silencio_fin`` segundos de
        silencio después de haber oído voz, o al agotar ``segundos_max``.

        :param segundos_max: duración máxima de la escucha, en segundos.
        :param silencio_fin: silencio consecutivo que cierra la frase.
        :param umbral: nivel RMS que cuenta como voz. Si es ``None`` se
            autocalibra midiendo 0.4 s de ruido ambiente.
        :param idioma: idioma en el que se habla («es», «en», «en-US»...).
            Por defecto español.
        :param cancelar: evento que, al activarse, corta la escucha de inmediato
            y hace que el método devuelva ``""``.
        :return: texto reconocido, o ``""`` si no se entendió, no hay
            micrófono o algo falló. **Nunca lanza excepciones.**
        """
        try:
            if not self._stt_activado():
                log.debug("escuchar(): el reconocimiento está desactivado en la configuración.")
                return ""
            if not self.stt_disponible():
                self._avisar("stt_ausente", "escuchar(): no hay micrófono o reconocimiento disponible.")
                return ""
            if not self._bloqueo_stt.acquire(blocking=False):
                self._avisar("stt_ocupado", "escuchar(): ya hay una escucha en curso; se ignora la nueva.")
                return ""
            try:
                return self._escuchar_impl(segundos_max, silencio_fin, umbral, idioma, cancelar)
            finally:
                self._bloqueo_stt.release()
        except Exception as exc:  # noqa: BLE001 - contrato: nunca lanzar
            log.warning("escuchar() falló de forma inesperada: %s", exc)
            return ""

    def escuchar_idiomas(
        self,
        idiomas,
        segundos_max: float = 30.0,
        silencio_fin: float = 2.0,
        umbral: Optional[float] = None,
        cancelar: Optional[threading.Event] = None,
    ) -> tuple[str, str]:
        """Graba una vez y transcribe en varios idiomas; devuelve (idioma, texto).

        Se usa en el modo intérprete: así no importa en qué idioma hable cada
        persona, porque el audio se reconoce en ambos y se elige la mejor
        transcripción. **Nunca lanza excepciones.**
        """
        lista = [codigo_reconocimiento(idioma) for idioma in (idiomas or []) if idioma]
        lista = list(dict.fromkeys(lista))
        if not lista:
            return "", ""
        idioma_por_defecto = lista[0]
        try:
            if not self._stt_activado():
                return idioma_por_defecto, ""
            if not self.stt_disponible():
                self._avisar(
                    "stt_ausente",
                    "escuchar_idiomas(): no hay micrófono o reconocimiento disponible.",
                )
                return idioma_por_defecto, ""
            if not self._bloqueo_stt.acquire(blocking=False):
                self._avisar(
                    "stt_ocupado",
                    "escuchar_idiomas(): ya hay una escucha en curso; se ignora la nueva.",
                )
                return idioma_por_defecto, ""
            try:
                texto = self._escuchar_impl(
                    segundos_max, silencio_fin, umbral, idioma_por_defecto, cancelar, lista
                )
                return self._ultimo_idioma_reconocido or idioma_por_defecto, texto
            finally:
                self._bloqueo_stt.release()
        except Exception as exc:  # noqa: BLE001 - contrato: nunca lanzar
            log.warning("escuchar_idiomas() falló: %s", exc)
            return idioma_por_defecto, ""

    def reconocer_audio(
        self, audio: bytes, frecuencia: int = 16000, idiomas: Optional[list[str]] = None
    ) -> tuple[str, str]:
        """Transcribe un audio ya grabado (por ejemplo, del sistema).

        No usa el micrófono: sirve para el audio del sistema (WASAPI loopback),
        que entrega bloques PCM. Devuelve ``(idioma, texto)``; nunca lanza.
        """
        try:
            if not audio or not self._stt_activado() or _sr is None:
                return "", ""
            lista = [
                codigo_reconocimiento(idioma) for idioma in (idiomas or ["es-ES"]) if idioma
            ]
            lista = list(dict.fromkeys(lista))[:3] or ["es-ES"]
            frecuencia = int(frecuencia or 16000)
            if len(lista) == 1:
                texto = self._reconocer_wav(audio, frecuencia, lista[0])
                return lista[0], texto
            return self._reconocer_varios(audio, frecuencia, lista)
        except Exception as exc:  # noqa: BLE001 - contrato: nunca lanzar
            log.warning("reconocer_audio() falló: %s", exc)
            return "", ""

    def stt_disponible(self) -> bool:
        """``True`` si hay librerías y micrófono para reconocer voz."""
        if self._cerrado:
            return False
        if self._bloqueo_stt.locked():
            # Una escucha en curso ya está usando el micrófono.
            return bool(self._stt_cache)
        if self._stt_cache is not None:
            return self._stt_cache
        disponible = bool(_sr is not None and _sounddevice is not None and _np is not None)
        if disponible:
            try:
                dispositivo = _sounddevice.query_devices(kind="input")
                disponible = bool(dispositivo)
            except Exception as exc:  # noqa: BLE001 - sin dispositivo por defecto
                log.debug("No se encontró micrófono: %s", exc)
                disponible = False
        self._stt_cache = disponible
        if not disponible:
            log.debug("El reconocimiento de voz no está disponible.")
        return disponible

    def cerrar(self) -> None:
        """Detiene la voz, termina el hilo de trabajo y libera el audio.

        Es idempotente y no lanza excepciones.
        """
        with self._cond:
            if self._cerrado:
                return
            self._cerrado = True
            self._corte.set()
            hilo = self._hilo
            self._cond.notify_all()
        self._parar_audio()
        for callback in self._drenar_cola():
            self._invocar(callback)
        try:
            self._cola.put_nowait(_CENTINELA)
        except Exception:  # noqa: BLE001
            pass
        if hilo is not None and hilo.is_alive() and hilo is not threading.current_thread():
            hilo.join(timeout=3.0)
            if hilo.is_alive():
                log.debug("El hilo de voz sigue activo; queda como demonio hasta salir.")
        self._detener_mezclador()
        self._limpiar_carpeta()
        log.debug("cerrar(): motor de voz cerrado.")

    # ------------------------------------------------------------------
    # Configuración
    # ------------------------------------------------------------------
    def _cfg(self, nombre: str, defecto: Any = None) -> Any:
        """Lee un valor de la configuración tolerando objetos y diccionarios."""
        configuracion = self._config
        if configuracion is None:
            return defecto
        if isinstance(configuracion, dict):
            return configuracion.get(nombre, defecto)
        valor = getattr(configuracion, nombre, None)
        if valor is not None:
            return valor
        obtenedor = getattr(configuracion, "get", None)
        if callable(obtenedor):
            try:
                valor = obtenedor(nombre, defecto)
                if valor is not None:
                    return valor
            except Exception:  # noqa: BLE001
                pass
        return defecto

    def _voz_ingles_actual(self) -> str:
        """Voz inglesa: la elegida en Ajustes o una del mismo género que la española."""
        from .voces import VOZ_EN_FEMENINO, voz_ingles_para

        preferida = str(self._cfg("voz_ingles", "") or "").strip()
        espanol = str(self._cfg("voz_nombre", "") or "").strip()
        return voz_ingles_para(espanol or None, preferida or None) or VOZ_EN_FEMENINO

    def _voz_activa(self) -> bool:
        return bool(self._cfg("voz_activa", True))

    def _stt_activado(self) -> bool:
        return bool(self._cfg("stt_habilitado", True))

    def _rate(self) -> str:
        """Traduce ``config.voz_velocidad`` al parámetro ``rate`` de edge-tts.

        La velocidad neutra es 175 (``+0%``); cada unidad extra equivale a 1 %
        más rápido, de modo que 200 produce ``+25%`` (y 150, ``-25%``).
        """
        try:
            velocidad = float(self._cfg("voz_velocidad", _VELOCIDAD_NEUTRA))
        except (TypeError, ValueError):
            velocidad = _VELOCIDAD_NEUTRA
        try:
            porcentaje = int(round(velocidad - _VELOCIDAD_NEUTRA))
        except (ValueError, OverflowError):
            porcentaje = 0
        porcentaje = max(-50, min(100, porcentaje))
        return f"{porcentaje:+d}%"

    def _volumen(self) -> float:
        """Volumen de reproducción normalizado entre 0.0 y 1.0."""
        try:
            volumen = float(self._cfg("voz_volumen", 1.0))
        except (TypeError, ValueError):
            volumen = 1.0
        if volumen != volumen:  # NaN
            return 1.0
        return max(0.0, min(1.0, volumen))

    def _velocidad_wpm(self) -> int:
        """Velocidad en palabras por minuto para la voz local (SAPI)."""
        try:
            wpm = int(round(float(self._cfg("voz_velocidad", _VELOCIDAD_NEUTRA))))
        except (TypeError, ValueError):
            wpm = int(_VELOCIDAD_NEUTRA)
        return max(80, min(450, wpm))

    @staticmethod
    def _voz_valida(voz: str) -> bool:
        """Acepta las voces preferentes y cualquier voz neuronal de edge-tts."""
        if not voz:
            return False
        if voz in VOCES_PREFERIDAS:
            return True
        return "neural" in voz.lower() and "-" in voz

    def _voces_candidatas(self, preferida: Optional[str] = None) -> list[str]:
        """Lista de voces a intentar, en orden.

        Si se pide una voz concreta (por ejemplo la inglesa al traducir al
        inglés), se intenta primero esa.
        """
        candidatas: list[str] = []
        solicitada = str(preferida or "").strip()
        if solicitada and self._voz_valida(solicitada):
            candidatas.append(solicitada)
        elegida = str(self._cfg("voz_nombre", "") or "").strip()
        if elegida:
            if self._voz_valida(elegida):
                if elegida not in candidatas:
                    candidatas.append(elegida)
            else:
                self._avisar(
                    "voz_config",
                    f"La voz configurada '{elegida}' no es una voz neuronal válida; "
                    f"se usará {VOZ_PREDETERMINADA}.",
                )
        for voz in VOCES_PREFERIDAS:
            if voz not in candidatas:
                candidatas.append(voz)
        return candidatas

    # ------------------------------------------------------------------
    # Hilo de trabajo y cola
    # ------------------------------------------------------------------
    def _asegurar_hilo(self) -> None:
        """Crea el hilo demonio de reproducción si aún no existe (con el lock tomado)."""
        if self._hilo is not None and self._hilo.is_alive():
            return
        self._hilo = threading.Thread(
            target=self._bucle,
            name="nexo-voz",
            daemon=True,
        )
        self._hilo.start()
        log.debug("Hilo de voz iniciado.")

    def _bucle(self) -> None:
        """Consume la cola de textos hasta que llegue el centinela de cierre."""
        while True:
            item = self._cola.get()
            if item is _CENTINELA:
                break
            try:
                if not self._corte.is_set():
                    self._procesar(item.texto, item.voz)
            except Exception as exc:  # noqa: BLE001 - el hilo no debe morir
                log.warning("Fallo inesperado al leer en voz alta: %s", exc)
            finally:
                with self._cond:
                    self._pendientes = max(0, self._pendientes - 1)
                    self._cond.notify_all()
                self._invocar(item.al_terminar)

    def _procesar(self, texto: str, voz: Optional[str] = None) -> None:
        """Genera y reproduce un texto; si la red falla usa la voz local."""
        ruta: Optional[str] = None
        try:
            try:
                ruta = self._generar_mp3(texto, voz=voz)
            except Exception as exc:  # noqa: BLE001 - se degrada a pyttsx3
                self._avisar(
                    "tts_neuronal",
                    f"El TTS neuronal no está disponible ({type(exc).__name__}: {exc}); "
                    "se usa la voz local (SAPI).",
                )
                ruta = None
            if ruta:
                if self._corte.is_set():
                    return
                if self._reproducir(ruta):
                    return
                if self._corte.is_set():
                    return
            if self._corte.is_set():
                return
            if self._hablar_local(texto, voz):
                return
            self._avisar("tts_sin_voz", "No se pudo leer el texto en voz alta (TTS no disponible).")
        finally:
            if ruta:
                self._borrar(ruta)

    def _drenar_cola(self) -> list[Optional[Callable[[], None]]]:
        """Vacía la cola pendiente y devuelve los callbacks de lo descartado."""
        callbacks: list[Optional[Callable[[], None]]] = []
        while True:
            try:
                item = self._cola.get_nowait()
            except queue.Empty:
                break
            if item is _CENTINELA:
                try:
                    self._cola.put_nowait(_CENTINELA)
                except Exception:  # noqa: BLE001
                    pass
                break
            callbacks.append(item.al_terminar)
            with self._cond:
                self._pendientes = max(0, self._pendientes - 1)
                self._cond.notify_all()
        return callbacks

    def _invocar(self, callback: Optional[Callable[[], None]]) -> None:
        """Ejecuta un callback del usuario sin dejar que tumbe al hilo de voz."""
        if callback is None:
            return
        try:
            callback()
        except Exception:  # noqa: BLE001 - un callback roto no debe romper el motor
            log.exception("El callback de voz lanzó una excepción.")

    # ------------------------------------------------------------------
    # Síntesis (edge-tts)
    # ------------------------------------------------------------------
    def _generar_mp3(
        self, texto: str, ruta: Optional[str] = None, voz: Optional[str] = None
    ) -> str:
        """Sintetiza ``texto`` y devuelve la ruta del MP3 generado.

        Método interno compartido por el hilo de voz y por las pruebas.
        Lanza excepción si ninguna voz pudo sintetizar el audio.
        """
        if _edge_tts is None:
            raise RuntimeError("la librería edge-tts no está instalada")
        limpio = str(texto or "").strip()
        if not limpio:
            raise ValueError("texto vacío")
        destino = ruta or self._ruta_temp(".mp3")
        if not destino:
            raise RuntimeError("no se pudo preparar la carpeta temporal")

        errores: list[str] = []
        for voz_actual in self._voces_candidatas(voz):
            try:
                self._sintetizar_sincrono(limpio, voz_actual, destino)
                if os.path.exists(destino) and os.path.getsize(destino) > 0:
                    log.debug("MP3 generado con la voz %s.", voz_actual)
                    return destino
                errores.append(f"{voz_actual}: audio vacío")
            except Exception as exc:  # noqa: BLE001 - se prueba la siguiente voz
                errores.append(f"{voz_actual}: {type(exc).__name__}: {exc}")
                if _es_error_de_red(exc):
                    # Sin conexión no tiene sentido seguir probando voces.
                    break
        raise RuntimeError("edge-tts no pudo sintetizar (" + "; ".join(errores) + ")")

    def _sintetizar_sincrono(self, texto: str, voz: str, ruta: str) -> None:
        """Ejecuta la corrutina de síntesis aunque el hilo ya tenga un bucle activo."""
        corrutina = self._sintetizar(texto, voz, ruta)
        tener_bucle = True
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            tener_bucle = False
        if not tener_bucle:
            asyncio.run(corrutina)
            return

        resultado: dict[str, BaseException] = {}

        def _correr_en_hilo() -> None:
            try:
                asyncio.run(corrutina)
            except BaseException as exc:  # noqa: BLE001 - se repropaga en el hilo original
                resultado["error"] = exc

        auxiliar = threading.Thread(target=_correr_en_hilo, name="nexo-voz-async", daemon=True)
        auxiliar.start()
        auxiliar.join()
        error = resultado.get("error")
        if error is not None:
            raise error

    async def _sintetizar(self, texto: str, voz: str, ruta: str) -> None:
        """Genera el MP3 con edge-tts (asíncrono)."""
        opciones: dict[str, Any] = {
            "rate": self._rate(),
            "connect_timeout": 10.0,
            "receive_timeout": 60.0,
        }
        try:
            comunicador = _edge_tts.Communicate(texto, voz, **opciones)
        except TypeError:
            # Versiones antiguas de edge-tts no aceptan los timeouts.
            comunicador = _edge_tts.Communicate(texto, voz, rate=opciones["rate"])
        await asyncio.wait_for(comunicador.save(ruta), timeout=90.0)

    # ------------------------------------------------------------------
    # Reproducción (pygame.mixer)
    # ------------------------------------------------------------------
    def _iniciar_mezclador(self) -> bool:
        """Inicializa ``pygame.mixer`` una sola vez y de forma tolerante a fallos."""
        with self._bloqueo_mezclador:
            if self._mezclador_estado is not None:
                return self._mezclador_estado
            if _pygame is None:
                self._mezclador_estado = False
                return False
            try:
                if not _pygame.mixer.get_init():
                    _pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=1024)
                self._mezclador_estado = bool(_pygame.mixer.get_init())
            except Exception as exc:  # noqa: BLE001 - sin tarjeta de audio, por ejemplo
                log.warning("No se pudo iniciar el reproductor de audio: %s", exc)
                self._mezclador_estado = False
            return self._mezclador_estado

    def _reproducir(self, ruta: str, corte_extra: Optional[threading.Event] = None) -> bool:
        """Reproduce un MP3 y espera a que termine (bloqueante, serializado).

        Devuelve ``True`` si sonó completo; ``False`` si no se pudo reproducir o
        si se canceló con :meth:`detener`.
        """
        with self._bloqueo_audio:
            if self._corte.is_set():
                return False
            if not self._iniciar_mezclador():
                return False
            try:
                _pygame.mixer.music.load(ruta)
                _pygame.mixer.music.set_volume(self._volumen())
                _pygame.mixer.music.play()
            except Exception as exc:  # noqa: BLE001 - se cae a la voz local
                log.warning("pygame no pudo reproducir el audio: %s", exc)
                return False
            try:
                while _pygame.mixer.music.get_busy():
                    if self._corte.is_set() or (corte_extra is not None and corte_extra.is_set()):
                        break
                    time.sleep(0.05)
            except Exception as exc:  # noqa: BLE001
                log.debug("La reproducción se interrumpió: %s", exc)
            finally:
                try:
                    _pygame.mixer.music.stop()
                except Exception:  # noqa: BLE001
                    pass
                try:
                    _pygame.mixer.music.unload()
                except Exception:  # noqa: BLE001 - versiones antiguas no tienen unload
                    pass
            return not self._corte.is_set() and not (
                corte_extra is not None and corte_extra.is_set()
            )

    def _parar_audio(self) -> None:
        """Corta el audio inmediatamente (se puede llamar desde cualquier hilo)."""
        if _pygame is None:
            return
        try:
            if _pygame.mixer.get_init():
                _pygame.mixer.music.stop()
        except Exception:  # noqa: BLE001
            pass

    def _detener_mezclador(self) -> None:
        """Cierra pygame.mixer si estaba inicializado."""
        with self._bloqueo_mezclador:
            if _pygame is None or not self._mezclador_estado:
                return
            try:
                _pygame.mixer.quit()
            except Exception:  # noqa: BLE001
                pass
            self._mezclador_estado = False

    # ------------------------------------------------------------------
    # Voz local (pyttsx3 / SAPI)
    # ------------------------------------------------------------------
    def _hablar_local(self, texto: str, voz: Optional[str] = None) -> bool:
        """Narra ``texto`` con la voz SAPI local (respaldo sin Internet)."""
        if _pyttsx3 is None:
            return False
        motor = None
        com_inicializado = False
        com = None
        try:
            try:
                import pythoncom  # type: ignore[import-not-found]

                com = pythoncom
                pythoncom.CoInitialize()
                com_inicializado = True
            except Exception:  # noqa: BLE001 - pywin32 es opcional aquí
                com = None
            motor = _pyttsx3.init()
            try:
                motor.setProperty("rate", self._velocidad_wpm())
            except Exception:  # noqa: BLE001
                pass
            try:
                motor.setProperty("volume", self._volumen())
            except Exception:  # noqa: BLE001
                pass
            self._elegir_voz_local(motor, voz)
            motor.say(texto)
            motor.runAndWait()
            return True
        except Exception as exc:  # noqa: BLE001 - la voz local también puede fallar
            log.warning("La voz local (SAPI) falló: %s", exc)
            return False
        finally:
            if motor is not None:
                try:
                    motor.stop()
                except Exception:  # noqa: BLE001
                    pass
            if com_inicializado and com is not None:
                try:
                    com.CoUninitialize()
                except Exception:  # noqa: BLE001
                    pass

    @staticmethod
    def _elegir_voz_local(motor: Any, preferida: Optional[str] = None) -> None:
        """Elige la voz SAPI que mejor encaje con el idioma pedido.

        Sin ``preferida`` se busca español (comportamiento histórico); si se pide
        una voz inglesa (``en-US-...``), se busca una voz en inglés.
        """
        try:
            voces = motor.getProperty("voices") or []
        except Exception:  # noqa: BLE001
            return

        codigo = str(preferida or "").split("-")[0].strip().lower()
        claves: dict[str, tuple[str, ...]] = {
            "es": ("español", "spanish", "es-es", "es-mx"),
            "en": ("english", "inglés", "ingles", "en-us", "en-gb"),
            "pt": ("portugu", "pt-br", "pt-pt"),
            "fr": ("français", "francais", "french", "fr-fr"),
            "de": ("deutsch", "german", "de-de"),
        }
        buscadas = claves.get(codigo, claves["es"])

        for voz in voces:
            pistas = " ".join(
                str(parte)
                for parte in (
                    getattr(voz, "id", ""),
                    getattr(voz, "name", ""),
                    getattr(voz, "languages", []),
                )
            ).lower()
            if any(clave in pistas for clave in buscadas):
                try:
                    motor.setProperty("voice", voz.id)
                except Exception:  # noqa: BLE001
                    pass
                return

    # ------------------------------------------------------------------
    # Escucha (sounddevice + SpeechRecognition)
    # ------------------------------------------------------------------
    # ------------------------------------------------------------------
    def _mic_configurado(self) -> str:
        """Nombre del micrófono elegido en Ajustes ("" = predeterminado)."""
        try:
            if hasattr(self._config, "get"):
                return str(self._config.get("mic_nombre") or "")
            return str(getattr(self._config, "mic_nombre", "") or "")
        except Exception:  # noqa: BLE001
            return ""

    def _dispositivo_microfono(self) -> Optional[int]:
        return dispositivo_entrada(self._mic_configurado())

    def _avisos_sonoros(self) -> bool:
        try:
            if hasattr(self._config, "get"):
                return bool(self._config.get("avisos_sonoros", True))
            return bool(getattr(self._config, "avisos_sonoros", True))
        except Exception:  # noqa: BLE001
            return True

    def _pitido_escucha(self, tipo: str) -> None:
        """Pitido para saber cuándo empieza a escuchar y cuándo capta la voz."""
        if self._avisos_sonoros():
            pitido(tipo)

    def _escuchar_impl(
        self,
        segundos_max: float,
        silencio_fin: float,
        umbral: Optional[float],
        idioma: Optional[str] = None,
        cancelar: Optional[threading.Event] = None,
        idiomas: Optional[list[str]] = None,
    ) -> str:
        """Implementación bloqueante de :meth:`escuchar`."""
        try:
            maximo = float(segundos_max)
        except (TypeError, ValueError):
            maximo = 12.0
        if maximo != maximo:  # NaN
            maximo = 12.0
        maximo = min(60.0, max(0.5, maximo))
        try:
            silencio = float(silencio_fin)
        except (TypeError, ValueError):
            silencio = 1.4
        if silencio != silencio:  # NaN
            silencio = 1.4
        silencio = min(10.0, max(0.2, silencio))

        frecuencia = 16000
        bloque = 1600  # 100 ms a 16 kHz
        bloques_silencio = max(1, int(round(silencio / 0.1)))
        partes: list[bytes] = []
        previo: deque[bytes] = deque(maxlen=3)  # 0.3 s antes de detectar voz
        hablando = False
        silencio_contado = 0
        umbral_actual = 0.008
        inicio = time.monotonic()

        if umbral is not None:
            umbral_actual = self._normalizar_umbral(umbral)

        try:
            with abrir_microfono(
                device=self._dispositivo_microfono(),
                samplerate=frecuencia,
                channels=1,
                dtype="int16",
                blocksize=bloque,
            ) as flujo:
                if umbral is None:
                    # Autocalibración: 0.4 s de ruido ambiente.
                    medidas: list[float] = []
                    for _ in range(4):
                        datos, _desbordado = flujo.read(bloque)
                        medidas.append(_rms(datos))
                    ruido = sorted(medidas)[len(medidas) // 2]
                    umbral_actual = _umbral_desde_ruido(ruido)
                    log.debug(
                        "Umbral de silencio autocalibrado: %.4f (ruido %.4f)",
                        umbral_actual,
                        ruido,
                    )

                # Aviso sonoro: ya puede hablar.
                self._pitido_escucha("inicio")

                while (time.monotonic() - inicio) < maximo:
                    if cancelar is not None and cancelar.is_set():
                        log.debug("Escucha cancelada por el usuario.")
                        return ""
                    datos, _desbordado = flujo.read(bloque)
                    nivel = _rms(datos)
                    if not hablando:
                        previo.append(datos.tobytes())
                        if nivel >= umbral_actual:
                            hablando = True
                            partes.extend(previo)
                            previo.clear()
                            silencio_contado = 0
                            self._pitido_escucha("capturado")
                        continue
                    partes.append(datos.tobytes())
                    if nivel < umbral_actual * 0.65:  # histéresis ante pausas cortas
                        silencio_contado += 1
                    else:
                        silencio_contado = 0
                    if silencio_contado >= bloques_silencio:
                        break
        except Exception as exc:  # noqa: BLE001 - micrófono ocupado, sin permisos, etc.
            log.warning("No se pudo grabar del micrófono: %s", exc)
            return ""

        if not hablando or not partes:
            log.debug("No se detectó voz durante la escucha.")
            return ""

        audio = amplificar_audio(b"".join(partes))
        if len(audio) < frecuencia * 2 * 0.25:  # menos de 0.25 s: inútil
            return ""
        if idiomas:
            elegido, texto = self._reconocer_varios(audio, frecuencia, idiomas)
            self._ultimo_idioma_reconocido = elegido
            return texto

        self._ultimo_idioma_reconocido = codigo_reconocimiento(idioma)
        return self._reconocer_wav(audio, frecuencia, idioma)

    def _reconocer_varios(
        self, audio: bytes, frecuencia: int, idiomas: list[str]
    ) -> tuple[str, str]:
        """Transcribe el mismo audio en varios idiomas y elige la mejor versión."""
        from concurrent.futures import ThreadPoolExecutor

        from .idiomas import elegir_transcripcion

        lista = [codigo_reconocimiento(idioma) for idioma in idiomas if idioma]
        lista = list(dict.fromkeys(lista))[:3]
        if not lista:
            return "", ""

        candidatos: list[tuple[str, str]] = []
        try:
            with ThreadPoolExecutor(max_workers=len(lista)) as ejecutor:
                tareas = [
                    (idioma, ejecutor.submit(self._reconocer_wav, audio, frecuencia, idioma))
                    for idioma in lista
                ]
                for idioma, tarea in tareas:
                    try:
                        texto = tarea.result(timeout=45) or ""
                    except Exception:  # noqa: BLE001 - un idioma puede fallar
                        texto = ""
                    candidatos.append((idioma, texto))
        except Exception as exc:  # noqa: BLE001
            log.warning("No se pudo reconocer en varios idiomas: %s", exc)
            return "", ""

        return elegir_transcripcion(candidatos)

    def _reconocer_wav(self, audio: bytes, frecuencia: int, idioma: Optional[str] = None) -> str:
        """Escribe el WAV temporal y lo transcribe con Google en el idioma pedido."""
        ruta = self._ruta_temp(".wav")
        if not ruta:
            return ""
        try:
            with wave.open(str(ruta), "wb") as salida:
                salida.setnchannels(1)
                salida.setsampwidth(2)
                salida.setframerate(frecuencia)
                salida.writeframes(audio)

            if _sr is None:
                return ""
            reconocedor = _sr.Recognizer()
            with _sr.AudioFile(str(ruta)) as fuente:
                grabacion = reconocedor.record(fuente)
            try:
                texto = reconocedor.recognize_google(
                    grabacion, language=codigo_reconocimiento(idioma)
                )
            except _sr.UnknownValueError:
                log.debug("El servicio no entendió el audio.")
                return ""
            except _sr.RequestError as exc:
                self._avisar(
                    "stt_red",
                    f"El servicio de reconocimiento de voz no respondió: {exc}",
                )
                return ""
            return str(texto or "").strip()
        except Exception as exc:  # noqa: BLE001 - contrato: nunca lanzar
            log.warning("No se pudo reconocer el audio: %s", exc)
            return ""
        finally:
            self._borrar(ruta)

    @staticmethod
    def _normalizar_umbral(valor: Any) -> float:
        """Normaliza un umbral RMS (acepta escala 0-1 o amplitud int16)."""
        try:
            umbral = float(valor)
        except (TypeError, ValueError):
            return 0.008
        if umbral != umbral:  # NaN
            return 0.008
        if umbral <= 0.0:
            return 0.008
        if umbral > 1.0:
            umbral = umbral / 32768.0
        return max(0.001, min(0.9, umbral))

    # ------------------------------------------------------------------
    # Archivos temporales y avisos
    # ------------------------------------------------------------------
    def _ruta_temp(self, sufijo: str) -> Optional[str]:
        """Devuelve una ruta única dentro de la carpeta temporal de voz."""
        carpeta = self._carpeta_temp()
        if carpeta is None:
            return None
        return str(carpeta / f"{uuid.uuid4().hex}{sufijo}")

    def _carpeta_temp(self) -> Optional[Path]:
        """Crea (la primera vez) la carpeta temporal del motor."""
        with self._bloqueo_temp:
            if self._carpeta is not None and self._carpeta.exists():
                return self._carpeta
            if self._cerrado:
                return None
            try:
                self._carpeta = Path(tempfile.mkdtemp(prefix="nexo_voz_"))
            except Exception as exc:  # noqa: BLE001
                log.warning("No se pudo crear la carpeta temporal de voz: %s", exc)
                self._carpeta = None
                return None
            return self._carpeta

    @staticmethod
    def _borrar(ruta: Optional[str]) -> None:
        """Elimina un archivo temporal sin lanzar excepciones."""
        if not ruta:
            return
        try:
            os.remove(ruta)
        except OSError:
            pass

    def _limpiar_carpeta(self) -> None:
        """Borra la carpeta temporal completa al cerrar el motor."""
        with self._bloqueo_temp:
            carpeta = self._carpeta
            self._carpeta = None
        if carpeta is None:
            return
        try:
            shutil.rmtree(carpeta, ignore_errors=True)
        except Exception:  # noqa: BLE001
            pass

    def _avisar(self, clave: str, mensaje: str, nivel: int = logging.WARNING) -> None:
        """Registra un aviso una sola vez por ``clave`` (evita llenar el log)."""
        with self._bloqueo_avisos:
            repetido = clave in self._avisos
            self._avisos.add(clave)
        if repetido:
            log.debug(mensaje)
        else:
            log.log(nivel, mensaje)


class _MotorMudo(MotorVoz):
    """Motor de reserva que responde a la API sin hacer nada (nunca falla).

    Se usa sólo cuando :class:`MotorVoz` no pudo construirse; mantiene viva la
    interfaz aunque el audio no esté disponible.
    """

    def __init__(self) -> None:  # noqa: D401 - no llama a super().__init__
        log.debug("Se crea un motor de voz 'mudo'.")

    @property
    def disponible(self) -> bool:
        return False

    def voces_disponibles(self) -> list[str]:
        return []

    def hablar(
        self,
        texto: str,
        al_terminar: Optional[Callable[[], None]] = None,
        voz: Optional[str] = None,
    ) -> None:
        log.debug("Motor mudo: se ignora el texto a leer.")
        if callable(al_terminar):
            try:
                al_terminar()
            except Exception:  # noqa: BLE001
                log.exception("El callback de voz lanzó una excepción.")

    def detener(self) -> None:
        return None

    def esperar(self, timeout: float = 30.0) -> None:
        return None

    def escuchar(
        self,
        segundos_max: float = 30.0,
        silencio_fin: float = 2.0,
        umbral: Optional[float] = None,
        idioma: Optional[str] = None,
        cancelar: Optional[threading.Event] = None,
    ) -> str:
        return ""

    def escuchar_idiomas(
        self,
        idiomas=None,
        segundos_max: float = 12.0,
        silencio_fin: float = 1.4,
        umbral: Optional[float] = None,
        cancelar: Optional[threading.Event] = None,
    ) -> tuple[str, str]:
        return "", ""

    def stt_disponible(self) -> bool:
        return False

    def probar_tts(self, texto: str = "Hola, soy tu asistente.") -> bool:
        return False

    def cerrar(self) -> None:
        return None


def crear_motor(config: Any = None) -> MotorVoz:
    """Crea el motor de voz del asistente.

    Nunca lanza excepciones: si falta alguna librería o la configuración es
    inválida devuelve un motor "mudo" que responde a la misma API sin hacer
    nada.

    :param config: configuración de Nexo (acceso por atributo o diccionario).
    """
    try:
        return MotorVoz(config)
    except Exception as exc:  # noqa: BLE001 - contrato: nunca lanzar
        log.exception("No se pudo crear el motor de voz: %s", exc)
        try:
            return _MotorMudo()
        except Exception:  # noqa: BLE001 - último recurso
            return MotorVoz(None)


__all__ = ["MotorVoz", "crear_motor", "VOCES_PREFERIDAS", "VOZ_PREDETERMINADA"]
