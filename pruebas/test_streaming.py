"""Pruebas de streaming, habla por frases y compactación del historial.

Ejecutar:  python -m pruebas.test_streaming
"""

from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path
from types import SimpleNamespace

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from nexo import registry  # noqa: E402
from nexo.agent import Agente, compactar_historial  # noqa: E402
from nexo.config import Config  # noqa: E402
from nexo.conversacion import HabladorPorFrases  # noqa: E402
from nexo.llm import ClienteLLM, ErrorLLM  # noqa: E402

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
def trozo(texto: str | None = None, herramientas: list | None = None):
    delta = SimpleNamespace(content=texto, tool_calls=herramientas)
    return SimpleNamespace(choices=[SimpleNamespace(delta=delta)])


def trozo_herramienta(indice: int, id_: str | None, nombre: str | None, args: str | None):
    funcion = SimpleNamespace(name=nombre, arguments=args)
    llamada = SimpleNamespace(index=indice, id=id_, function=funcion)
    return trozo(None, [llamada])


class MotorHablado:
    def __init__(self):
        self.hablados: list[str] = []
        self.esperas = 0

    def hablar(self, texto, al_terminar=None):
        self.hablados.append(str(texto))

    def esperar(self, timeout=30.0):
        self.esperas += 1


class LLMFalso:
    def __init__(self, deltas=("Hola, ", "soy Nexo.")):
        self.deltas = deltas
        self.recibido_on_delta = None
        self.recibido_max_tokens = None

    def conversar(self, mensajes, herramientas=None, on_delta=None, max_tokens=None):
        self.recibido_on_delta = on_delta
        self.recibido_max_tokens = max_tokens
        for delta in self.deltas:
            if callable(on_delta):
                on_delta(delta)
        contenido = "".join(self.deltas)
        return {
            "mensaje": {"role": "assistant", "content": contenido},
            "contenido": contenido,
            "tool_calls": [],
            "uso": 0,
        }


# ----------------------------------------------------------------------
@prueba("Streaming: acumula deltas y arma el mensaje")
def _stream_texto():
    deltas: list[str] = []
    flujo = [trozo("Hola"), trozo(", "), trozo("mundo.")]
    resultado = ClienteLLM._leer_stream(iter(flujo), deltas.append)
    assert resultado["contenido"] == "Hola, mundo.", resultado
    assert deltas == ["Hola", ", ", "mundo."], deltas
    assert resultado["tool_calls"] == []
    assert resultado["mensaje"]["role"] == "assistant"
    return "3 deltas"


@prueba("Streaming: acumula nombres y argumentos de herramientas partidos")
def _stream_tool_calls():
    flujo = [
        trozo_herramienta(0, "call_a", "word_", None),
        trozo_herramienta(0, None, "crear", '{"ruta": "x'),
        trozo_herramienta(0, None, None, '.docx"}'),
    ]
    resultado = ClienteLLM._leer_stream(iter(flujo), lambda t: None)
    assert len(resultado["tool_calls"]) == 1, resultado["tool_calls"]
    llamada = resultado["tool_calls"][0]
    assert llamada["id"] == "call_a", llamada
    assert llamada["nombre"] == "word_crear", llamada
    assert json.loads(llamada["argumentos"]) == {"ruta": "x.docx"}, llamada
    assert resultado["mensaje"]["tool_calls"][0]["function"]["name"] == "word_crear"
    return llamada["nombre"]


@prueba("Streaming: dos herramientas a la vez")
def _stream_dos():
    flujo = [
        trozo_herramienta(0, "a", "info_sistema", "{}"),
        trozo_herramienta(1, "b", "listar_carpeta", '{"ruta": ""}'),
    ]
    resultado = ClienteLLM._leer_stream(iter(flujo), lambda t: None)
    assert [c["nombre"] for c in resultado["tool_calls"]] == ["info_sistema", "listar_carpeta"]
    return "2 llamadas"


