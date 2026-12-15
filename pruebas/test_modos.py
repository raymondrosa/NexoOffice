"""Pruebas de la activación natural del modo intérprete («habla con Nexo»).

Ejecutar:  python -m pruebas.test_modos
"""

from __future__ import annotations

import sys
import tempfile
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
from nexo.tools import cargar_todas  # noqa: E402

# IMPORTANTE: las pruebas nunca deben tocar la configuración real del usuario.
BASE = Path(tempfile.gettempdir()) / "nexo_pruebas" / "modos"
BASE.mkdir(parents=True, exist_ok=True)
config_mod.RUTA_CONFIG = BASE / "config_modos.json"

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


class MotorVozFalso:
    def __init__(self):
        self.hablados: list[tuple[str, object]] = []
        self.detenciones = 0

    @property
    def disponible(self) -> bool:
        return True

    def stt_disponible(self) -> bool:
        return True

    def escuchar(self, segundos_max=9.0, silencio_fin=1.3, idioma=None, cancelar=None):
        return ""

    def escuchar_idiomas(self, idiomas=None, segundos_max=9.0, silencio_fin=1.3,
                         umbral=None, cancelar=None):
        time.sleep(0.05)
        return "", ""

    def hablar(self, texto, al_terminar=None, voz=None):
        self.hablados.append((str(texto), voz))

    def esperar(self, timeout=30.0):
        return None

    def detener(self):
        self.detenciones += 1


def _config() -> Config:
    return Config(
        {
            "nombre_asistente": "NexoPrueba",
            "api_key": "sk-clave-ficticia",
            "voz_activa": True,
            "carpeta_trabajo": str(RAIZ / "logs"),
        }
    )


# ----------------------------------------------------------------------
@prueba("Solicitud de modo: se guarda, se toma una vez y se limpia")
def _ciclo_solicitud():
    modos.limpiar()
    assert modos.hay_solicitud() is False
    try:
        pedido = modos.solicitar_modo("interprete", idioma_a="es", idioma_b="en")
        assert pedido["tipo"] == "interprete" and pedido["idioma_a"] == "es"
        assert modos.hay_solicitud() is True
        assert modos.solicitud_pendiente()["tipo"] == "interprete"
        tomada = modos.tomar_solicitud()
        assert tomada["idioma_b"] == "en", tomada
        assert modos.tomar_solicitud() is None
        assert modos.hay_solicitud() is False
    finally:
        modos.limpiar()
    return "ok"


@prueba("El ejecutor registrado recibe la solicitud al instante")
def _ejecutor():
    recibidas: list[dict] = []
    modos.configurar_ejecutor(recibidas.append)
    try:
        modos.solicitar_modo("detener")
        assert recibidas and recibidas[-1]["tipo"] == "detener", recibidas
    finally:
        modos.configurar_ejecutor(None)
        modos.limpiar()
    return "ok"


@prueba("Herramienta interpretar_conversacion pide el modo y limita idiomas")
def _tool_interprete():
    modos.limpiar()
    respuesta = registry.ejecutar(
        "interpretar_conversacion", {"idioma_a": "de", "idioma_b": "fr"}
    )
    pedido = modos.tomar_solicitud()
    assert pedido is not None, "no dejó solicitud"
    assert pedido["tipo"] == "interprete", pedido
    assert pedido["idioma_a"] == "es" and pedido["idioma_b"] == "en", pedido
    assert "intérprete" in respuesta.lower(), respuesta
    return "alemán/francés -> es/en"


@prueba("Herramienta detener_modo_voz pide detener")
def _tool_detener():
    modos.limpiar()
    respuesta = registry.ejecutar("detener_modo_voz", {})
    pedido = modos.tomar_solicitud()
    assert pedido and pedido["tipo"] == "detener", pedido
    assert "detener" in respuesta.lower(), respuesta
    return "ok"


@prueba("Una petición natural arranca el intérprete al terminar el turno")
def _peticion_natural():
    from nexo.gui import VentanaNexo

    modos.limpiar()
    cfg = _config()
    app = VentanaNexo(config=cfg)
    app.withdraw()
    motor = MotorVozFalso()
    app.motor_voz = lambda forzar=False: motor
    try:
        with mock.patch("nexo.interprete.Traductor.precalentar", lambda self: None):
            # El «agente» usa la herramienta, como haría el modelo de verdad.
            registry.ejecutar("interpretar_conversacion", {"idioma_a": "es", "idioma_b": "en"})
            for _ in range(10):  # la interfaz procesa el aviso del ejecutor
                app.update()
                time.sleep(0.01)
            assert app._pedido_modo is not None, "no llegó el aviso a la interfaz"

            # Fin del turno: ahora sí se activa el modo.
            app._manejar("fin", None)
            assert app._interprete is not None, "no arrancó el intérprete"
            assert app._interprete.activo is True
            assert app._modo_voz_activo() is True
            assert app.barra_modo.winfo_children(), "no mostró la franja del modo"

            # Detener deja todo limpio.
            app._detener_modos()
            assert app._interprete is None
            assert app._modo_voz_activo() is False
        return "activado por diálogo"
    finally:
        modos.configurar_ejecutor(app._recibir_pedido_modo)
        app._detener_modos()
        modos.limpiar()
        app._cerrar()


@prueba("Una petición de detener cierra el modo activo")
def _peticion_detener():
    from nexo.gui import VentanaNexo

    modos.limpiar()
    cfg = _config()
    app = VentanaNexo(config=cfg)
    app.withdraw()
    app.motor_voz = lambda forzar=False: MotorVozFalso()
    try:
        with mock.patch("nexo.interprete.Traductor.precalentar", lambda self: None):
            app._activar_interprete("es", "en", guardar=False)
            assert app._interprete is not None
            registry.ejecutar("detener_modo_voz", {})
            app._aplicar_pedido_modo()
            assert app._interprete is None, "no se detuvo el modo"
            assert app._modo_voz_activo() is False
        return "detenido por diálogo"
    finally:
        app._detener_modos()
        modos.limpiar()
        app._cerrar()


def resumen() -> int:
    total = len(_resultados)
    bien = sum(1 for _, ok, _ in _resultados if ok)
    mal = total - bien
    print("\n" + "=" * 60)
    print(f"RESUMEN MODOS: {bien}/{total} correctas" + (f", {mal} fallidas" if mal else ""))
    for nombre, ok, detalle in _resultados:
        if not ok:
            print(f"  · FALLÓ {nombre}: {detalle[:250]}")
    print("=" * 60)
    return 0 if mal == 0 else 1


if __name__ == "__main__":
    sys.exit(resumen())
