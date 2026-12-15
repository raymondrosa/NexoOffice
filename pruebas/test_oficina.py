"""Pruebas de NexoOffice: oficina de agentes y enrutado.

Ejecutar:  python -m pruebas.test_oficina
"""

from __future__ import annotations

import sys
import tempfile
import traceback
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import nexo.config as config_mod  # noqa: E402
from nexo import oficina  # noqa: E402
from nexo.agent import Agente  # noqa: E402
from nexo.config import Config  # noqa: E402
from nexo.tools import cargar_todas  # noqa: E402

BASE = Path(tempfile.gettempdir()) / "nexo_pruebas" / "oficina"
BASE.mkdir(parents=True, exist_ok=True)
config_mod.RUTA_CONFIG = BASE / "config_oficina.json"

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


cargar_todas()


class LLMFalso:
    def __init__(self):
        self.mensajes = None
        self.herramientas = None

    def conversar(self, mensajes, herramientas=None, on_delta=None, max_tokens=None):
        self.mensajes = mensajes
        self.herramientas = herramientas
        return {
            "mensaje": {"role": "assistant", "content": "Listo."},
            "contenido": "Listo.",
            "tool_calls": [],
            "uso": 0,
        }


def _config(seleccion: str = "auto") -> Config:
    return Config(
        {
            "nombre_asistente": "Nexo",
            "nombre_usuario": "Prueba",
            "api_key": "sk-prueba",
            "carpeta_trabajo": str(BASE),
            "perfil": "misterbot",
            "agente_oficina": seleccion,
        }
    )


@prueba("La oficina tiene un equipo de agentes especializados")
def _equipo():
    agentes = oficina.listar()
    assert len(agentes) >= 9, len(agentes)
    ids = [agente.id for agente in agentes]
    for esperado in ("nexo", "misterbot", "abet", "calculos", "redactor", "tutor", "proyectos", "datos", "busqueda"):
        assert esperado in ids, ids
    for agente in agentes:
        assert agente.nombre and agente.emoji and agente.descripcion and agente.rol
    return f"{len(agentes)} agentes"


@prueba("La oficina asigna el agente adecuado según la tarea")
def _enrutado():
    casos = {
        "Necesito una rúbrica ABET para el portafolio": "abet",
        "Revisa el cálculo de la viga de concreto": "calculos",
        "Hazme un cronograma con presupuesto y riesgos": "proyectos",
        "Analiza este Excel y haz un gráfico": "datos",
        "Busca información en internet sobre ACI 318": "busqueda",
        "Redacta un informe técnico del laboratorio": "redactor",
        "Crea una presentación en PowerPoint": "documentos",
    }
    for texto, esperado in casos.items():
        agente = oficina.detectar(texto, "misterbot")
        assert agente.id == esperado, (texto, agente.id, esperado)
    # Una explicación va al tutor aunque mencione ingeniería.
    assert oficina.detectar("Explícame la carga viva y la carga muerta", "misterbot").id == "tutor"
    # Un saludo sin tarea concreta se queda con el agente por defecto.
    assert oficina.detectar("hola", "misterbot").id == "misterbot"
    return "7 áreas + tutor"


@prueba("Selección fija y modo automático")
def _resolver():
    assert oficina.resolver("abet", "hola").id == "abet"
    assert oficina.resolver("auto", "Necesito una rúbrica ABET", "misterbot").id == "abet"
    assert oficina.resolver("auto", "hola", "misterbot").id == "misterbot"
    assert oficina.resolver("no-existe", "hola").id == "nexo"
    return "auto y fijo"


@prueba("El agente anuncia su papel al mensaje de sistema")
def _sistema():
    cfg = _config("auto")
    agente = Agente(cfg, emit=lambda *a: None)
    eventos = []
    agente.emit = lambda tipo, datos=None: eventos.append((tipo, datos))
    falso = LLMFalso()
    agente.llm = falso
    agente.responder("Necesito una rúbrica ABET para el portafolio del curso.")
    avisos = [datos for tipo, datos in eventos if tipo == "agente"]
    assert avisos and avisos[0]["id"] == "abet", avisos
    sistema = falso.mensajes[0]["content"]
    assert "OFICINA DE AGENTES" in sistema, sistema[:400]
    assert "Asesor" in sistema and "Evaluador ABET" not in sistema, sistema[:600]
    return avisos[0]["nombre"]


