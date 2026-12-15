"""Pruebas de integración del núcleo de Nexo.

No llaman a la API real: usan un modelo falso para verificar el bucle del agente.
Ejecutar:  python -m pruebas.test_integracion
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from nexo import registry, rutas  # noqa: E402
from nexo.agent import Agente  # noqa: E402
from nexo.config import Config  # noqa: E402
from nexo.llm import ErrorLLM  # noqa: E402

BASE = Path(tempfile.gettempdir()) / "nexo_pruebas"
BASE.mkdir(parents=True, exist_ok=True)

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


def _config() -> Config:
    cfg = Config(
        {
            "nombre_asistente": "Nexo",
            "nombre_usuario": "Prueba",
            "api_key": "clave-de-prueba",
            "carpeta_trabajo": str(BASE),
            "confirmar_acciones": True,
            "max_historial": 40,
        }
    )
    rutas.configurar(cfg)
    return cfg


def _emitir_registro():
    eventos: list[tuple[str, object]] = []

    def emitir(tipo, datos=None):
        eventos.append((tipo, datos))

    return eventos, emitir


class LLMFalso:
    """Imita a ClienteLLM.conversar devolviendo respuestas preparadas."""

    def __init__(self, respuestas):
        self.respuestas = list(respuestas)
        self.llamadas = 0
        self.ultimos_mensajes = None
        self.herramientas = None

    def conversar(self, mensajes, herramientas=None, on_delta=None, max_tokens=None):
        self.llamadas += 1
        self.ultimos_mensajes = mensajes
        self.herramientas = herramientas
        if callable(on_delta):
            self.deltas = []
        if not self.respuestas:
            raise AssertionError("El agente pidió más respuestas de las previstas")
        return self.respuestas.pop(0)


def _respuesta_texto(texto: str) -> dict:
    return {
        "mensaje": {"role": "assistant", "content": texto},
        "contenido": texto,
        "tool_calls": [],
        "uso": 10,
    }


def _respuesta_herramienta(nombre: str, args: dict, id_: str = "call_1") -> dict:
    texto = json.dumps(args, ensure_ascii=False)
    return {
        "mensaje": {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {"id": id_, "type": "function", "function": {"name": nombre, "arguments": texto}}
            ],
        },
        "contenido": "",
        "tool_calls": [{"id": id_, "nombre": nombre, "argumentos": texto}],
        "uso": 10,
    }


# ----------------------------------------------------------------------
@prueba("Importar el núcleo y registrar herramientas")
def _importar():
    from nexo.tools import cargar_todas

    fallidos = cargar_todas()
    assert not fallidos, f"módulos fallidos: {fallidos}"
    total = len(registry.todas())
    assert total >= 15, f"solo {total} herramientas"
    return f"{total} herramientas"


@prueba("Nombres de herramientas únicos y esquemas válidos")
def _esquemas():
    vistos = set()
    for h in registry.todas():
        assert h.nombre not in vistos, f"duplicada: {h.nombre}"
        vistos.add(h.nombre)
        assert h.descripcion.strip(), f"{h.nombre} sin descripción"
        assert h.parametros.get("type") == "object", f"{h.nombre} con esquema inválido"
    esquemas = registry.esquemas()
    assert len(esquemas) == len(vistos)
    for e in esquemas:
        assert e["type"] == "function"
        assert {"name", "description", "parameters"} <= set(e["function"])
    return f"{len(esquemas)} esquemas"


@prueba("Herramienta inexistente devuelve ERROR en vez de excepción")
def _inexistente():
    texto = registry.ejecutar("no_existe", {})
    assert texto.startswith("ERROR"), texto
    return texto[:60]


@prueba("info_sistema devuelve datos del equipo")
def _info():
    texto = registry.ejecutar("info_sistema", {})
    assert "Sistema:" in texto, texto[:200]
    assert "Windows" in texto
    return texto.splitlines()[0][:50]


@prueba("Crear carpeta, escribir y leer un archivo")
def _archivos():
    cfg = _config()
    destino = BASE / "sub" / "prueba.txt"
    r = registry.ejecutar("crear_carpeta", {"ruta": str(BASE / "sub")})
    assert "Listo" in r, r
    r = registry.ejecutar(
        "escribir_archivo",
        {"ruta": str(destino), "contenido": "Hola Nexo\nsegunda línea", "sobrescribir": True},
    )
    assert "Listo" in r, r
    assert destino.exists(), "no se creó el archivo"
    leido = registry.ejecutar("leer_archivo", {"ruta": str(destino)})
    assert "Hola Nexo" in leido, leido[:200]
    assert "segunda línea" in leido
    return "roundtrip ok"


@prueba("Archivo inexistente devuelve ERROR claro")
def _leer_inexistente():
    texto = registry.ejecutar("leer_archivo", {"ruta": str(BASE / "no_existe_xyz.txt")})
    assert texto.startswith("ERROR"), texto
    return texto[:60]


@prueba("listar_carpeta y buscar_archivos")
def _listar():
    texto = registry.ejecutar("listar_carpeta", {"ruta": str(BASE)})
    assert "Carpeta:" in texto, texto[:200]
    busqueda = registry.ejecutar("buscar_archivos", {"patron": "*.txt", "ruta": str(BASE)})
    assert "prueba.txt" in busqueda, busqueda[:200]
    return "ok"


@prueba("ejecutar_powershell devuelve la salida del comando")
def _powershell():
    texto = registry.ejecutar("ejecutar_powershell", {"comando": "Write-Output 'hola-nexo'"})
    assert "hola-nexo" in texto, texto[:300]
    assert "Código de salida: 0" in texto
    return "ok"


@prueba("ejecutar_powershell captura errores sin romperse")
def _powershell_error():
    texto = registry.ejecutar("ejecutar_powershell", {"comando": "ComandoQueNoExisteXyz -x"})
    assert "ERROR" in texto or "no se reconoce" in texto.lower() or "Código de salida: 1" in texto
    return texto.splitlines()[0][:60]


@prueba("buscar_web devuelve resultados de Internet")
def _buscar_web():
    texto = registry.ejecutar("buscar_web", {"consulta": "capital de Francia", "max_resultados": 3})
    assert not texto.startswith("ERROR"), texto[:300]
    assert "http" in texto
    return texto.splitlines()[0][:70]


@prueba("leer_pagina extrae texto limpio")
def _leer_pagina():
    texto = registry.ejecutar("leer_pagina", {"url": "https://example.com", "max_caracteres": 800})
    assert not texto.startswith("ERROR"), texto[:300]
    assert "Example Domain" in texto or "example" in texto.lower()
    return "ok"


@prueba("capturar_pantalla genera un PNG")
def _captura():
    ruta = BASE / "captura_prueba.png"
    texto = registry.ejecutar("capturar_pantalla", {"ruta": str(ruta)})
    assert "Listo" in texto, texto
    creadas = list(BASE.glob("captura_prueba*.png"))
    assert creadas, "no se creó el PNG"
    assert creadas[0].stat().st_size > 1000, "PNG demasiado pequeño"
    return f"{creadas[0].name} {creadas[0].stat().st_size // 1024} KB"


@prueba("Confirmación: denegar impide la acción")
def _denegar():
    cfg = _config()
    destino = BASE / "no_debe_crearse.txt"
    if destino.exists():
        destino.unlink()
    registry.set_confirmador(lambda nombre, resumen: False)
    try:
        texto = registry.ejecutar(
            "escribir_archivo", {"ruta": str(destino), "contenido": "x", "sobrescribir": True}
        )
    finally:
        registry.set_confirmador(lambda nombre, resumen: True)
    assert "DENEGÓ" in texto, texto
    assert not destino.exists(), "se escribió a pesar de la denegación"
    return "bloqueado correctamente"


@prueba("Confirmación: aceptar ejecuta la acción")
def _aceptar():
    cfg = _config()
    destino = BASE / "si_debe_crearse.txt"
    if destino.exists():
        destino.unlink()
    pedidos = []

    def confirmador(nombre, resumen):
        pedidos.append(nombre)
        return True

    registry.set_confirmador(confirmador)
    try:
        texto = registry.ejecutar(
            "escribir_archivo", {"ruta": str(destino), "contenido": "ok", "sobrescribir": True}
        )
    finally:
        registry.set_confirmador(None)
    assert destino.exists(), texto
    assert pedidos == ["escribir_archivo"], pedidos
    return "ok"


@prueba("Memoria: recordar y consultar")
def _memoria():
    import tempfile
    from pathlib import Path

    from nexo import agent as agent_mod
    from nexo import memoria

    # Nunca escribir en la memoria real del usuario.
    temporal = Path(tempfile.gettempdir()) / "nexo_pruebas" / "memoria" / "memoria.md"
    temporal.parent.mkdir(parents=True, exist_ok=True)
    originales = (memoria.RUTA_MEMORIA, memoria.DIR_MEMORIAS, agent_mod.RUTA_MEMORIA)
    memoria.RUTA_MEMORIA = temporal
    memoria.DIR_MEMORIAS = temporal.parent / "agentes"
    agent_mod.RUTA_MEMORIA = temporal
    try:
        cfg = _config()
        memoria.configurar(cfg)
        memoria.configurar_agente("nexo")
        r = registry.ejecutar("recordar", {"dato": "prefiere documentos en español", "categoria": "preferencia"})
        assert "guardada" in r.lower(), r
        contenido = registry.ejecutar("consultar_memoria", {})
        assert "documentos en español" in contenido, contenido[-300:]
        assert memoria.leer_agente("nexo").find("documentos en español") >= 0
        assert "documentos en español" not in memoria.leer_agente("abet")
        return "ok"
    finally:
        memoria.RUTA_MEMORIA, memoria.DIR_MEMORIAS, agent_mod.RUTA_MEMORIA = originales
        memoria.configurar_agente("nexo")


@prueba("Agente: un turno con herramienta y respuesta final")
def _agente_bucle():
    cfg = _config()
    eventos, emitir = _emitir_registro()
    agente = Agente(cfg, emit=emitir)
    agente.llm = LLMFalso(
        [
            _respuesta_herramienta("info_sistema", {}),
            _respuesta_texto("Tu equipo es Windows 11."),
        ]
    )
    texto = agente.responder("¿Qué sistema operativo tengo?")
    assert texto == "Tu equipo es Windows 11.", texto
    tipos = [t for t, _ in eventos]
    assert "herramienta" in tipos, tipos
    assert "resultado" in tipos, tipos
    assert "fin" in tipos, tipos
    # El historial debe contener el mensaje de herramienta con su tool_call_id
    roles = [m.get("role") for m in agente.mensajes]
    assert roles == ["user", "assistant", "tool", "assistant"], roles
    assert agente.mensajes[2]["tool_call_id"] == "call_1"
    return f"{agente.llm.llamadas} llamadas, roles={roles}"


@prueba("Agente: el prompt de sistema incluye nombre, fecha y carpeta")
def _sistema():
    cfg = _config()
    agente = Agente(cfg, emit=lambda *a: None)
    sistema = agente.sistema()
    assert "Nexo" in sistema
    assert "Prueba" in sistema
    assert str(BASE) in sistema
    assert "Fecha y hora" in sistema
    return f"{len(sistema)} caracteres"


@prueba("Agente: argumentos JSON inválidos se devuelven como observación")
def _json_malo():
    cfg = _config()
    eventos, emitir = _emitir_registro()
    agente = Agente(cfg, emit=emitir)
    respuesta = _respuesta_herramienta("info_sistema", {})
    respuesta["mensaje"]["tool_calls"][0]["function"]["arguments"] = "{no es json"
    respuesta["tool_calls"][0]["argumentos"] = "{no es json"
    agente.llm = LLMFalso([respuesta, _respuesta_texto("Listo, corregido.")])
    texto = agente.responder("hazlo")
    assert texto == "Listo, corregido.", texto
    ultimo_tool = [m for m in agente.mensajes if m.get("role") == "tool"][-1]
    assert "ERROR" in ultimo_tool["content"], ultimo_tool
    return "ok"


@prueba("Agente: error del modelo se muestra y no deja el turno a medias")
def _error_llm():
    cfg = _config()
    eventos, emitir = _emitir_registro()
    agente = Agente(cfg, emit=emitir)

    class LLMRoto:
        def conversar(self, mensajes, herramientas=None, on_delta=None, max_tokens=None):
            raise ErrorLLM("La clave API no es válida.")

    agente.llm = LLMRoto()
    texto = agente.responder("hola")
    assert texto == ""
    errores = [d for t, d in eventos if t == "error"]
    assert errores and "clave API" in errores[0], eventos
    assert agente.mensajes == [], agente.mensajes
    return "ok"


@prueba("Agente: se detiene al alcanzar el máximo de pasos")
def _max_pasos():
    cfg = _config()
    cfg.max_pasos = 3
    eventos, emitir = _emitir_registro()
    agente = Agente(cfg, emit=emitir)
    # Herramientas con argumentos distintos: no disparan la protección anti-bucle.
    agente.llm = LLMFalso(
        [
            _respuesta_herramienta("listar_carpeta", {"ruta": f"C:/tmp/paso{i}"}, f"c{i}")
            for i in range(3)
        ]
    )
    texto = agente.responder("da vueltas")
    assert "demasiados pasos" in texto, texto
    return "cortó en 3 pasos"


@prueba("Agente: bloquea la misma herramienta repetida y cierra el turno")
def _anti_bucle_integracion():
    cfg = _config()
    eventos, emitir = _emitir_registro()
    agente = Agente(cfg, emit=emitir)
    agente.llm = LLMFalso(
        [
            _respuesta_herramienta("info_sistema", {}, "c1"),
            _respuesta_herramienta("info_sistema", {}, "c2"),
            _respuesta_herramienta("info_sistema", {}, "c3"),
            _respuesta_texto("respuesta final"),
        ]
    )
    texto = agente.responder("consulta el sistema")
    assert texto == "respuesta final", texto
    bloqueadas = [
        m
        for m in agente.mensajes
        if m.get("role") == "tool" and str(m.get("content", "")).startswith("AVISO")
    ]
    assert len(bloqueadas) >= 2, len(bloqueadas)
    ejecutadas = [
        m
        for m in agente.mensajes
        if m.get("role") == "tool" and not str(m.get("content", "")).startswith("AVISO")
    ]
    assert len(ejecutadas) == 1, len(ejecutadas)
    return f"1 ejecución + {len(bloqueadas)} bloqueos"


@prueba("El agente nunca devuelve marcadores crudos de herramientas como texto")
def _marcadores():
    cfg = _config()
    agente = Agente(cfg, emit=lambda *a: None)
    sucio = '<|tool_call:start|>name="excel_escribir"<|tool_arg:value|>x<|tool_call:end|>'
    agente.llm = LLMFalso([_respuesta_texto(sucio), _respuesta_texto("respuesta limpia")])
    texto = agente.responder("hola")
    assert texto == "respuesta limpia", texto
    assert "<|tool" not in texto
    return "se recuperó sola del texto contaminado"


@prueba("El agente no ofrece consultar_memoria (sus notas ya van en el contexto)")
def _sin_consultar_memoria():
    cfg = _config()
    agente = Agente(cfg, emit=lambda *a: None)
    falso = LLMFalso([_respuesta_texto("ok")])
    agente.llm = falso
    agente.responder("hola")
    nombres = [esquema["function"]["name"] for esquema in (falso.herramientas or [])]
    assert "consultar_memoria" not in nombres, nombres
    assert "recordar" in nombres, "la memoria de escritura sí debe estar"
    return f"{len(nombres)} herramientas ofrecidas"


@prueba("Config: guardar y recargar conserva los valores")
def _config_roundtrip():
    import nexo.config as config_mod

    original = config_mod.RUTA_CONFIG
    temporal = Path(tempfile.gettempdir()) / "nexo_pruebas" / "config_prueba.json"
    try:
        config_mod.RUTA_CONFIG = temporal
        cfg = Config()
        cfg.nombre_asistente = "Asistente de Prueba"
        cfg.voz_velocidad = 210
        cfg.modelo = "modelo-x"
        cfg.guardar()
        otra = Config.cargar()
        assert otra.nombre_asistente == "Asistente de Prueba", otra.nombre_asistente
        assert otra.voz_velocidad == 210
        assert otra.modelo == "modelo-x"
        assert otra.max_pasos == Config().max_pasos
    finally:
        config_mod.RUTA_CONFIG = original
    return "ok"


@prueba("Config: valores desconocidos y JSON corrupto no rompen la carga")
def _config_corrupta():
    import nexo.config as config_mod

    original = config_mod.RUTA_CONFIG
    temporal = Path(tempfile.gettempdir()) / "nexo_pruebas" / "config_corrupta.json"
    try:
        temporal.write_text("{ esto no es json", encoding="utf-8")
        config_mod.RUTA_CONFIG = temporal
        cfg = Config.cargar()
        assert cfg.nombre_asistente, "sin valores por defecto"
    finally:
        config_mod.RUTA_CONFIG = original
    return "ok"


@prueba("Sin clave API el agente avisa en vez de fallar")
def _sin_clave():
    cfg = Config({"api_key": "", "carpeta_trabajo": str(BASE)})
    eventos, emitir = _emitir_registro()
    agente = Agente(cfg, emit=emitir)
    texto = agente.responder("hola")
    assert texto == ""
    assert any("clave API" in str(d) for t, d in eventos if t == "error"), eventos
    return "ok"


@prueba("El agente recuerda crear el archivo si el modelo solo responde texto")
def _recordar_crear_archivo():
    from nexo.agent import _pide_crear_archivo

    assert _pide_crear_archivo("Crea un documento Word en C:\\MisDocumentos\\x.docx")
    assert _pide_crear_archivo("Genera un archivo de texto con la lista")
    assert not _pide_crear_archivo("Explícame la diferencia entre cargas")
    assert not _pide_crear_archivo("Hola, ¿cómo estás?")

    cfg = _config()
    agente = Agente(cfg, emit=lambda *a: None)
    destino = BASE / "recordar_creacion.txt"
    if destino.exists():
        destino.unlink()
    agente.llm = LLMFalso(
        [
            _respuesta_texto("Aquí tiene el resumen que preparé."),
            _respuesta_herramienta(
                "escribir_archivo",
                {"ruta": str(destino), "contenido": "Contenido del documento de prueba."},
                "c1",
            ),
            _respuesta_texto("Documento creado en la ruta indicada."),
        ]
    )
    texto = agente.responder(f"Crea un archivo en {destino} con el resumen del curso.")
    assert "Documento creado" in texto, texto
    assert destino.exists(), "no se creó el archivo"
    recordatorios = [
        mensaje
        for mensaje in agente.mensajes
        if "[Sistema] El usuario pidió CREAR" in str(mensaje.get("content"))
    ]
    assert recordatorios, "no se recordó crear el archivo"
    return "recordatorio y archivo creado"


@prueba("El agente corta las lecturas excesivas de un mismo archivo")
def _tope_lecturas():
    cfg = _config()
    agente = Agente(cfg, emit=lambda *a: None)
    ruta = BASE / "lectura.txt"
    ruta.write_text("Contenido de prueba para el tope de lecturas.", encoding="utf-8")
    respuestas = [
        _respuesta_herramienta(
            "leer_archivo", {"ruta": str(ruta), "max_caracteres": 100 + indice}, f"c{indice}"
        )
        for indice in range(7)
    ]
    respuestas.append(_respuesta_texto("Listo con el contenido leído."))
    agente.llm = LLMFalso(respuestas)
    texto = agente.responder("Resume el archivo de lectura.")
    assert texto == "Listo con el contenido leído.", texto
    bloqueos = [
        mensaje
        for mensaje in agente.mensajes
        if "tope de lecturas" in str(mensaje.get("content"))
    ]
    assert len(bloqueos) >= 2, len(bloqueos)
    return f"{len(bloqueos)} lecturas bloqueadas"


@prueba("Memoria: cada asistente guarda sus propias notas y la autoextracción")
def _memoria_por_agente():
    from nexo import memoria

    base = Path(tempfile.gettempdir()) / "nexo_pruebas" / "memoria_agentes"
    base.mkdir(parents=True, exist_ok=True)
    originales = (memoria.RUTA_MEMORIA, memoria.DIR_MEMORIAS)
    try:
        memoria.RUTA_MEMORIA = base / "memoria.md"
        memoria.DIR_MEMORIAS = base / "agentes"
        if memoria.RUTA_MEMORIA.exists():
            memoria.RUTA_MEMORIA.unlink()
        if memoria.DIR_MEMORIAS.exists():
            for archivo in memoria.DIR_MEMORIAS.glob("*.md"):
                archivo.unlink()
        memoria.configurar(_config())
        memoria.configurar_agente("abet")
        registry.ejecutar(
            "recordar", {"dato": "prefiere rúbricas con niveles 1-4", "categoria": "preferencia"}
        )
        memoria.configurar_agente("misterbot")
        registry.ejecutar(
            "recordar", {"dato": "trabaja con ABET", "categoria": "proyecto"}
        )
        assert "niveles 1-4" in memoria.leer_agente("abet")
        assert "niveles 1-4" not in memoria.leer_agente("misterbot")
        assert "trabaja con ABET" in memoria.leer_agente("misterbot")
        texto_abet = memoria.leer_para("abet")
        assert "niveles 1-4" in texto_abet and "trabaja con ABET" not in texto_abet

        class ClienteFalso:
            def conversar(self, mensajes, herramientas=None, on_delta=None, max_tokens=None):
                return {
                    "contenido": (
                        '```json\n{"hechos": ["El usuario se llama Profe Prueba", '
                        '"Prefiere respuestas breves"]}\n```'
                    )
                }

        hechos = memoria.extraer_hechos(
            "Hola, me llamo Profe Prueba y prefiero respuestas breves",
            "Anotado.",
            cliente=ClienteFalso(),
        )
        assert hechos == [
            "El usuario se llama Profe Prueba",
            "Prefiere respuestas breves",
        ], hechos
        assert memoria.guardar_hechos(hechos + hechos, "abet") == 2
        assert memoria.guardar_hechos(hechos, "abet") == 0, "guardó duplicados"
        assert "Profe Prueba" in memoria.leer_agente("abet")
        assert "Profe Prueba" not in memoria.leer_agente("misterbot")
        memoria.configurar_agente("abet")
        memoria.olvidar_memoria("Profe Prueba")
        assert "Profe Prueba" not in memoria.leer_agente("abet")
        return "notas por agente, autoextracción y borrado"
    finally:
        memoria.RUTA_MEMORIA, memoria.DIR_MEMORIAS = originales
        memoria.configurar_agente("nexo")


@prueba("Web: enlaces de Bing, extracción HTML y orquestación de investigación")
def _web_utilidades():
    import base64
    from unittest import mock

    from nexo.tools import web

    destino = "https://example.com/nota"
    codificado = base64.urlsafe_b64encode(destino.encode()).decode().rstrip("=")
    href = f"https://www.bing.com/ck/a?!&&u=a1{codificado}&ntb=1"
    assert web._normalizar_enlace(href) == destino, web._normalizar_enlace(href)

    titulo, texto = web._extraer_html(
        b"<html><head><title>Hola</title></head><body><nav>Men\xc3\xba</nav>"
        b"<main>Contenido <b>real</b></main></body></html>",
        "https://x.test",
    )
    assert titulo == "Hola", titulo
    assert "Contenido" in texto and "real" in texto and "Men" not in texto, texto

    resultados = [
        {"titulo": "A", "url": "https://a.test", "resumen": "resumen A"},
        {"titulo": "B", "url": "https://b.test", "resumen": "resumen B"},
    ]
    with mock.patch.object(
        web, "_intentar_busqueda", return_value=("DuckDuckGo", resultados, [])
    ), mock.patch.object(
        web, "leer_pagina", return_value="Contenido leído de la página"
    ) as leida:
        salida = web.investigar_web("consulta", max_paginas=1, max_caracteres=1000)
    assert "Contenido leído" in salida and "https://a.test" in salida, salida
    assert "https://b.test" in salida, salida
    assert leida.call_count == 1, leida.call_count
    return "Bing, HTML e investigación"


def resumen() -> int:
    total = len(_resultados)
    bien = sum(1 for _, ok, _ in _resultados if ok)
    mal = total - bien
    print("\n" + "=" * 60)
    print(f"RESUMEN: {bien}/{total} pruebas correctas" + (f", {mal} fallidas" if mal else ""))
    if mal:
        print("\nFallidas:")
        for nombre, ok, detalle in _resultados:
            if not ok:
                print(f"  · {nombre}: {detalle[:300]}")
    print("=" * 60)
    return 0 if mal == 0 else 1


if __name__ == "__main__":
    sys.exit(resumen())
