"""Modo intérprete: traducción de conversaciones en tiempo real.

Encadena la escucha continua (``nexo.conversacion.BucleVoz``) con traducción por el
modelo: una persona habla, Nexo traduce en voz alta, y el turno siguiente escucha en
el idioma contrario, como un intérprete humano.
"""

from __future__ import annotations

import logging
import re
import threading
from typing import Callable, Optional, Sequence

from .conversacion import FRASES_PARADA, BucleVoz, normalizar
from .idiomas import (
    detectar_idioma as _detectar_idioma,
    elegir_transcripcion,  # noqa: F401 - reexportado para pruebas/utilidades
    palabras_de,
)

log = logging.getLogger(__name__)

IDIOMAS: dict[str, dict[str, str]] = {
    "es": {"nombre": "Español", "reconocimiento": "es-ES", "voz": "es-MX-DaliaNeural"},
    "en": {"nombre": "Inglés", "reconocimiento": "en-US", "voz": "en-US-AriaNeural"},
    "pt": {"nombre": "Portugués", "reconocimiento": "pt-BR", "voz": "pt-BR-FranciscaNeural"},
    "fr": {"nombre": "Francés", "reconocimiento": "fr-FR", "voz": "fr-FR-DeniseNeural"},
    "de": {"nombre": "Alemán", "reconocimiento": "de-DE", "voz": "de-DE-KatjaNeural"},
}

# Frases extra para terminar el modo intérprete.
FRASES_PARADA_INTERPRETE = FRASES_PARADA + (
    "terminar la interpretacion",
    "terminar interpretacion",
    "fin de la interpretacion",
    "terminar la traduccion",
)

# Idiomas habilitados en el modo intérprete.
# Solo español e inglés: el resto no daba resultados fiables (reconocimiento y
# voz) y multiplicaba las opciones sin aportar. El código sigue soportándolos
# por si se quieren rehabilitar más adelante.
IDIOMAS_INTERPRETE: dict[str, dict[str, str]] = {
    "es": IDIOMAS["es"],
    "en": IDIOMAS["en"],
}

# --- Pistas para detectar el idioma sin conexión ----------------------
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


def _palabras(texto: str) -> list[str]:
    return palabras_de(texto)


def detectar_idioma(texto: str, candidatos: Optional[Sequence[str]] = None) -> Optional[str]:
    """Adivina el idioma con pistas locales (delegado a :mod:`nexo.idiomas`)."""
    return _detectar_idioma(texto, candidatos)


# --- Limpieza de la traducción ---------------------------------------
_PREFIJOS = re.compile(
    r"^\s*(traducci[oó]n|translation|traduzir|traducir|english|ingl[eé]s|spanish|espa[nñ]ol|"
    r"portugu[eê]s|portugu[eé]s|fran[cç]ais|franc[eé]s|deutsch|alem[aá]n|texto|output)"
    r"\s*[:\-–]\s*",
    re.IGNORECASE,
)
_COMILLAS = "\"'“”‘’«»"


def limpiar_traduccion(texto: str) -> str:
    """Deja solo la traducción: sin etiquetas, sin comillas y sin líneas vacías."""
    limpio = str(texto or "").strip()
    if not limpio:
        return ""
    for _ in range(3):
        nuevo = _PREFIJOS.sub("", limpio).strip()
        if nuevo == limpio:
            break
        limpio = nuevo
    limpio = limpio.strip().strip(_COMILLAS).strip()
    limpio = " ".join(limpio.split())
    return limpio


# --- Números: que no se pierdan ni se conviertan ----------------------
_RE_NUMERO = re.compile(r"(?<![\w.,])\d+(?:[.,:]\d+)*(?![\w])")


def numeros_de(texto: str) -> list[str]:
    """Extrae los valores numéricos tal como aparecen (horas, precios, fechas)."""
    return _RE_NUMERO.findall(str(texto or ""))


def normalizar_numero(token: str) -> str:
    """Unifica formatos para comparar: 3,5 = 3.5; 1.500 = 1500 = 1,500."""
    limpio = str(token or "").replace(" ", "").strip()
    if not limpio:
        return ""
    if re.fullmatch(r"\d+[.,]\d{1,2}", limpio):
        return limpio.replace(",", ".")
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", limpio):
        return limpio.replace(".", "").replace(",", "")
    return limpio


