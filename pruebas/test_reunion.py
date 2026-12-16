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

    def __init__(self, textos=(), retraso=0.01):
        self.textos = list(textos)
        self.hablados: list[str] = []
        self.detenciones = 0
        self.retraso = float(retraso)

    @property
    def disponible(self) -> bool:
        return True

    def stt_disponible(self) -> bool:
        return True

    def escuchar_idiomas(self, idiomas=None, segundos_max=9.0, silencio_fin=1.3,
                         umbral=None, cancelar=None):
        if self.textos:
            time.sleep(self.retraso)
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


@prueba("La herramienta iniciar_reunion acepta el audio del sistema")
def _tool_fuente():
    modos.limpiar()
    registry.ejecutar(
        "iniciar_reunion",
        {"ruta": "C:\\MisDocumentos\\Acta_Reunion.docx", "fuente": "sistema"},
    )
    pedido = modos.tomar_solicitud()
    assert pedido is not None and pedido["tipo"] == "reunion", pedido
    assert pedido["fuente"] == "sistema", pedido
    modos.limpiar()
    registry.ejecutar("iniciar_reunion", {"fuente": "ambos"})
    assert modos.tomar_solicitud()["fuente"] == "ambos"
    modos.limpiar()
    registry.ejecutar("iniciar_reunion", {"fuente": "inventada"})
    assert modos.tomar_solicitud()["fuente"] == "", "fuente inválida debe quedar vacía"
    return "microfono/sistema/ambos"


@prueba("Reunión: escucha micrófono y audio del sistema a la vez sin duplicar")
def _dos_fuentes():
    micro = MotorReunion(
        ["Estamos en la sala", "Hola a todos", "terminar reunión"], retraso=0.15
    )
    sistema = MotorReunion(
        [
            "Hola a todos",
            "Buenos días desde la videollamada",
            "Acordamos revisar el presupuesto",
        ],
        retraso=0.03,
    )
    lineas: list[tuple[str, str, str]] = []
    fin: dict = {}
    reunion = ModoReunion(
        micro,
        _config(),
        motor_sistema=sistema,
        on_texto_origen=lambda idioma, texto, origen: lineas.append(
            (idioma, texto, origen)
        ),
        on_fin=lambda transcripcion, motivo: fin.update(
            transcripcion=transcripcion, motivo=motivo
        ),
    )
    assert reunion.iniciar() is True
    reunion.esperar(8)
    assert fin.get("motivo") == "frase_parada", fin
    origenes = {origen for _i, _t, origen in lineas}
    assert origenes == {"microfono", "sistema"}, lineas
    texto = fin["transcripcion"]
    assert "Estamos en la sala" in texto and "desde la videollamada" in texto, texto
    assert "Micrófono" in texto and "Sistema" in texto, texto
    assert texto.count("Hola a todos") == 1, texto
    return f"{len(lineas)} intervenciones de 2 fuentes"


@prueba("Reunión: modo solo audio del sistema (sin micrófono)")
def _solo_sistema():
    sistema = MotorReunion(
        ["Punto uno desde la videollamada", "Punto dos del acta"], retraso=0.05
    )
    lineas: list[tuple[str, str]] = []
    fin: dict = {}
    reunion = ModoReunion(
        None,
        _config(),
        motor_sistema=sistema,
        on_texto_origen=lambda idioma, texto, origen: lineas.append((texto, origen)),
        on_fin=lambda transcripcion, motivo: fin.update(
            transcripcion=transcripcion, motivo=motivo
        ),
    )
    assert reunion.iniciar() is True
    for _ in range(100):
        if len(lineas) >= 2:
            break
        time.sleep(0.03)
    reunion.detener()
    reunion.esperar(6)
    assert len(lineas) == 2, lineas
    assert all(origen == "sistema" for _t, origen in lineas), lineas
    assert "Punto uno desde la videollamada" in fin["transcripcion"], fin
    assert "Sistema" in fin["transcripcion"]
    assert fin["motivo"] == "detenido", fin
    return "solo sistema"


@prueba("Audio del sistema: conversión a 16 kHz y detección de loopback")
def _audio_sistema():
    import numpy as np

    from nexo import audio_sistema

    # 1 segundo de tono a 48 kHz mono -> 16000 muestras int16
    tono = (np.sin(2 * np.pi * 440 * np.linspace(0, 1, 48000, endpoint=False)) * 8000).astype(
        np.int16
    )
    convertido = audio_sistema._a_16k_mono(tono.tobytes(), 1, 48000)
    assert convertido is not None and len(convertido) == 16000, len(convertido or [])
    assert convertido.dtype == np.int16
    # Estéreo: mezcla los dos canales
    estereo = np.repeat(tono[:4800], 2)
    convertido = audio_sistema._a_16k_mono(estereo.tobytes(), 2, 48000)
    assert len(convertido) == 1600, len(convertido or [])
    assert isinstance(audio_sistema.disponible(), bool)
    assert isinstance(audio_sistema.loopback_disponible(), bool)
    return "16 kHz y loopback consultable"


@prueba("La ventana activa el modo reunión solo con audio del sistema")
def _ventana_sistema():
    from nexo import audio_sistema
    from nexo.gui import VentanaNexo

    sistema = MotorReunion(["Hola desde la videollamada"], retraso=0.05)
    app = VentanaNexo(config=_config())
    app.withdraw()
    app.motor_voz = lambda forzar=False: MotorReunion([])
    app._generar_acta = lambda transcripcion: None
    try:
        with mock.patch.object(
            audio_sistema, "loopback_disponible", return_value=True
        ), mock.patch.object(
            audio_sistema,
            "MotorSistema",
            lambda motor, config=None: sistema,
        ):
            assert app._iniciar_reunion(fuente="sistema") is True
            assert app._reunion is not None and app._reunion.activo
            for _ in range(120):
                app.update()
                if "videollamada" in app.chat.get("1.0", "end"):
                    break
                time.sleep(0.02)
            contenido = app.chat.get("1.0", "end")
            assert "videollamada" in contenido and "Sistema" in contenido, contenido[-400:]
            assert "audio del sistema" in contenido, contenido[-400:]
            app._detener_modos()
            for _ in range(100):
                app.update()
                if app._reunion is None:
                    break
                time.sleep(0.02)
        return "audio del sistema en la ventana"
    finally:
        app._detener_modos()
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