@prueba("Streaming: un callback roto no corta la respuesta")
def _stream_callback_roto():
    def malo(_texto):
        raise RuntimeError("interfaz cerrada")

    flujo = [trozo("uno "), trozo("dos")]
    resultado = ClienteLLM._leer_stream(iter(flujo), malo)
    assert resultado["contenido"] == "uno dos", resultado
    return "ok"


@prueba("Hablador por frases: habla en cuanto hay una frase completa")
def _hablador():
    motor = MotorHablado()
    hablador = HabladorPorFrases(motor, minimo=10)
    hablador.agregar("Hola, soy Nexo. ¿En qué")
    assert motor.hablados == ["Hola, soy Nexo."], motor.hablados
    hablador.agregar(" te ayudo?")
    # La pregunta ya quedó completa: debe hablarse sin esperar a cerrar().
    assert motor.hablados == ["Hola, soy Nexo.", "¿En qué te ayudo?"], motor.hablados
    hablador.cerrar(esperar=True)
    assert len(motor.hablados) == 2, motor.hablados
    assert motor.esperas == 1
    return f"{len(motor.hablados)} frases"


@prueba("Hablador por frases: no parte en abreviaturas cortas")
def _hablador_minimo():
    motor = MotorHablado()
    hablador = HabladorPorFrases(motor, minimo=30)
    hablador.agregar("Sí. ")  # demasiado corto para ser una frase final
    assert motor.hablados == [], motor.hablados
    hablador.agregar("Claro que sí, ahora te explico todo con calma.")
    hablador.cerrar()
    assert len(motor.hablados) == 1, motor.hablados
    return "ok"


@prueba("Hablador por frases: junta frases cortas para no dejar pausas largas")
def _hablador_trozos():
    motor = MotorHablado()
    hablador = HabladorPorFrases(motor)  # trozo mínimo de 90 caracteres
    texto = (
        "Sí. Claro. Te explico. Primero. Segundo. Tercero. Cuarto. Quinto. "
        "Sexto. Séptimo. Octavo."
    )
    for trozo in texto.split(" "):
        hablador.agregar(trozo + " ")
    hablador.cerrar()
    assert 1 <= len(motor.hablados) <= 2, motor.hablados
    assert hablador.frases_enviadas == len(motor.hablados)
    assert "".join(motor.hablados).replace(" ", "") == texto.replace(" ", ""), motor.hablados
    return f"{len(motor.hablados)} trozos (antes serían 11 frases)"


@prueba("El agente reenvía los deltas al llamar al modelo")
def _agente_streaming():
    cfg = Config({"api_key": "sk-prueba", "carpeta_trabajo": str(RAIZ)})
    deltas: list[str] = []
    agente = Agente(cfg, emit=lambda *a: None)
    falso = LLMFalso()
    agente.llm = falso
    texto = agente.responder("hola", on_delta=deltas.append, max_tokens=400)
    assert texto == "Hola, soy Nexo.", texto
    assert deltas == ["Hola, ", "soy Nexo."], deltas
    assert falso.recibido_max_tokens == 400, falso.recibido_max_tokens
    return "ok"


@prueba("Historial: recorta resultados viejos de herramientas")
def _compactar():
    mensajes = [{"role": "user", "content": "pregunta"}]
    mensajes.append({"role": "assistant", "content": "", "tool_calls": [{"id": "1"}]})
    mensajes.append({"role": "tool", "tool_call_id": "1", "content": "X" * 5000})
    mensajes.append({"role": "assistant", "content": "respuesta"})
    for _ in range(8):
        mensajes.append({"role": "user", "content": "más"})
        mensajes.append({"role": "assistant", "content": "ok"})

    compactado = compactar_historial(mensajes, recientes=4, limite_viejo=200)
    viejo = compactado[2]
    assert viejo["role"] == "tool"
    assert len(viejo["content"]) < 5000, "no se recortó el resultado viejo"
    assert "recortado" in viejo["content"]
    reciente = compactado[-1]
    assert reciente["content"] == "ok"
    return f"{len(mensajes)} -> {len(compactado)} mensajes"