@prueba("Con un agente fijo, todos los turnos van a ese agente")
def _fijo():
    cfg = _config("datos")
    agente = Agente(cfg, emit=lambda *a: None)
    eventos = []
    agente.emit = lambda tipo, datos=None: eventos.append((tipo, datos))
    agente.llm = LLMFalso()
    agente.responder("Hola, ¿cómo estás?")
    avisos = [datos for tipo, datos in eventos if tipo == "agente"]
    assert avisos and avisos[0]["id"] == "datos", avisos
    return "fijo: Analista de Datos"


@prueba("La ventana muestra NexoOffice y el agente de turno")
def _ventana():
    from nexo.gui import VentanaNexo

    app = VentanaNexo(config=_config())
    app.withdraw()
    try:
        assert "NexoOffice" in app.title(), app.title()
        assert hasattr(app, "lbl_agente"), "falta la etiqueta del agente"
        app._mostrar_agente({"id": "abet", "nombre": "Asesor", "emoji": "🎯"})
        assert "Asesor" in app.lbl_agente.cget("text"), app.lbl_agente.cget("text")
        from nexo.gui import DialogoOficina

        dialogo = DialogoOficina(app)
        dialogo.update_idletasks()
        assert dialogo.var.get() == "auto", dialogo.var.get()
        dialogo.destroy()
        return "titulo y agente visibles"
    finally:
        app._cerrar()


@prueba("Un colaborador personalizado se crea, se enruta y habla como su rol")
def _colaborador():
    cfg = _config("auto")
    cfg.colaboradores = [
        {
            "id": "custom_robotica",
            "nombre": "Profe Robótica",
            "emoji": "🤖",
            "descripcion": "Especialista en robótica y Arduino",
            "rol": "Eres «Profe Robótica», ayudas con Arduino y robótica educativa.",
            "palabras_clave": ["robotica", "arduino", "servo"],
        }
    ]
    agentes = oficina.listar(cfg)
    assert any(agente.id == "custom_robotica" for agente in agentes), [a.id for a in agentes]
    assert (
        oficina.detectar("Ayúdame con un proyecto de robótica y Arduino", "misterbot", cfg).id
        == "custom_robotica"
    )
    assert oficina.resolver("custom_robotica", "hola", config=cfg).id == "custom_robotica"
    assert oficina.obtener("custom_robotica", cfg).nombre == "Profe Robótica"

    agente = Agente(cfg, emit=lambda *a: None)
    eventos = []
    agente.emit = lambda tipo, datos=None: eventos.append((tipo, datos))
    falso = LLMFalso()
    agente.llm = falso
    agente.responder("Necesito ayuda con robótica y Arduino")
    avisos = [datos for tipo, datos in eventos if tipo == "agente"]
    assert avisos and avisos[0]["id"] == "custom_robotica", avisos
    assert "Profe Robótica" in falso.mensajes[0]["content"]
    return "colaborador enrutado"


@prueba("El id de un colaborador nuevo es único")
def _ids():
    cfg = _config("auto")
    cfg.colaboradores = [{"id": "custom_profe_robotica", "nombre": "Profe Robótica"}]
    primero = oficina.nuevo_id_colaborador("Profe Robótica", cfg)
    assert primero.startswith("custom_"), primero
    assert primero != "custom_profe_robotica", primero
    return primero


@prueba("La pestaña de agentes elige y muestra el agente activo")
def _pestana():
    from nexo.gui import VentanaNexo

    app = VentanaNexo(config=_config("auto"))
    app.withdraw()
    try:
        assert app._chips_agentes, "no se dibujó la barra de agentes"
        assert len(app._chips_agentes) >= 10, len(app._chips_agentes)
        app._elegir_agente("abet")
        assert app.config_obj.get("agente_oficina") == "abet"
        assert "Asesor" in app.lbl_agente.cget("text")
        app._elegir_agente("auto")
        assert app.config_obj.get("agente_oficina") == "auto"
        return f"{len(app._chips_agentes)} chips"
    finally:
        app._cerrar()


