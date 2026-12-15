"""Pruebas de los perfiles de personalidad (MisterBot).

Ejecutar:  python -m pruebas.test_perfiles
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
from nexo import perfiles  # noqa: E402
from nexo.agent import Agente  # noqa: E402
from nexo.config import Config  # noqa: E402

BASE = Path(tempfile.gettempdir()) / "nexo_pruebas" / "perfiles"
BASE.mkdir(parents=True, exist_ok=True)
config_mod.RUTA_CONFIG = BASE / "config_perfiles.json"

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


def _config(perfil: str = "misterbot") -> Config:
    return Config(
        {
            "nombre_asistente": "Nexo",
            "nombre_usuario": "Prueba",
            "api_key": "sk-prueba",
            "perfil": perfil,
            "carpeta_trabajo": str(BASE),
        }
    )


@prueba("Se listan el perfil general y el de MisterBot")
def _listar():
    lista = perfiles.listar_perfiles()
    ids = [p.id for p in lista]
    assert "general" in ids, ids
    assert "misterbot" in ids, ids
    assert lista[0].id == "general", "el general debe ir primero"
    return ", ".join(ids)


@prueba("El perfil MisterBot conserva su entrenamiento académico")
def _contenido():
    perfil = perfiles.cargar_perfil("misterbot")
    assert perfil.nombre.startswith("MisterBot"), perfil.nombre
    assert perfil.descripcion, "sin descripción"
    texto = perfil.texto
    for clave in ("ABET", "Student Outcomes", "rúbrica", "evaluación", "Ingeniería", "recordar"):
        assert clave.lower() in texto.lower(), f"falta «{clave}»"
    assert len(texto) > 1500, len(texto)
    return f"{len(texto)} caracteres"


@prueba("Los perfiles desconocidos caen al general sin romper")
def _desconocido():
    assert perfiles.cargar_perfil("no-existe").id == "general"
    assert perfiles.cargar_perfil("").id == "general"
    assert perfiles.cargar_perfil(None).id == "general"
    assert perfiles.cargar_perfil("MISTERBOT").id == "misterbot", "debe ignorar mayúsculas"
    return "ok"


@prueba("El texto del perfil reemplaza el nombre del usuario")
def _usuario():
    texto = perfiles.texto_para_sistema("misterbot", "Prueba")
    assert "Prueba" in texto, texto[:200]
    assert "{usuario}" not in texto
    assert perfiles.texto_para_sistema("general", "Prueba") == ""
    return "ok"


@prueba("El mensaje de sistema incluye el perfil activo")
def _sistema():
    agente = Agente(_config("misterbot"), emit=lambda *a: None)
    sistema = agente.sistema()
    assert "PERFIL ACTIVO" in sistema, sistema[:300]
    assert "ABET" in sistema and "rúbrica" in sistema.lower()
    general = Agente(_config("general"), emit=lambda *a: None).sistema()
    assert "PERFIL ACTIVO" in general  # la sección existe, pero sin especialidad
    assert "Student Outcomes" not in general, "el perfil general no debe llevar ABET"
    return f"{len(sistema)} caracteres con perfil"


@prueba("Configuración: el perfil por defecto es MisterBot")
def _defecto():
    assert Config().get("perfil") == "misterbot", Config().get("perfil")
    return "misterbot"


@prueba("Un archivo de perfil propio se carga como nuevo perfil")
def _perfil_propio():
    original = perfiles.CARPETA_PERFILES
    temporal = BASE / "perfiles_prueba"
    temporal.mkdir(parents=True, exist_ok=True)
    (temporal / "demo.md").write_text(
        "# Perfil de Prueba\n> Solo para pruebas.\n\nEres un asistente de prueba.",
        encoding="utf-8",
    )
    try:
        perfiles.CARPETA_PERFILES = temporal
        lista = perfiles.listar_perfiles()
        ids = [p.id for p in lista]
        assert "demo" in ids, ids
        demo = perfiles.cargar_perfil("demo")
        assert demo.nombre == "Perfil de Prueba", demo.nombre
        assert demo.descripcion == "Solo para pruebas.", demo.descripcion
        assert "asistente de prueba" in demo.texto
    finally:
        perfiles.CARPETA_PERFILES = original
    return "perfil demo cargado"


@prueba("El perfil académico oculta PowerShell y programas al modelo")
def _ocultas():
    perfil = perfiles.cargar_perfil("misterbot")
    assert "ejecutar_powershell" in perfil.herramientas_ocultas, perfil.herramientas_ocultas
    assert "abrir_programa" in perfil.herramientas_ocultas
    assert "ocultar:" not in perfil.texto.lower(), "la marca de metadatos no debe llegar al prompt"

    class LLMQueCuenta:
        def __init__(self):
            self.herramientas = None

        def conversar(self, mensajes, herramientas=None, on_delta=None, max_tokens=None):
            self.herramientas = herramientas or []
            return {"mensaje": {}, "contenido": "ok", "tool_calls": [], "uso": 0}

    def ofrecidas(perfil_id: str) -> list[str]:
        agente = Agente(_config(perfil_id), emit=lambda *a: None)
        falso = LLMQueCuenta()
        agente.llm = falso
        agente.responder("hola")
        return [esquema["function"]["name"] for esquema in falso.herramientas]

    academico = ofrecidas("misterbot")
    general = ofrecidas("general")
    assert "ejecutar_powershell" not in academico, "el perfil académico no debe ofrecer PowerShell"
    assert "ejecutar_powershell" in general, "el perfil general sí lo conserva"
    assert "consultar_memoria" not in academico
    assert "consultar_memoria" not in general
    assert "word_crear" in academico and "recordar" in academico
    return f"académico {len(academico)} vs general {len(general)} herramientas"


def resumen() -> int:
    total = len(_resultados)
    bien = sum(1 for _, ok, _ in _resultados if ok)
    mal = total - bien
    print("\n" + "=" * 60)
    print(f"RESUMEN PERFILES: {bien}/{total} correctas" + (f", {mal} fallidas" if mal else ""))
    for nombre, ok, detalle in _resultados:
        if not ok:
            print(f"  · FALLÓ {nombre}: {detalle[:250]}")
    print("=" * 60)
    return 0 if mal == 0 else 1


if __name__ == "__main__":
    sys.exit(resumen())
