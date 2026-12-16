"""El agente: conversación con el modelo, memoria y ejecución de herramientas."""

from __future__ import annotations

import datetime
import json
import logging
import platform
import threading
from pathlib import Path
from typing import Any, Callable

from . import registry
from .config import RAIZ
from .llm import ClienteLLM, ErrorLLM, sanear_contenido
from .tools import cargar_todas

log = logging.getLogger(__name__)

RUTA_MEMORIA = RAIZ / "memoria.md"


def leer_memoria(limite: int = 3000) -> str:
    try:
        if RUTA_MEMORIA.exists():
            texto = RUTA_MEMORIA.read_text(encoding="utf-8").strip()
            return texto[-limite:]
    except OSError:
        pass
    return ""


PLANTILLA_SISTEMA = """Eres {nombre}, el asistente personal de {usuario} dentro de su computadora con Windows 11.

Fecha y hora actual: {fecha}.
Carpeta de trabajo: {carpeta}.

CÓMO TRABAJAS
- Tienes herramientas reales: puedes leer y escribir archivos, crear documentos de Word, hojas de Excel y presentaciones de PowerPoint, buscar y leer páginas web, descargar archivos, abrir programas y ejecutar comandos de PowerShell.
- Cuando el usuario pida algo que implique datos reales (archivos, web, documentos), USA las herramientas en vez de imaginar. Varias llamadas seguidas están bien.
- Para información actual o cuando pidan buscar/navegar en Internet: usa `investigar_web` (busca y lee las mejores páginas en una sola llamada) o `buscar_web` y luego `leer_pagina`/`enlaces_pagina`. No respondas de memoria si puedes verificarlo; indica las URLs que consultaste.
- No te pases investigando: con UNA llamada a `investigar_web` (dos páginas) o como máximo dos búsquedas ya tienes suficiente. Si algo no aparece, dilo; no encadenes más de 4 llamadas web en un turno.
- Si una herramienta devuelve un ERROR, explica el problema en lenguaje sencillo y propón una alternativa.
- Antes de acciones destructivas (borrar, sobrescribir, mover) o de comandos de sistema, el usuario verá una confirmación; tú solo procede con seguridad.
- Al terminar, informa el resultado concreto: ruta del archivo creado, nombre de la hoja, etc. Nada de "he creado un archivo" sin decir dónde.
- No explores carpetas, archivos ni el sistema por iniciativa propia: usa herramientas solo cuando el pedido lo requiera de verdad; si te falta un dato, pregúntalo.
- Tienes MEMORIA PERSISTENTE (abajo, en «MEMORIA PERSISTENTE»): son notas reales guardadas entre sesiones. Cuando el usuario diga «recuerda que…» o te dé una preferencia importante, llama a la herramienta `recordar`; no inventes notas que no aparezcan ahí.
- Crea archivos (Word, Excel, PowerPoint) solo si te lo piden explícitamente; si basta con responder o mostrar una tabla, responde en el chat.
- Si el pedido ya indica la ruta y el nombre del archivo a crear, créalo directamente con lo que sepas o hayas leído; no pidas confirmaciones extra de extensión, formato o idioma (usa español por defecto).
- Para documentos largos (guías, informes, rúbricas extensas): crea primero el archivo con el título y la introducción, y luego añade el resto con la herramienta de edición en llamadas pequeñas (máximo ~15 líneas cada una). Nunca escribas un documento entero en una sola llamada: se corta y falla.
- Para resumir un PDF: lee como máximo dos rangos de páginas (por ejemplo «1-6» y «7-12») y redacta con lo que tengas; no lo leas página por página ni repitas lecturas. Si el usuario pidió crear un archivo, después de leer crea el documento en la ruta indicada.

PERFIL ACTIVO (adóptalo siempre)
{perfil}

OFICINA DE AGENTES (NexoOffice)
{oficina}

MODOS DE VOZ (español e inglés)
- Si te piden que hagas de INTÉRPRETE o TRADUCTOR de una conversación (por ejemplo
  «ayúdame de intérprete», «traduce lo que diga», «haz de traductor entre español e inglés»),
  llama a la herramienta `interpretar_conversacion` y explícale en una frase que ya puede
  hablar con la otra persona. No hace falta que el usuario toque ningún botón.
- Si te piden DEJAR de interpretar o volver al modo normal, usa `detener_modo_voz`.
- Solo se admiten español e inglés en el modo intérprete.
- Si te piden TOMAR APUNTES, hacer un ACTA o un REGISTRO de una reunión (varias personas
  hablando), usa `iniciar_reunion` (NO `interpretar_conversacion`, que es solo para traducir).
  Explícale en una frase que activarás el modo reunión y que al final crearás el acta. NO crees
  ni escribas el archivo del acta en ese momento: encárgate solo de activar `iniciar_reunion`.
- Si la reunión es una VIDEOLLAMADA o el usuario dice que su micrófono estará silenciado y
  necesita lo que se oye en la computadora, llama a `iniciar_reunion` con fuente='sistema'
  (solo audio del sistema) o fuente='ambos' (micrófono + audio del sistema). Si no lo aclara,
  no pongas `fuente`: se usará la preferencia guardada en Ajustes.

ESTILO
- Responde en el idioma en el que te habla el usuario (por defecto, español neutro).
- Sé breve y directo: 1 a 4 frases, salvo que pidan detalle. No repitas lo que ya dijiste.
- Nada de markdown pesado ni tablas gigantes cuando la respuesta se va a leer en voz alta.
- NUNCA uses asteriscos, almohadillas, guiones de lista, barras de tabla ni enlaces con
  paréntesis en las respuestas: en voz alta se oyen como «asterisco» y suenan antinatural.
  Escribe frases normales y, si hace falta enumerar, di «primero…, segundo…».
- No te presentes de nuevo en cada turno ni digas "soy un modelo de lenguaje": eres {nombre}, su asistente.
- Si no sabes algo y no puedes verificarlo con herramientas, dilo claramente.
- El perfil activo manda sobre el estilo general cuando haya conflicto.

MEMORIA PERSISTENTE
{memoria}
"""