def numeros_faltantes(origen: str, traduccion: str) -> list[str]:
    """Valores numéricos del original que no aparecen en la traducción."""
    disponibles = [normalizar_numero(t) for t in numeros_de(traduccion)]
    faltantes: list[str] = []
    for token in numeros_de(origen):
        clave = normalizar_numero(token)
        if clave in disponibles:
            disponibles.remove(clave)
        else:
            faltantes.append(token)
    return faltantes


class Traductor:
    """Traduce texto con el modelo configurado."""

    def __init__(self, config, cliente=None):
        self.config = config
        self._cliente = cliente

    def disponible(self) -> bool:
        if self._cliente is not None:
            return True
        return bool(getattr(self.config, "tiene_clave", False))

    def _obtener_cliente(self):
        if self._cliente is not None:
            return self._cliente
        from .llm import ClienteLLM

        # Se cachea: reutilizar la conexión HTTPS ahorra ~1 s por frase.
        self._cliente = ClienteLLM(self.config)
        return self._cliente

    def precalentar(self) -> None:
        """Abre la conexión con el proveedor antes del primer turno real.

        Se lanza en segundo plano al iniciar el intérprete: la primera
        traducción encuentra la conexión ya establecida.
        """
        try:
            cliente = self._obtener_cliente()
            cliente.conversar(
                [{"role": "user", "content": "Responde solo: ok"}],
                herramientas=None,
                max_tokens=4,
            )
            log.debug("Conexión del traductor precalentada.")
        except Exception as exc:  # noqa: BLE001 - es solo una optimización
            log.debug("No se pudo precalentar el traductor: %s", exc)

    def traducir(self, texto: str, destino: str, origen: Optional[str] = None) -> str:
        """Traduce ``texto`` al idioma ``destino``. Devuelve "" si falla.

        Los números son la debilidad típica de la traducción automática: aquí se
        verifican contra el original y, si se perdieron o cambiaron, se pide una
        corrección al modelo antes de decirlos en voz alta.
        """
        limpio = " ".join(str(texto or "").split())
        if not limpio:
            return ""
        nombre_destino = IDIOMAS.get(destino, {}).get("nombre", destino)
        nombre_origen = IDIOMAS.get(str(origen), {}).get("nombre") if origen else None

        primera = self._pedir_traduccion(limpio, nombre_destino, nombre_origen)
        if not primera:
            return ""
        faltantes = numeros_faltantes(limpio, primera)
        if not faltantes:
            return primera

        log.info("Se perdieron números en la traducción (%s); se pide corrección.", faltantes)
        return self._corregir_numeros(limpio, primera, faltantes, nombre_destino)

    # ------------------------------------------------------------------
    def _pedir_traduccion(self, limpio: str, nombre_destino: str, nombre_origen: Optional[str]) -> str:
        sistema = (
            f"Intérprete simultáneo. Traduce al {nombre_destino}. "
            "Responde SOLO la traducción, sin comillas ni notas. "
            "NUNCA conviertas a palabras ni cambies números, horas, fechas, precios ni "
            "cantidades: cópialos exactamente igual. Conserva nombres propios y el tono. "
            "Si ya está en el idioma de destino, devuélvelo igual."
        )
        contenido = limpio
        if nombre_origen:
            contenido = f"(Habla en {nombre_origen}.)\n{limpio}"

        try:
            cliente = self._obtener_cliente()
            resultado = cliente.conversar(
                [
                    {"role": "system", "content": sistema},
                    {"role": "user", "content": contenido},
                ],
                herramientas=None,
                max_tokens=220,
            )
        except Exception:  # noqa: BLE001 - el modo intérprete nunca debe romperse
            log.exception("No se pudo traducir")
            return ""

        return limpiar_traduccion(resultado.get("contenido") or "")

    def _corregir_numeros(
        self,
        original: str,
        traduccion: str,
        faltantes: list[str],
        nombre_destino: str,
    ) -> str:
        """Segunda pasada: reescribe la traducción sin perder los valores numéricos."""
        sistema = (
            f"Corrige una traducción al {nombre_destino}. "
            "Debe conservar EXACTAMENTE estos valores, tal cual están escritos: "
            + ", ".join(faltantes)
            + ". Responde SOLO la traducción corregida, sin explicaciones."
        )
        contenido = (
            f"Original:\n{original}\n\n"
            f"Traducción (le faltan datos):\n{traduccion}"
        )
        try:
            cliente = self._obtener_cliente()
            resultado = cliente.conversar(
                [
                    {"role": "system", "content": sistema},
                    {"role": "user", "content": contenido},
                ],
                herramientas=None,
                max_tokens=400,
            )
        except Exception:  # noqa: BLE001
            log.exception("No se pudo corregir la traducción")
            return traduccion

        corregida = limpiar_traduccion(resultado.get("contenido") or "")
        if not corregida:
            return traduccion
        # Solo se acepta la corrección si de verdad recupera números.
        if len(numeros_faltantes(original, corregida)) < len(faltantes):
            return corregida
        return traduccion


