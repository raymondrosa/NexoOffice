"""Cliente del modelo de lenguaje (API compatible con OpenAI).

Traduce los errores técnicos a mensajes claros en español para el usuario.
"""

from __future__ import annotations

import logging
import re
import socket

log = logging.getLogger(__name__)

# Algunos modelos pequeños devuelven la "tool_call" serializada como texto plano.
_MARCA_HERRAMIENTA = "<|tool"
_PATRON_ESPECIAL = re.compile(r"<\|[^|>]*\|>")
_PATRON_NOMBRE_ARG = re.compile(r'name="[a-zA-Z0-9_]+"\s+string=', re.IGNORECASE)


def sanear_contenido(texto: str) -> str:
    """Quita marcadores crudos de herramientas filtrados como texto.

    Si llegan al chat se ven como basura y además confunden al usuario. Se corta
    desde el primer marcador: lo que viene después son argumentos, no respuesta.
    """
    if not texto:
        return ""
    limpio = str(texto)
    for marca in (_MARCA_HERRAMIENTA, "<|tool_call", "<|tool_arg"):
        corte = limpio.find(marca)
        if corte != -1:
            limpio = limpio[:corte]
    limpio = _PATRON_ESPECIAL.sub("", limpio)
    limpio = _PATRON_NOMBRE_ARG.sub("", limpio)
    return limpio.strip()


class ErrorLLM(Exception):
    """Error del modelo con un mensaje ya listo para mostrar al usuario."""

    def __init__(self, usuario: str, detalle: str = ""):
        super().__init__(usuario)
        self.usuario = usuario
        self.detalle = detalle


def _traducir_error(exc: Exception) -> ErrorLLM:
    nombre = type(exc).__name__
    texto = str(exc)
    bajo = texto.lower()
    log.error("Error del proveedor (%s): %s", nombre, texto)

    if isinstance(exc, (ConnectionError, socket.gaierror, TimeoutError, OSError)) or any(
        p in nombre for p in ("Connection", "Timeout", "APIConnection")
    ):
        return ErrorLLM(
            "No hay conexión con el proveedor de IA. Revisa tu Internet e inténtalo otra vez.",
            texto,
        )
    if "authentication" in nombre.lower() or "401" in texto or "invalid_api_key" in bajo:
        return ErrorLLM(
            "La clave API no es válida o fue revocada. Revísala en Ajustes.",
            texto,
        )
    if "402" in texto or "insufficient" in bajo or "balance" in bajo or "quota" in bajo:
        return ErrorLLM(
            "La cuenta del proveedor no tiene saldo o cuota disponible. Recarga en su web y reintenta.",
            texto,
        )
    if "404" in texto or "model_not_found" in bajo or "does not exist" in bajo:
        return ErrorLLM(
            "El modelo configurado no existe en ese proveedor. Cambia el nombre del modelo en Ajustes.",
            texto,
        )
    if "429" in texto or "ratelimit" in nombre.lower() or "rate limit" in bajo:
        return ErrorLLM(
            "Demasiadas solicitudes seguidas. Espera unos segundos y vuelve a intentarlo.",
            texto,
        )
    if "403" in texto or "permission" in bajo:
        return ErrorLLM("El proveedor denegó el acceso al modelo. Revisa tu plan o clave.", texto)
    if "400" in texto:
        return ErrorLLM("El proveedor rechazó la solicitud (parámetros inválidos).", texto)
    return ErrorLLM(f"Error al consultar el modelo: {nombre}.", texto)


def cabeceras_extra(base_url: str | None) -> dict:
    """Cabeceras propias de cada proveedor.

    OpenRouter recomienda identificar la aplicación que consume su API.
    """
    if base_url and "openrouter.ai" in str(base_url).lower():
        return {
            "default_headers": {
                "HTTP-Referer": "https://github.com/nexo-desktop/nexo",
                "X-Title": "Nexo Desktop",
            }
        }
    return {}