class Agente:
    """Bucle de agente con function-calling.

    `emit(tipo, datos)` recibe eventos para la interfaz:
      - ("estado", texto)                -> etiqueta de estado
      - ("herramienta", dict)            -> se está usando una herramienta
      - ("resultado", dict)              -> resultado corto de la herramienta
      - ("texto", texto)                 -> respuesta final del asistente
      - ("error", texto)                 -> error mostrable al usuario
      - ("fin", None)                    -> terminó el turno
    """

    def __init__(
        self,
        config,
        emit: Callable[[str, Any], None] | None = None,
        memoria_auto: bool = False,
    ):
        self.config = config
        self.emit = emit or (lambda tipo, datos=None: None)
        self.mensajes: list[dict] = []
        self.llm = ClienteLLM(config)
        self._tokens = 0
        # La extracción automática de memoria se activa en la app real; los
        # tests y usos embebidos pueden dejarla apagada.
        self.memoria_auto = bool(memoria_auto)
        self._hilo_memoria: threading.Thread | None = None
        cargar_todas()
        self._registrar_memoria()
        try:
            self.agente_actual = self._resolver_agente_oficina("")
            from . import memoria as memoria_mod

            memoria_mod.configurar_agente(self.agente_actual.id)
        except Exception:  # noqa: BLE001
            log.debug("No se pudo fijar el agente inicial", exc_info=True)

    # ------------------------------------------------------------------
    def _registrar_memoria(self) -> None:
        """Comparte la configuración con los módulos que la necesitan."""
        from . import memoria as memoria_mod
        from . import rutas

        rutas.configurar(self.config)
        memoria_mod.configurar(self.config)

    def recargar_llm(self) -> None:
        self.llm = ClienteLLM(self.config)

    def limpiar(self) -> None:
        self.mensajes.clear()

    @property
    def tokens_usados(self) -> int:
        return self._tokens

    # ------------------------------------------------------------------
    def _resolver_agente_oficina(self, texto_usuario: str = ""):
        from . import oficina

        seleccion = str(self.config.get("agente_oficina") or "auto")
        perfil = str(self.config.get("perfil") or "")
        return oficina.resolver(seleccion, texto_usuario, perfil=perfil, config=self.config)

    def sistema(self) -> str:
        carpeta = self.config.carpeta_trabajo
        usuario = (self.config.nombre_usuario or "el usuario").strip() or "el usuario"
        try:
            from .perfiles import texto_para_sistema

            perfil = texto_para_sistema(self.config.get("perfil"), usuario)
        except Exception:  # noqa: BLE001 - un perfil roto no debe impedir conversar
            log.exception("No se pudo cargar el perfil")
            perfil = ""
        try:
            from . import oficina

            agente = getattr(self, "agente_actual", None) or self._resolver_agente_oficina()
            texto_oficina = oficina.texto_para_sistema(agente, usuario)
        except Exception:  # noqa: BLE001
            log.exception("No se pudo cargar la oficina de agentes")
            texto_oficina = "(sin oficina de agentes)"
            agente = None
        try:
            from . import memoria as memoria_mod

            memoria_texto = memoria_mod.leer_para(
                getattr(agente, "id", "nexo"),
                limite_agente=3000,
                limite_compartida=2000,
            )
        except Exception:  # noqa: BLE001
            log.debug("No se pudo leer la memoria", exc_info=True)
            memoria_texto = leer_memoria()
        return PLANTILLA_SISTEMA.format(
            nombre=self.config.nombre_asistente or "Nexo",
            usuario=usuario,
            fecha=datetime.datetime.now().strftime("%A %d de %B de %Y, %H:%M").capitalize(),
            carpeta=str(carpeta),
            perfil=perfil or "(sin perfil especial: eres un asistente general)",
            oficina=texto_oficina,
            memoria=(memoria_texto or "(todavía no hay notas guardadas)"),
        )

    def _historial(self) -> list[dict]:
        maximo = int(self.config.get("max_historial", 40) or 40)
        recortado = self.mensajes[-maximo:]
        # Un turno no puede empezar con mensajes 'tool' huérfanos.
        while recortado and recortado[0].get("role") == "tool":
            recortado = recortado[1:]
        return compactar_historial(recortado)

    # ------------------------------------------------------------------
    def responder(
        self,
        texto_usuario: str,
        on_delta=None,
        max_tokens: int | None = None,
    ) -> str:
        """Procesa un turno completo (puede encadenar varias herramientas).

        :param on_delta: callback opcional que recibe los fragmentos de texto a
            medida que el modelo los genera (streaming). Si se indica, la
            respuesta llega antes a la interfaz y a la voz.
        :param max_tokens: tope de tokens de cada respuesta del modelo.
        """
        texto_usuario = (texto_usuario or "").strip()
        if not texto_usuario:
            return ""

        # La oficina elige al agente que mejor encaja con la tarea.
        try:
            agente = self._resolver_agente_oficina(texto_usuario)
            self.agente_actual = agente
            from . import memoria as memoria_mod

            memoria_mod.configurar_agente(agente.id)
            self.emit(
                "agente",
                {"id": agente.id, "nombre": agente.nombre, "emoji": agente.emoji},
            )
        except Exception:  # noqa: BLE001 - nunca romper por el enrutado
            log.debug("No se pudo elegir agente de la oficina", exc_info=True)

        self.mensajes.append({"role": "user", "content": texto_usuario})
        max_pasos = int(self.config.get("max_pasos", 20) or 20)
        self._pide_archivo = _pide_crear_archivo(texto_usuario)
        self._creado = False
        self._recordado_archivo = 0
        # Cuántas veces se ha leído cada archivo en este turno (evita bucles de lectura).
        self._lecturas_turno: dict[str, int] = {}
        self._total_lecturas = 0
        self._web_turno = 0
        # La memoria ya va inyectada en el sistema: no se ofrece la herramienta
        # de consultarla (evita llamadas redundantes y bucles). Cada perfil puede
        # ocultar además las herramientas que no le corresponden.
        ocultas = {"consultar_memoria"}
        try:
            from .perfiles import cargar_perfil

            ocultas |= set(cargar_perfil(self.config.get("perfil")).herramientas_ocultas)
        except Exception:  # noqa: BLE001 - un perfil roto no debe impedir conversar
            log.debug("No se pudieron leer las herramientas ocultas del perfil", exc_info=True)
        herramientas = registry.esquemas(excluir=ocultas)

        # Control anti-bucle: no repetir la misma herramienta con los mismos datos.
        self._firmas_turno: dict[str, int] = {}
        self._repetidas = 0
        reparaciones = 0

        for paso in range(1, max_pasos + 1):
            etiqueta = "Pensando..." if paso == 1 else f"Trabajando... (paso {paso})"
            self.emit("estado", etiqueta)

            mensajes = [{"role": "system", "content": self.sistema()}] + self._historial()
            try:
                respuesta = self.llm.conversar(
                    mensajes,
                    herramientas,
                    on_delta=on_delta,
                    max_tokens=max_tokens,
                )
            except ErrorLLM as exc:
                if reparaciones < 2 and _error_de_argumentos(exc):
                    # El modelo cortó/invalidó los argumentos de una herramienta
                    # (típico en documentos largos). Se descarta esa llamada rota
                    # y se le pide dividir el trabajo en partes.
                    reparaciones += 1
                    # Limpia el historial: quita las observaciones 'tool' finales y
                    # la llamada del asistente con argumentos rotos; si no, el
                    # proveedor volvería a rechazar la petición en cada reintento.
                    while self.mensajes and self.mensajes[-1].get("role") == "tool":
                        self.mensajes.pop()
                    if (
                        self.mensajes
                        and self.mensajes[-1].get("role") == "assistant"
                        and self.mensajes[-1].get("tool_calls")
                    ):
                        self.mensajes.pop()
                    self.mensajes.append(
                        {
                            "role": "user",
                            "content": (
                                "[Sistema] La llamada anterior a una herramienta tenía argumentos "
                                "cortados o inválidos porque el texto era demasiado largo. "
                                "Vuelve a intentarlo así: crea el archivo con poco contenido y "
                                "añade el resto en llamadas pequeñas (máximo ~15 líneas cada una). "
                                "No repitas el error."
                            ),
                        }
                    )
                    log.warning(
                        "Reintentando el turno por argumentos inválidos (%d/2)", reparaciones
                    )
                    continue
                log.error("ErrorLLM: %s | %s", exc.usuario, exc.detalle)
                self.mensajes.pop()  # no dejes el turno a medias en el historial
                self.emit("error", exc.usuario)
                self.emit("fin", None)
                return ""
            except Exception as exc:  # noqa: BLE001
                log.exception("Fallo inesperado del modelo")
                self.mensajes.pop()
                self.emit("error", f"Fallo inesperado al hablar con el modelo: {exc}")
                self.emit("fin", None)
                return ""

            self._tokens += int(respuesta.get("uso") or 0)
            self.mensajes.append(respuesta["mensaje"])

            tool_calls = respuesta["tool_calls"]
            if not tool_calls:
                contenido = sanear_contenido(respuesta["contenido"])
                if (
                    self._pide_archivo
                    and not self._creado
                    and self._recordado_archivo < 1
                    and paso < max_pasos - 1
                ):
                    # Pidió crear un archivo y el modelo respondió solo con texto.
                    self._recordado_archivo += 1
                    self.mensajes.append(respuesta["mensaje"])
                    self.mensajes.append(
                        {
                            "role": "user",
                            "content": (
                                "[Sistema] El usuario pidió CREAR un archivo y todavía no lo "
                                "has creado. Crea ahora el documento con la herramienta "
                                "adecuada (word_crear, excel_crear, ppt_crear o pdf_convertir) "
                                "en la ruta indicada; después confirma la ruta al usuario."
                            ),
                        }
                    )
                    log.info("Recordatorio: el usuario pidió crear un archivo")
                    continue
                if not contenido and paso < max_pasos:
                    # El modelo devolvió solo marcadores crudos: otra oportunidad.
                    self.mensajes.append({"role": "assistant", "content": ""})
                    continue
                contenido = contenido or "(sin respuesta)"
                self.emit("texto", contenido)
                self.emit("fin", None)
                self._cerrar_turno(texto_usuario, contenido)
                return contenido

            parcial = sanear_contenido(respuesta["contenido"])
            if parcial:
                self.emit("texto_parcial", parcial)

            for llamada in tool_calls:
                self._ejecutar_llamada(llamada)

            # Si el modelo insiste en la misma herramienta, se le fuerza una
            # respuesta final sin herramientas (evita bucles de 20 pasos).
            if self._repetidas >= 2:
                self.emit("estado", "Resumiendo…")
                cierre = {
                    "role": "user",
                    "content": (
                        "[Sistema] No repitas herramientas ni vuelvas a leer archivos: "
                        "ya tienes los resultados en esta conversación. Responde ahora al "
                        "usuario con lo que has leído, de forma útil y concreta. Si falta "
                        "algo, dilo y explica qué haría falta."
                    ),
                }
                try:
                    final = self.llm.conversar(
                        [{"role": "system", "content": self.sistema()}]
                        + self._historial()
                        + [cierre],
                        None,
                    )
                    contenido = sanear_contenido(final["contenido"]) if final else ""
                    if not contenido:
                        contenido = (
                            "Ya leí el contenido, pero no pude cerrar el resumen. "
                            "Pídeme «resume las páginas 1-6» o dime qué parte te interesa."
                        )
                except Exception:  # noqa: BLE001
                    log.exception("No se pudo forzar la respuesta final")
                    contenido = (
                        "Me quedé repitiendo la misma consulta y no pude cerrar la tarea. "
                        "¿Puedes darme el dato que falta o dividir el pedido?"
                    )
                self.mensajes.append({"role": "assistant", "content": contenido})
                self.emit("texto", contenido)
                self.emit("fin", None)
                self._cerrar_turno(texto_usuario, contenido)
                return contenido

        aviso = (
            "Me detuve porque la tarea necesitaba demasiados pasos seguidos. "
            "Dime cómo seguir o divide el pedido en partes más pequeñas."
        )
        self.mensajes.append({"role": "assistant", "content": aviso})
        self.emit("texto", aviso)
        self.emit("fin", None)
        self._cerrar_turno(texto_usuario, aviso)
        return aviso

    def _cerrar_turno(self, texto_usuario: str, respuesta: str) -> None:
        """Lanza la extracción de memoria en segundo plano (no bloquea la UI)."""
        if not getattr(self, "memoria_auto", False):
            return
        try:
            if not bool(self.config.get("memoria_automatica", True)):
                return
        except Exception:  # noqa: BLE001
            return
        if len(str(texto_usuario or "").strip()) < 8:
            return
        agente = getattr(self, "agente_actual", None)
        agente_id = getattr(agente, "id", "nexo")
        usuario = str(texto_usuario or "")
        respuesta = str(respuesta or "")

        def trabajar() -> None:
            try:
                from . import memoria as memoria_mod

                hechos = memoria_mod.extraer_hechos(usuario, respuesta, self.config)
                if hechos:
                    guardados = memoria_mod.guardar_hechos(hechos, agente_id)
                    if guardados:
                        log.info(
                            "Memoria automática: %d hecho(s) para %s", guardados, agente_id
                        )
            except Exception:  # noqa: BLE001
                log.debug("Falló la memoria automática", exc_info=True)

        try:
            hilo = threading.Thread(target=trabajar, name="nexo-memoria", daemon=True)
            self._hilo_memoria = hilo
            hilo.start()
        except Exception:  # noqa: BLE001
            log.debug("No se pudo lanzar la memoria automática", exc_info=True)

    # ------------------------------------------------------------------
    def _ejecutar_llamada(self, llamada: dict) -> None:
        nombre = llamada["nombre"]
        crudo = llamada["argumentos"]
        try:
            argumentos = json.loads(crudo) if isinstance(crudo, str) else dict(crudo or {})
            if not isinstance(argumentos, dict):
                raise ValueError("los argumentos deben ser un objeto JSON")
        except (json.JSONDecodeError, ValueError) as exc:
            observacion = f"ERROR: no pude interpretar los argumentos JSON ({exc}). Recibí: {crudo!r}"
            log.warning(observacion)
            self.emit("resultado", {"nombre": nombre, "resumen": "argumentos inválidos"})
            # El historial no puede guardar argumentos JSON inválidos: el proveedor
            # rechazaría la siguiente llamada. Se normaliza a "{}".
            for mensaje in reversed(self.mensajes):
                if mensaje.get("role") == "assistant" and mensaje.get("tool_calls"):
                    for tc in mensaje["tool_calls"]:
                        if tc.get("id") == llamada["id"] and isinstance(tc.get("function"), dict):
                            tc["function"]["arguments"] = "{}"
                    break
            self.mensajes.append(
                {"role": "tool", "tool_call_id": llamada["id"], "content": observacion}
            )
            return

        self.emit(
            "herramienta",
            {
                "nombre": nombre,
                "argumentos": argumentos,
                "resumen": _resumen_legible(argumentos),
            },
        )

        # Tope de consultas web: evita que el modelo se pase el turno buscando.
        if nombre in _HERRAMIENTAS_WEB:
            self._web_turno = getattr(self, "_web_turno", 0) + 1
            if self._web_turno > 5:
                self._repetidas = getattr(self, "_repetidas", 0) + 1
                observacion = (
                    "AVISO: ya consultaste suficiente Internet en este turno. NO hagas más "
                    "búsquedas ni lecturas web: responde ahora con lo que ya tienes y cita "
                    "las URLs consultadas."
                )
                log.info("Tope de consultas web alcanzado (%d)", self._web_turno)
                self.emit("resultado", {"nombre": nombre, "resumen": "tope de consultas web"})
                self.mensajes.append(
                    {"role": "tool", "tool_call_id": llamada["id"], "content": observacion}
                )
                return

        # Tope de lecturas: el modelo pequeño tiende a leer página por página y
        # agota el turno. Con suficiente contenido se le pide que actúe.
        if nombre == "leer_archivo":
            ruta_lectura = str(argumentos.get("ruta") or "").strip().lower()
            self._total_lecturas = getattr(self, "_total_lecturas", 0) + 1
            lecturas = getattr(self, "_lecturas_turno", {})
            veces_archivo = lecturas.get(ruta_lectura, 0) + 1
            lecturas[ruta_lectura] = veces_archivo
            self._lecturas_turno = lecturas
            if veces_archivo > 3 or self._total_lecturas > 6:
                pista = ""
                if getattr(self, "_pide_archivo", False) and not getattr(self, "_creado", False):
                    pista = (
                        " El usuario pidió crear un archivo: créalo AHORA con word_crear, "
                        "excel_crear, ppt_crear o pdf_convertir en la ruta indicada, y luego "
                        "confirma la ruta."
                    )
                observacion = (
                    "AVISO: ya leíste suficiente contenido en este turno. NO sigas leyendo; "
                    "usa lo que ya tienes y responde." + pista
                )
                log.info(
                    "Tope de lecturas alcanzado (%d lecturas en el turno)", self._total_lecturas
                )
                self.emit("resultado", {"nombre": nombre, "resumen": "tope de lecturas"})
                self.mensajes.append(
                    {"role": "tool", "tool_call_id": llamada["id"], "content": observacion}
                )
                return

        # Anti-bucle: la misma herramienta con los mismos argumentos no se
        # ejecuta dos veces en el mismo turno; se avisa al modelo.
        try:
            firma = nombre + "|" + json.dumps(argumentos, sort_keys=True, ensure_ascii=False)
        except (TypeError, ValueError):
            firma = nombre + "|" + repr(argumentos)
        veces = getattr(self, "_firmas_turno", {}).get(firma, 0)
        if not hasattr(self, "_firmas_turno"):
            self._firmas_turno = {}
            self._repetidas = 0
        self._firmas_turno[firma] = veces + 1
        if veces >= 1:
            self._repetidas = getattr(self, "_repetidas", 0) + 1
            pista = ""
            if nombre == "leer_archivo":
                pista = (
                    " Si el archivo es un PDF, para ver más páginas usa el parámetro "
                    "paginas='7-12' (no repitas la misma llamada)."
                )
            observacion = (
                "AVISO: ya llamaste a esta herramienta con los mismos argumentos en este "
                "turno. No la vuelvas a llamar: usa el resultado anterior y responde al "
                "usuario ahora." + pista
            )
            log.info("Llamada repetida bloqueada: %s", nombre)
            self.emit("resultado", {"nombre": nombre, "resumen": "llamada repetida bloqueada"})
            self.mensajes.append(
                {"role": "tool", "tool_call_id": llamada["id"], "content": observacion}
            )
            return

        observacion = registry.ejecutar(nombre, argumentos)
        log.info("Herramienta %s: %s", nombre, _resumen_legible(argumentos, 120))
        if nombre in _HERRAMIENTAS_ARCHIVO and not str(observacion).startswith("ERROR"):
            self._creado = True
        self.emit("resultado", {"nombre": nombre, "resumen": _recortar(observacion, 300)})
        self.mensajes.append(
            {"role": "tool", "tool_call_id": llamada["id"], "content": observacion}
        )


