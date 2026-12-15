"""Pruebas del modo Reunión: apuntes de varios hablantes y acta en Word.

Ejecutar:  python -m pruebas.test_reunion
"""

from __future__ import annotations

import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import nexo.config as config_mod  # noqa: E402
from nexo import modos, registry  # noqa: E402
from nexo.config import Config  # noqa: E402
from nexo.reunion import FRASES_FIN_REUNION, ModoReunion, es_fin_reunion  # noqa: E402
from nexo.tools import cargar_todas  # noqa: E402

BASE = Path(tempfile.gettempdir()) / "nexo_pruebas" / "reunion"
BASE.mkdir(parents=True, exist_ok=True)
config_mod.RUTA_CONFIG = BASE / "config_reunion.json"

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


class MotorReunion:
    """Micrófono falso: devuelve frases preparadas y nunca habla."""

    def __init__(self, textos=()):
        self.textos = list(textos)
        self.hablados: list[str] = []
        self.detenciones = 0

    @property
    def disponible(self) -> bool:
        return True

    def stt_disponible(self) -> bool:
        return True

    def escuchar_idiomas(self, idiomas=None, segundos_max=9.0, silencio_fin=1.3,
                         umbral=None, cancelar=None):
        if self.textos:
            time.sleep(0.01)
            return "es", self.textos.pop(0)
        for _ in range(300):
            if cancelar is not None and cancelar.is_set():
                return "", ""
            time.sleep(0.01)
        return "", ""

    def escuchar(self, segundos_max=9.0, silencio_fin=1.3, idioma=None, cancelar=None):
        return ""

    def hablar(self, texto, al_terminar=None, voz=None):
        self.hablados.append(str(texto))

    def esperar(self, timeout=30.0):
        return None

    def detener(self):
        self.detenciones += 1


def _config() -> Config:
    return Config(
        {
            "nombre_asistente": "Nexo",
            "nombre_usuario": "Prueba",
            "api_key": "sk-prueba",
            "carpeta_trabajo": str(BASE),
            "voz_activa": True,
        }
    )


@prueba("Reconocer las frases para terminar la reunión")
def _frases():
    assert es_fin_reunion("terminar reunión")
    assert es_fin_reunion("Fin de la reunión, gracias.")
    assert not es_fin_reunion("Vamos a terminar el presupuesto del proyecto")
    assert len(FRASES_FIN_REUNION) >= 5
    return "ok"


@prueba("La reunión transcribe varias intervenciones sin responder en voz alta")
def _transcribe():
    motor = MotorReunion(
        ["Buenos días a todos", "Vamos a revisar el presupuesto", "terminar reunión"]
    )
    lineas: list[tuple[str, str]] = []
    fin: dict = {}
    reunion = ModoReunion(
        motor,
        _config(),
        on_texto=lambda idioma, texto: lineas.append((idioma, texto)),
        on_fin=lambda transcripcion, motivo: fin.update(
            transcripcion=transcripcion, motivo=motivo
        ),
    )
    assert reunion.iniciar() is True
    reunion.esperar(6)
    assert len(lineas) == 2, lineas
    assert "presupuesto" in fin["transcripcion"], fin
    assert fin["motivo"] == "frase_parada", fin["motivo"]
    assert motor.hablados == [], "la reunión no debe responder en voz alta"
    assert reunion.transcripcion().startswith("[")
    return f"{len(lineas)} intervenciones"


@prueba("La herramienta iniciar_reunion pide el modo y la ruta")
def _tool():
    modos.limpiar()
    respuesta = registry.ejecutar(
        "iniciar_reunion", {"ruta": "C:\\MisDocumentos\\Acta_Reunion.docx"}
    )
    pedido = modos.tomar_solicitud()
    assert pedido is not None and pedido["tipo"] == "reunion", pedido
    assert pedido["ruta"].endswith("Acta_Reunion.docx"), pedido
    assert "reunión" in respuesta.lower(), respuesta
    return "modo reunión pedido"


@prueba("La ventana activa y detiene el modo reunión")
def _ventana_modo():
    from nexo.gui import VentanaNexo

    app = VentanaNexo(config=_config())
    app.withdraw()
    app.motor_voz = lambda forzar=False: MotorReunion([])
    try:
        assert app._iniciar_reunion() is True
        assert app._reunion is not None and app._reunion.activo
        assert app._modo_voz_activo() is True
        assert app.barra_modo.winfo_children(), "no mostró la franja del modo"
        app._detener_modos()
        for _ in range(150):
            app.update()
            if app._reunion is None:
                break
            time.sleep(0.02)
        assert app._reunion is None
        for _ in range(100):
            app.update()
            time.sleep(0.02)
        assert app.boton_continuo.cget("text") == "Manos libres"
        return "activado y detenido"
    finally:
        app._detener_modos()
        app._cerrar()


@prueba("El acta se redacta con el modelo y se guarda en Word")
def _acta():
    from nexo.gui import VentanaNexo

    cfg = _config()
    app = VentanaNexo(config=cfg)
    app.withdraw()
    destino = BASE / "Acta_Prueba.docx"
    if destino.exists():
        destino.unlink()
    app._ruta_acta = str(destino)
    creados: list[str] = []

    class LLMFalso:
        def __init__(self, *args, **kwargs):
            pass

        def conversar(self, mensajes, herramientas=None, on_delta=None, max_tokens=None):
            assert herramientas is None, "el acta no debe usar herramientas"
            return {
                "contenido": (
                    "# Acta de reunión\n## Temas tratados\n- Presupuesto del proyecto\n"
                    "## Acuerdos\n- Revisar el presupuesto el viernes"
                ),
                "mensaje": {"role": "assistant", "content": "..."},
                "tool_calls": [],
                "uso": 10,
            }

    def word_falso(ruta, titulo, contenido="", subtitulo=""):
        Path(ruta).write_text(f"{titulo}\n{contenido}", encoding="utf-8")
        creados.append(str(ruta))
        return f"Listo. Documento Word creado: {ruta}"

    try:
        with mock.patch("nexo.llm.ClienteLLM", LLMFalso), mock.patch(
            "nexo.tools.office.word_crear", word_falso
        ):
            app._generar_acta("[10:00] (ES) Hola a todos. Revisemos el presupuesto.")
        for _ in range(150):
            app.update()
            if "Acta guardada" in app.chat.get("1.0", "end"):
                break
            time.sleep(0.02)
        assert destino.exists(), "no se creó el acta"
        contenido = destino.read_text(encoding="utf-8")
        assert "Acta de reunión" in contenido and "Presupuesto" in contenido, contenido[:300]
        assert "Acta guardada" in app.chat.get("1.0", "end")
        return f"{destino.stat().st_size} bytes"
    finally:
        app._cerrar()


def resumen() -> int:
    total = len(_resultados)
    bien = sum(1 for _, ok, _ in _resultados if ok)
    mal = total - bien
    print("\n" + "=" * 60)
    print(f"RESUMEN REUNION: {bien}/{total} correctas" + (f", {mal} fallidas" if mal else ""))
    for nombre, ok, detalle in _resultados:
        if not ok:
            print(f"  · FALLÓ {nombre}: {detalle[:250]}")
    print("=" * 60)
    return 0 if mal == 0 else 1


if __name__ == "__main__":
    sys.exit(resumen())