@prueba("Historial: respeta el presupuesto total")
def _presupuesto():
    mensajes = [{"role": "user", "content": "Y" * 4000} for _ in range(20)]
    compactado = compactar_historial(mensajes, presupuesto_caracteres=8000)
    total = sum(len(m["content"]) for m in compactado)
    assert total <= 8000, total
    assert len(compactado) >= 2, len(compactado)
    # El mensaje más reciente del usuario nunca se descarta.
    assert compactado[-1]["content"].startswith("Y"), compactado[-1]
    return f"{len(compactado)} mensajes, {total} caracteres"


@prueba("El agente normaliza argumentos JSON rotos en el historial")
def _json_roto():
    cfg = Config({"api_key": "sk-prueba", "carpeta_trabajo": str(RAIZ)})
    agente = Agente(cfg, emit=lambda *a: None)
    crudo = '{"ruta": "C:/x.docx", "contenido": "texto cortado'
    primera = {
        "mensaje": {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "c1",
                    "type": "function",
                    "function": {"name": "word_crear", "arguments": crudo},
                }
            ],
        },
        "contenido": "",
        "tool_calls": [{"id": "c1", "nombre": "word_crear", "argumentos": crudo}],
        "uso": 5,
    }
    segunda = {
        "mensaje": {"role": "assistant", "content": "Lo intento de nuevo."},
        "contenido": "Lo intento de nuevo.",
        "tool_calls": [],
        "uso": 5,
    }
    class Secuencia:
        def __init__(self, respuestas):
            self.respuestas = list(respuestas)

        def conversar(self, mensajes, herramientas=None, on_delta=None, max_tokens=None):
            return self.respuestas.pop(0)

    agente.llm = Secuencia([primera, segunda])
    texto = agente.responder("Revisa lo que tengo en C:/x.docx")
    assert texto == "Lo intento de nuevo.", texto
    tool_calls = [
        tc
        for mensaje in agente.mensajes
        if mensaje.get("role") == "assistant"
        for tc in (mensaje.get("tool_calls") or [])
    ]
    assert tool_calls, "no quedó la llamada en el historial"
    assert all(tc["function"]["arguments"] == "{}" for tc in tool_calls), tool_calls
    return "argumentos normalizados a {}"


@prueba("Los esquemas comprimidos conservan nombres y parámetros")
def _esquemas():
    from nexo.tools import cargar_todas

    cargar_todas()
    esquemas = registry.esquemas()
    assert len(esquemas) == len(registry.todas())
    nombres = {e["function"]["name"] for e in esquemas}
    assert "word_crear" in nombres and "ejecutar_powershell" in nombres
    for esquema in esquemas:
        funcion = esquema["function"]
        assert funcion["description"], funcion["name"]
        assert len(funcion["description"]) <= 165, (funcion["name"], len(funcion["description"]))
        assert funcion["parameters"]["type"] == "object"
        for definicion in funcion["parameters"]["properties"].values():
            if "description" in definicion:
                assert len(definicion["description"]) <= 85
    assert "ruta" in registry.obtener("word_crear").parametros["properties"]
    return f"{len(esquemas)} esquemas"