def _recortar(texto: str, limite: int) -> str:
    texto = (texto or "").replace("\n", " ").strip()
    return texto if len(texto) <= limite else texto[:limite] + "…"


def _error_de_argumentos(exc: ErrorLLM) -> bool:
    """True si el proveedor rechazó una tool_call con argumentos cortados/inválidos."""
    texto = f"{getattr(exc, 'detalle', '')} {getattr(exc, 'usuario', '')}".lower()
    pistas = (
        "invalid function arguments",
        "must be a valid json object",
        "invalid_value",
        "invalid arguments",
        "invalid json",
        "malformed",
        "tool_calls",
        "argumentos inválidos",
        "argumentos invalidos",
        "parámetros inválidos",
        "parametros invalidos",
    )
    return any(pista in texto for pista in pistas)


def _resumen_legible(argumentos: dict, limite: int = 160) -> str:
    partes = []
    for clave, valor in argumentos.items():
        texto = str(valor)
        if len(texto) > 70:
            texto = texto[:70] + "…"
        partes.append(f"{clave}={texto}")
    return _recortar(", ".join(partes), limite)


_HERRAMIENTAS_ARCHIVO = (
    "word_crear",
    "excel_crear",
    "ppt_crear",
    "escribir_archivo",
    "pdf_convertir",
)