class ClienteLLM:
    """Envoltorio delgado sobre el SDK de OpenAI (compatible con DeepSeek, Groq, etc.)."""

    def __init__(self, config):
        self.config = config
        self._cliente = None
        self._firma = None

    def _obtener_cliente(self):
        from openai import OpenAI

        base_url = str(self.config.base_url or "").strip() or None
        clave = str(self.config.api_key or "").strip()
        firma = (base_url, clave, self.config.modelo)
        if self._cliente is None or self._firma != firma:
            self._cliente = OpenAI(
                api_key=clave,
                base_url=base_url,
                timeout=90.0,
                max_retries=2,
                **cabeceras_extra(base_url),
            )
            self._firma = firma
        return self._cliente

    def conversar(
        self,
        mensajes: list[dict],
        herramientas: list[dict] | None = None,
        on_delta=None,
        max_tokens: int | None = None,
    ) -> dict:
        """Envía la conversación y devuelve el mensaje del asistente.

        Retorno: {"mensaje": dict, "contenido": str, "tool_calls": list, "uso": int}
        Lanza ErrorLLM con un mensaje amable si algo falla.

        :param on_delta: si se indica, la respuesta se pide en *streaming* y cada
            fragmento de texto se entrega a este callback (para mostrar o hablar
            mientras llega). Las llamadas a herramientas se acumulan igual.
        :param max_tokens: tope de tokens de la respuesta (acorta esperas en voz).
        """
        if not self.config.tiene_clave:
            raise ErrorLLM(
                "Falta la clave API. Abre Ajustes y pega tu clave para empezar.",
                "api_key vacía",
            )

        cliente = self._obtener_cliente()
        argumentos: dict = {
            "model": self.config.modelo,
            "messages": mensajes,
        }
        try:
            argumentos["temperature"] = float(self.config.temperatura)
        except (TypeError, ValueError):
            argumentos["temperature"] = 0.3
        if herramientas:
            argumentos["tools"] = herramientas
            argumentos["tool_choice"] = "auto"
        # Sin tope explícito, se usa el de la configuración: con muy poco margen
        # el modelo corta los argumentos de herramientas (documentos largos) y
        # el proveedor rechaza la petición por JSON inválido.
        limite = max_tokens
        if not limite:
            try:
                limite = int(self.config.get("max_tokens_respuesta", 3000) or 0)
            except Exception:  # noqa: BLE001
                limite = 0
        if limite:
            argumentos["max_tokens"] = int(limite)
        usar_stream = callable(on_delta)
        if usar_stream:
            argumentos["stream"] = True

        try:
            respuesta = cliente.chat.completions.create(**argumentos)
        except Exception as exc:  # noqa: BLE001 - se traduce a un error de usuario
            # Algunos modelos no aceptan `temperature`: reintenta sin ella.
            if "temperature" in str(exc).lower() and "temperature" in argumentos:
                argumentos.pop("temperature", None)
                try:
                    respuesta = cliente.chat.completions.create(**argumentos)
                except Exception as exc2:  # noqa: BLE001
                    raise _traducir_error(exc2) from exc2
            else:
                raise _traducir_error(exc) from exc

        if usar_stream:
            try:
                return self._leer_stream(respuesta, on_delta)
            except ErrorLLM:
                raise
            except Exception as exc:  # noqa: BLE001
                raise _traducir_error(exc) from exc

        if not respuesta or not getattr(respuesta, "choices", None):
            raise ErrorLLM("El proveedor devolvió una respuesta vacía. Reintenta.")

        msg = respuesta.choices[0].message
        contenido = sanear_contenido(getattr(msg, "content", None) or "")

        crudas = getattr(msg, "tool_calls", None) or []
        tool_calls: list[dict] = []
        mensaje: dict = {"role": "assistant", "content": contenido}
        if crudas:
            mensaje["tool_calls"] = []
            for c in crudas:
                nombre = c.function.name
                argumentos_txt = c.function.arguments or "{}"
                tool_calls.append({"id": c.id, "nombre": nombre, "argumentos": argumentos_txt})
                mensaje["tool_calls"].append(
                    {
                        "id": c.id,
                        "type": "function",
                        "function": {"name": nombre, "arguments": argumentos_txt},
                    }
                )

        uso = 0
        if getattr(respuesta, "usage", None) is not None:
            uso = getattr(respuesta.usage, "total_tokens", 0) or 0

        return {"mensaje": mensaje, "contenido": contenido, "tool_calls": tool_calls, "uso": uso}

    @staticmethod
    @staticmethod
    def _leer_stream(flujo, on_delta) -> dict:
        """Consume un stream de la API y arma el mismo dict que `conversar`."""
        partes: list[str] = []
        llamadas: dict[int, dict] = {}
        emitido = 0
        bloqueado = False

        for trozo in flujo:
            opciones = getattr(trozo, "choices", None) or []
            if not opciones:
                continue
            delta = getattr(opciones[0], "delta", None)
            if delta is None:
                continue

            texto = getattr(delta, "content", None)
            if texto:
                partes.append(texto)
                completo = "".join(partes)
                if _MARCA_HERRAMIENTA in completo:
                    # El modelo filtró la herramienta como texto: se corta ya.
                    bloqueado = True
                    completo = completo[: completo.find(_MARCA_HERRAMIENTA)]
                if not bloqueado:
                    nuevo = completo[emitido:]
                    emitido = len(completo)
                    if nuevo:
                        try:
                            on_delta(nuevo)
                        except Exception:  # noqa: BLE001 - callback roto no corta
                            log.debug("on_delta falló", exc_info=True)

            for fragmento in getattr(delta, "tool_calls", None) or []:
                indice = getattr(fragmento, "index", 0) or 0
                hueco = llamadas.setdefault(indice, {"id": "", "nombre": "", "argumentos": ""})
                if getattr(fragmento, "id", None):
                    hueco["id"] = fragmento.id
                funcion = getattr(fragmento, "function", None)
                if funcion is not None:
                    if getattr(funcion, "name", None):
                        hueco["nombre"] += funcion.name
                    if getattr(funcion, "arguments", None):
                        hueco["argumentos"] += funcion.arguments

        contenido = sanear_contenido("".join(partes))
        tool_calls: list[dict] = []
        mensaje: dict = {"role": "assistant", "content": contenido}
        if llamadas:
            mensaje["tool_calls"] = []
            for indice in sorted(llamadas):
                hueco = llamadas[indice]
                ident = hueco["id"] or f"call_{indice}"
                nombre = hueco["nombre"]
                argumentos_txt = hueco["argumentos"] or "{}"
                tool_calls.append({"id": ident, "nombre": nombre, "argumentos": argumentos_txt})
                mensaje["tool_calls"].append(
                    {
                        "id": ident,
                        "type": "function",
                        "function": {"name": nombre, "arguments": argumentos_txt},
                    }
                )

        return {
            "mensaje": mensaje,
            "contenido": contenido.strip(),
            "tool_calls": tool_calls,
            "uso": 0,
        }

    def probar_conexion(self) -> tuple[bool, str]:
        """Prueba rápida de credenciales. Devuelve (ok, mensaje)."""
        try:
            resultado = self.conversar(
                [{"role": "user", "content": "Responde solo: ok"}],
                herramientas=None,
            )
            texto = (resultado["contenido"] or "").strip() or "(respuesta vacía)"
            return True, f"Conexión correcta con {self.config.modelo}. Respuesta: {texto[:60]}"
        except ErrorLLM as exc:
            return False, exc.usuario
        except Exception as exc:  # noqa: BLE001
            return False, _traducir_error(exc).usuario