@prueba("El agente bloquea herramientas repetidas y fuerza el cierre")
def _anti_bucle():
    cfg = Config({"api_key": "sk-prueba", "carpeta_trabajo": str(RAIZ)})
    agente = Agente(cfg, emit=lambda *a: None)

    class LLMRepetitivo:
        def __init__(self):
            self.llamadas = 0
            self.cierres = 0

        def conversar(self, mensajes, herramientas=None, on_delta=None, max_tokens=None):
            self.llamadas += 1
            if herramientas is None:
                self.cierres += 1
                return {
                    "mensaje": {"role": "assistant", "content": "respuesta final"},
                    "contenido": "respuesta final",
                    "tool_calls": [],
                    "uso": 1,
                }
            return {
                "mensaje": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": f"c{self.llamadas}",
                            "type": "function",
                            "function": {"name": "info_sistema", "arguments": "{}"},
                        }
                    ],
                },
                "contenido": "",
                "tool_calls": [
                    {"id": f"c{self.llamadas}", "nombre": "info_sistema", "argumentos": "{}"}
                ],
                "uso": 1,
            }

    falso = LLMRepetitivo()
    agente.llm = falso
    texto = agente.responder("dame un dato del sistema")
    assert texto == "respuesta final", texto
    assert falso.cierres == 1, falso.cierres
    ejecutadas = [
        m
        for m in agente.mensajes
        if m.get("role") == "tool" and not str(m.get("content", "")).startswith("AVISO")
    ]
    bloqueadas = [
        m
        for m in agente.mensajes
        if m.get("role") == "tool" and str(m.get("content", "")).startswith("AVISO")
    ]
    assert len(ejecutadas) == 1, f"se ejecutó {len(ejecutadas)} veces la misma herramienta"
    assert len(bloqueadas) >= 2, f"no bloqueó las repeticiones: {len(bloqueadas)}"
    return f"1 ejecución + {len(bloqueadas)} bloqueos"


@prueba("Se limpian los marcadores crudos de herramientas filtrados como texto")
def _sanear():
    from nexo.llm import sanear_contenido

    crudo = (
        '<|tool_call:start|>name="excel_escribir"\n'
        '<|tool_arg:start|>name="ruta" string="true"<|tool_arg:value|>C:/x.xlsx'
        '<|tool_call:end|>'
    )
    assert sanear_contenido(crudo) == "", sanear_contenido(crudo)
    assert sanear_contenido('Hola, profesor.<|tool_call:start|>name="x"') == "Hola, profesor."
    assert sanear_contenido("Texto normal") == "Texto normal"
    assert sanear_contenido("") == ""
    return "marcadores eliminados"


@prueba("El agente se recupera si el modelo corta los argumentos de una herramienta")
def _reparar_argumentos():
    cfg = Config({"api_key": "sk-prueba", "carpeta_trabajo": str(RAIZ)})

    class LLMCortado:
        def __init__(self):
            self.llamadas = 0
            self.mensajes_ultimos = None

        def conversar(self, mensajes, herramientas=None, on_delta=None, max_tokens=None):
            self.llamadas += 1
            self.mensajes_ultimos = mensajes
            if self.llamadas == 1:
                raise ErrorLLM(
                    "El proveedor rechazó la solicitud (parámetros inválidos).",
                    "Invalid function arguments: Function arguments must be a valid JSON object.",
                )
            return {
                "mensaje": {"role": "assistant", "content": "Documento creado por partes."},
                "contenido": "Documento creado por partes.",
                "tool_calls": [],
                "uso": 1,
            }

    agente = Agente(cfg, emit=lambda *a: None)
    falso = LLMCortado()
    agente.llm = falso
    texto = agente.responder("Resume una guía larga de ABET.")
    assert texto == "Documento creado por partes.", texto
    assert falso.llamadas == 2, falso.llamadas
    # El aviso interno pide dividir el trabajo y no se muestra como error al usuario.
    avisos = [m for m in agente.mensajes if "[Sistema]" in str(m.get("content"))]
    assert avisos, avisos
    return "reintento tras argumentos cortados"


def resumen() -> int:
    total = len(_resultados)
    bien = sum(1 for _, ok, _ in _resultados if ok)
    mal = total - bien
    print("\n" + "=" * 60)
    print(f"RESUMEN STREAMING: {bien}/{total} correctas" + (f", {mal} fallidas" if mal else ""))
    for nombre, ok, detalle in _resultados:
        if not ok:
            print(f"  · FALLÓ {nombre}: {detalle[:250]}")
    print("=" * 60)
    return 0 if mal == 0 else 1


if __name__ == "__main__":
    sys.exit(resumen())