@prueba("Se puede crear un colaborador desde la ventana")
def _crear_gui():
    from nexo.gui import DialogoColaborador, VentanaNexo

    class OficinaFalsa:
        def __init__(self):
            self.recargado = False

        def _recargar(self):
            self.recargado = True

    app = VentanaNexo(config=_config("auto"))
    app.withdraw()
    try:
        antes = len(app._chips_agentes)
        oficina_falsa = OficinaFalsa()
        dialogo = DialogoColaborador(app, oficina_falsa, None)
        dialogo.update_idletasks()
        dialogo.var_nombre.set("Profe Datos")
        dialogo.var_emoji.set("📈")
        dialogo.var_descripcion.set("Ayuda con estadística")
        dialogo.var_claves.set("estadistica, regresion")
        dialogo.txt_rol.insert("1.0", "Eres Profe Datos y ayudas con estadística.")
        dialogo._guardar()
        datos = app.config_obj.get("colaboradores")
        assert isinstance(datos, list) and len(datos) == 1, datos
        assert datos[0]["nombre"] == "Profe Datos", datos[0]
        assert "estadistica" in datos[0]["palabras_clave"]
        assert oficina_falsa.recargado, "no recargó el diálogo de oficina"
        assert len(app._chips_agentes) == antes + 1, (antes, len(app._chips_agentes))
        return datos[0]["id"]
    finally:
        app._cerrar()


@prueba("Renombrar un agente de fábrica cambia su nombre en todo")
def _renombrar():
    cfg = _config("auto")
    cfg.nombres_agentes = {"abet": "Profe ABET"}
    assert oficina.obtener("abet", cfg).nombre == "Profe ABET"
    assert oficina.detectar("Necesito una rúbrica ABET", "misterbot", cfg).nombre == "Profe ABET"
    agente = Agente(cfg, emit=lambda *a: None)
    agente.agente_actual = oficina.obtener("abet", cfg)
    sistema = agente.sistema()
    assert "Profe ABET" in sistema
    assert "Ahora actúas como «Profe ABET»" in sistema
    return "nombre propio en el sistema"


@prueba("La ventana permite renombrar cualquier asistente")
def _renombrar_gui():
    from nexo.gui import DialogoNombreAgente, VentanaNexo

    class OficinaFalsa:
        def __init__(self):
            self.recargado = False

        def _recargar(self):
            self.recargado = True

    app = VentanaNexo(config=_config("auto"))
    app.withdraw()
    try:
        agente = oficina.obtener("datos", app.config_obj)
        oficina_falsa = OficinaFalsa()
        dialogo = DialogoNombreAgente(app, oficina_falsa, agente)
        dialogo.update_idletasks()
        dialogo.var_nombre.set("Analista Pro")
        dialogo._guardar()
        assert app.config_obj.get("nombres_agentes", {}).get("datos") == "Analista Pro"
        assert oficina.obtener("datos", app.config_obj).nombre == "Analista Pro"
        assert oficina_falsa.recargado, "no recargó el diálogo de oficina"
        assert any("Analista Pro" in chip.cget("text") for chip in app._chips_agentes)
        app._elegir_agente("datos")
        assert "Analista Pro" in app.lbl_agente.cget("text")
        return "renombrado en pestaña y cabecera"
    finally:
        app._cerrar()


def resumen() -> int:
    total = len(_resultados)
    bien = sum(1 for _, ok, _ in _resultados if ok)
    mal = total - bien
    print("\n" + "=" * 60)
    print(f"RESUMEN OFICINA: {bien}/{total} correctas" + (f", {mal} fallidas" if mal else ""))
    for nombre, ok, detalle in _resultados:
        if not ok:
            print(f"  · FALLÓ {nombre}: {detalle[:250]}")
    print("=" * 60)
    return 0 if mal == 0 else 1


if __name__ == "__main__":
    sys.exit(resumen())