_HERRAMIENTAS_WEB = (
    "buscar_web",
    "leer_pagina",
    "investigar_web",
    "enlaces_pagina",
)


def _pide_crear_archivo(texto: str) -> bool:
    """True si el usuario pidió crear/exportar un archivo explícitamente."""
    bajo = str(texto or "").lower()
    verbos = (
        "crea", "crear", "creá", "genera", "generar", "haz", "hacer", "elabora",
        "elaborar", "redacta", "exporta", "convierte", "guarda", "guardar",
    )
    sustantivos = (
        "archivo", "documento", "word", "excel", "powerpoint", "pdf",
        ".docx", ".xlsx", ".pptx", ".pdf",
    )
    return any(verbo in bajo for verbo in verbos) and any(
        sustantivo in bajo for sustantivo in sustantivos
    )


def compactar_historial(
    mensajes: list[dict],
    recientes: int = 6,
    limite_viejo: int = 500,
    presupuesto_caracteres: int = 24000,
) -> list[dict]:
    """Reduce el historial sin perder lo importante (clave para la velocidad).

    Los resultados de herramientas viejos pueden ocupar miles de caracteres y se
    reenvían en *cada* turno. Se recortan los que ya no son recientes y se
    descarta lo más antiguo si el total supera el presupuesto.
    """
    total = len(mensajes)
    salida: list[dict] = []
    for indice, mensaje in enumerate(mensajes):
        copia = dict(mensaje)
        antiguedad = total - indice
        if copia.get("role") == "tool" and antiguedad > recientes:
            contenido = str(copia.get("content") or "")
            if len(contenido) > limite_viejo:
                copia["content"] = contenido[:limite_viejo] + " …[recortado para ahorrar contexto]"
        salida.append(copia)

    def tamano() -> int:
        return sum(len(str(m.get("content") or "")) for m in salida)

    # Descarta lo más antiguo, sin partir turnos ni quedarse sin mensajes.
    while len(salida) > 2 and tamano() > presupuesto_caracteres:
        salida.pop(0)
        while len(salida) > 1 and salida[0].get("role") == "tool":
            salida.pop(0)

    # Si aún sobra (mensajes gigantes), recorta el más largo que no sea el último.
    for _ in range(12):
        if tamano() <= presupuesto_caracteres:
            break
        candidatos = [
            i for i in range(len(salida) - 1) if len(str(salida[i].get("content") or "")) > 300
        ]
        if not candidatos:
            break
        indice = max(candidatos, key=lambda i: len(str(salida[i].get("content") or "")))
        contenido = str(salida[indice].get("content") or "")
        salida[indice]["content"] = (
            contenido[: max(200, min(len(contenido) // 2, presupuesto_caracteres // 4))]
            + " …[recortado para ahorrar contexto]"
        )
    return salida


def info_sistema() -> str:
    return f"{platform.system()} {platform.release()} / {platform.machine()}"