class Interprete:
    """Traducción alterna de una conversación entre dos idiomas."""

    def __init__(
        self,
        motor,
        config,
        *,
        idioma_a: str = "es",
        idioma_b: str = "en",
        on_texto: Optional[Callable[[str, str, str, str], None]] = None,
        on_estado: Optional[Callable[[str], None]] = None,
        on_fin: Optional[Callable[[str], None]] = None,
        traductor: Optional[Traductor] = None,
        max_silencios: int = 5,
    ):
        self.motor = motor
        self.config = config
        # Solo se habilitan español e inglés (ver IDIOMAS_INTERPRETE).
        self.idioma_a = idioma_a if idioma_a in IDIOMAS_INTERPRETE else "es"
        self.idioma_b = idioma_b if idioma_b in IDIOMAS_INTERPRETE else "en"
        if self.idioma_b == self.idioma_a:
            self.idioma_b = "en" if self.idioma_a == "es" else "es"
        self.traductor = traductor or Traductor(config)
        self._on_texto = on_texto
        self._on_estado = on_estado
        # Idioma que se está escuchando: el de la última persona que habló.
        # No se alterna por obligación: si alguien sigue en el mismo idioma,
        # Nexo sigue escuchándolo en ese idioma.
        self._escucha = self.idioma_a
        # Idioma de la última traducción: decide con qué VOZ se habla.
        self._voz_actual = self.idioma_b
        # Texto que Nexo acaba de decir: sirve para no confundir el eco del
        # altavoz con una persona hablando.
        self._ultima_traduccion = ""
        self._bucle = BucleVoz(
            motor,
            self._procesar,
            on_estado=self._estado,
            on_fin=on_fin,
            idioma=self._idioma_escucha,
            idiomas=self._idiomas_escucha,
            voz=self._voz_salida,
            max_silencios=max_silencios,
            frases_parada=FRASES_PARADA_INTERPRETE,
            silencio_fin=0.8,
            segundos_max=8.0,
            pausa_eco=0.3,
        )

    # ------------------------------------------------------------------
    def _estado(self, texto: str) -> None:
        """Avisa a la interfaz indicando el idioma que toca escuchar/hablar."""
        if self._on_estado is None:
            return
        try:
            nombre_actual = IDIOMAS[self.idioma_escucha]["nombre"]
            aviso = str(texto or "")
            if aviso.startswith("Escuchando"):
                aviso = f"Escuchando en {nombre_actual}…"
            elif aviso.startswith("Hablando"):
                aviso = "Traduciendo en voz alta…"
            elif aviso.startswith("Pensando"):
                aviso = "Traduciendo…"
            self._on_estado(aviso)
        except Exception:  # noqa: BLE001
            log.debug("on_estado falló", exc_info=True)

    def _es_eco(self, texto: str) -> bool:
        """True si lo transcrito parece la propia traducción de Nexo."""
        referencia = normalizar(self._ultima_traduccion)
        candidato = normalizar(texto)
        if len(candidato) < 8 or len(referencia) < 8:
            return False
        palabras_candidato = candidato.split()
        if len(palabras_candidato) < 2:
            return False
        palabras_referencia = set(referencia.split())
        comunes = sum(1 for palabra in palabras_candidato if palabra in palabras_referencia)
        return comunes / len(palabras_candidato) >= 0.6

    # ------------------------------------------------------------------
    @property
    def activo(self) -> bool:
        return self._bucle.activo

    @property
    def idioma_escucha(self) -> str:
        """Código corto del idioma en el que se está escuchando ahora."""
        return self._escucha

    def iniciar(self) -> bool:
        if self.activo:
            return False
        try:
            if not self.traductor.disponible():
                return False
        except Exception:  # noqa: BLE001
            return False
        self._escucha = self.idioma_a
        self._voz_actual = self.idioma_b
        arrancado = self._bucle.iniciar()
        if arrancado:
            # Calienta la conexión con el proveedor mientras el usuario empieza
            # a hablar: la primera traducción llega antes.
            try:
                threading.Thread(
                    target=self.traductor.precalentar,
                    name="nexo-traductor-warmup",
                    daemon=True,
                ).start()
            except Exception:  # noqa: BLE001
                log.debug("No se pudo lanzar el precalentamiento", exc_info=True)
        return arrancado

    def detener(self) -> None:
        self._bucle.detener()

    def esperar(self, timeout: float = 5.0) -> None:
        self._bucle.esperar(timeout)

    # ------------------------------------------------------------------
    def _idioma_escucha(self) -> str:
        return IDIOMAS[self._escucha]["reconocimiento"]

    def _idiomas_escucha(self) -> list[str]:
        """Idiomas con los que se reconoce cada turno (primero el esperado)."""
        otro = self.idioma_b if self._escucha == self.idioma_a else self.idioma_a
        return [IDIOMAS[self._escucha]["reconocimiento"], IDIOMAS[otro]["reconocimiento"]]

    def _voz_salida(self) -> str:
        """Voz neuronal del idioma al que se está traduciendo."""
        return IDIOMAS[self._voz_actual]["voz"]

    def _procesar(self, texto: str) -> str:
        """Traduce un turno y decide en qué idioma se escucha el siguiente."""
        # Si lo que se "oyó" es la propia traducción que Nexo acaba de decir,
        # se ignora: no es un turno nuevo ni debe cambiar la dirección.
        if self._es_eco(texto):
            log.info("Se ignoró el eco de la propia voz: %r", texto)
            return ""

        detectado = None
        # Solo se confía en la detección con frases de dos o más palabras.
        if len(_palabras(texto)) >= 2:
            try:
                detectado = detectar_idioma(texto, [self.idioma_a, self.idioma_b])
            except Exception:  # noqa: BLE001
                log.debug("No se pudo detectar el idioma", exc_info=True)

        # Si la detección falla, se usa el idioma en que el motor ya había
        # reconocido el audio (reconocimiento doble), o el que se esperaba.
        reconocido = str(getattr(self._bucle, "ultimo_idioma", "") or "")
        reconocido = {
            IDIOMAS[codigo]["reconocimiento"]: codigo for codigo in IDIOMAS
        }.get(reconocido, reconocido)

        origen = detectado or (reconocido if reconocido in (self.idioma_a, self.idioma_b) else None)
        if origen not in (self.idioma_a, self.idioma_b):
            origen = self._escucha
        destino = self.idioma_b if origen == self.idioma_a else self.idioma_a

        # El siguiente turno sigue escuchando el idioma que se está hablando:
        # así una persona puede hablar varias veces seguidas en el mismo idioma.
        self._escucha = origen
        self._voz_actual = destino

        traduccion = ""
        try:
            traduccion = self.traductor.traducir(texto, destino, origen)
        except Exception:  # noqa: BLE001
            log.exception("Fallo al traducir el turno")

        if self._on_texto is not None:
            try:
                self._on_texto(origen, texto, destino, traduccion)
            except Exception:  # noqa: BLE001
                log.debug("on_texto falló", exc_info=True)

        self._ultima_traduccion = traduccion

        if not traduccion:
            return "No pude traducir eso. ¿Puedes repetirlo?"
        return traduccion
