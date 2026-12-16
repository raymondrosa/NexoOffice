"""Pruebas de la interfaz gráfica (construcción, disposición y ajustes).

Necesita un escritorio disponible: en Windows normal lo hay. Si no puede abrir
Tkinter, las pruebas se marcan como OMITIDAS en vez de fallar.

Ejecutar:  python -m pruebas.test_gui
"""

from __future__ import annotations

import sys
import tempfile
import time
import tkinter as tk
import traceback
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import nexo.config as config_mod  # noqa: E402
from nexo.config import Config  # noqa: E402

BASE = Path(tempfile.gettempdir()) / "nexo_pruebas" / "gui"
BASE.mkdir(parents=True, exist_ok=True)

CONFIG_TEMPORAL = BASE / "config_gui.json"
# Aísla las pruebas de la configuración real del usuario.
config_mod.RUTA_CONFIG = CONFIG_TEMPORAL

_resultados: list[tuple[str, bool, str]] = []
_omitidas: list[str] = []


def prueba(nombre: str):
    def decorador(fn):
        try:
            detalle = fn() or ""
            _resultados.append((nombre, True, str(detalle)))
            print(f"OK     {nombre}" + (f"  ({detalle})" if detalle else ""))
        except tk.TclError as exc:
            mensaje = str(exc).lower()
            if "display" in mensaje or "couldn't connect" in mensaje:
                _omitidas.append(nombre)
                print(f"OMITIDO {nombre}: sin entorno gráfico ({exc})")
            else:
                _resultados.append((nombre, False, str(exc)))
                print(f"FALLO  {nombre}: TclError: {exc}")
                traceback.print_exc()
        except Exception as exc:  # noqa: BLE001
            _resultados.append((nombre, False, str(exc)))
            print(f"FALLO  {nombre}: {type(exc).__name__}: {exc}")
            traceback.print_exc()
        return fn

    return decorador


def _config() -> Config:
    return Config(
        {
            "nombre_asistente": "NexoPrueba",
            "nombre_usuario": "Tester",
            "api_key": "sk-clave-ficticia",
            "carpeta_trabajo": str(BASE),
            "voz_activa": False,
            "voz_leer_respuestas": False,
            "confirmar_acciones": True,
        }
    )


@prueba("La ventana principal se construye sin errores")
def _construir_ventana():
    from nexo.gui import VentanaNexo

    app = VentanaNexo(config=_config())
    app.withdraw()
    app.update()
    try:
        assert app.chat.winfo_exists()
        assert app.entrada.winfo_exists()
        assert app.boton_enviar.winfo_exists()
        assert app.boton_mic.winfo_exists()
        assert "herramientas" in app.lbl_pie.cget("text")
        assert "NexoPrueba" in app.title(), app.title()
        assert "NexoOffice" in app.title(), app.title()
        tamano = f"{app.winfo_width()}x{app.winfo_height()}"
        return f"{tamano}, {app.lbl_pie.cget('text')[:40]}"
    finally:
        app._cerrar()


@prueba("La ventana principal cabe en la pantalla")
def _cabe_en_pantalla():
    from nexo.gui import VentanaNexo

    app = VentanaNexo(config=_config())
    app.withdraw()
    app.update_idletasks()
    try:
        assert app.winfo_width() <= app.winfo_screenwidth()
        assert app.winfo_height() <= app.winfo_screenheight()
        return f"{app.winfo_width()}x{app.winfo_height()} <= {app.winfo_screenwidth()}x{app.winfo_screenheight()}"
    finally:
        app._cerrar()


@prueba("El chat dibuja burbujas y admite imagen de fondo")
def _chat_burbujas():
    from nexo.gui import VentanaNexo

    app = VentanaNexo(config=_config())
    app.withdraw()
    try:
        app._agregar_usuario("hola mundo")
        app._agregar_asistente("respuesta de prueba")
        app.update()
        roles = [
            mensaje["rol"] for mensaje in app.chat._items if mensaje["rol"] != "sistema"
        ]
        assert roles == ["usuario", "asistente"], roles

        from PIL import Image

        ruta_fondo = CONFIG_TEMPORAL.parent / "fondo_prueba.png"
        Image.new("RGB", (300, 200), "#cfe9d8").save(ruta_fondo)
        app.chat.set_fondo(str(ruta_fondo))
        app.update()
        app.chat.update_idletasks()
        app.chat._pintar_fondo()  # no esperar el retardo de 150 ms en la prueba
        assert app.chat._imagen_fondo is not None, "no se cargó la imagen de fondo"

        app._limpiar_chat()
        roles = [mensaje["rol"] for mensaje in app.chat._items]
        assert roles == ["sistema"], roles
        return "burbujas y fondo ok"
    finally:
        app._cerrar()


@prueba("El chat muestra mensajes de usuario y de asistente")
def _mensajes():
    from nexo.gui import VentanaNexo

    app = VentanaNexo(config=_config())
    app.withdraw()
    try:
        app._agregar_usuario("hola mundo")
        app._agregar_asistente("respuesta de prueba")
        app.update()
        contenido = app.chat.get("1.0", "end")
        assert "hola mundo" in contenido, contenido
        assert "respuesta de prueba" in contenido
        assert "NexoPrueba" in contenido
        return f"{len(contenido.splitlines())} líneas"
    finally:
        app._cerrar()


@prueba("El panel de Ajustes se construye y cabe en la pantalla")
def _panel_ajustes():
    from nexo.gui import PanelAjustes, VentanaNexo

    app = VentanaNexo(config=_config())
    app.withdraw()
    try:
        panel = PanelAjustes(app)
        panel.update()

        ancho, alto = getattr(panel, "tamano_inicial", (panel.winfo_width(), panel.winfo_height()))
        assert alto <= app.winfo_screenheight(), (
            f"el panel mide {alto} de alto y la pantalla {app.winfo_screenheight()}"
        )
        assert ancho > 400, f"panel demasiado angosto: {ancho}"
        assert 380 < alto < 760, f"alto del panel fuera de rango razonable: {alto}"
        texto_botones = []
        def recorrer(widget):
            for hijo in widget.winfo_children():
                if isinstance(hijo, tk.Button):
                    texto_botones.append(hijo.cget("text"))
                recorrer(hijo)

        recorrer(panel)
        for esperado in ("Guardar", "Cancelar", "Probar conexión", "Probar voz"):
            assert esperado in texto_botones, f"falta el botón «{esperado}»: {texto_botones}"
        panel.destroy()
        return f"{ancho}x{alto}, botones completos"
    finally:
        app._cerrar()


@prueba("Guardar en Ajustes actualiza la configuración y sobrevive al JSON")
def _guardar_ajustes():
    from nexo.gui import PanelAjustes, VentanaNexo

    app = VentanaNexo(config=_config())
    app.withdraw()
    try:
        panel = PanelAjustes(app)
        panel.update_idletasks()
        panel.var_nombre.set("Asistente Renombrado")
        panel.var_modelo.set("modelo-prueba")
        panel.var_clave.set("sk-otra-clave")
        panel.var_confirmar.set(False)
        # El perfil ya no está en Ajustes: los agentes se eligen en la pestaña de la ventana.
        assert not hasattr(panel, "var_perfil"), "el perfil no debe estar en Ajustes"
        # El micrófono elegido se guarda (vacío = predeterminado de Windows).
        assert hasattr(panel, "var_mic"), "falta el selector de micrófono"
        assert panel._mic_opciones[0] == ("Predeterminado de Windows", ""), panel._mic_opciones
        assert len(panel._mic_opciones) <= 2, "el selector debe ser simple"
        panel.var_mic.set("Predeterminado de Windows")
        # Voces: etiquetas legibles que se guardan como id de voz.
        assert hasattr(panel, "var_voz_nombre"), "falta el selector de voz"
        assert hasattr(panel, "var_voz_ingles"), "falta la voz en inglés"
        panel.var_voz_nombre.set("Álvaro (M · España)")
        panel.var_voz_ingles.set("Ryan (M · Reino Unido)")
        # Idioma de voz: modo bilingüe o uno fijo.
        assert hasattr(panel, "var_idioma_voz"), "falta el idioma de voz"
        panel.var_idioma_voz.set("Inglés")
        # Los avisos sonoros de escucha también se guardan.
        assert hasattr(panel, "var_avisos"), "falta la opción de avisos sonoros"
        panel.var_avisos.set(False)
        # Visión y fondo del chat.
        assert hasattr(panel, "var_vision"), "falta el modelo de visión"
        panel.var_vision.set("google/gemini-2.5-flash")
        assert hasattr(panel, "var_fondo"), "falta el fondo del chat"
        panel.var_fondo.set("")
        assert hasattr(panel, "var_reunion_fuente"), "falta la fuente de audio de reunión"
        panel.var_reunion_fuente.set("Micrófono + audio del sistema")
        panel._guardar()
        assert panel.guardado, "el panel no marcó guardado"
        assert CONFIG_TEMPORAL.exists(), "no se escribió el archivo de configuración"
        recargada = Config.cargar()
        assert recargada.nombre_asistente == "Asistente Renombrado", recargada.nombre_asistente
        assert recargada.modelo == "modelo-prueba"
        assert recargada.api_key == "sk-otra-clave"
        assert recargada.confirmar_acciones is False
        assert recargada.get("mic_nombre") == "", recargada.get("mic_nombre")
        assert recargada.get("avisos_sonoros") is False, recargada.get("avisos_sonoros")
        assert recargada.get("modelo_vision") == "google/gemini-2.5-flash", recargada.get(
            "modelo_vision"
        )
        assert recargada.get("idioma_voz") == "en", recargada.get("idioma_voz")
        assert recargada.get("reunion_fuente") == "ambos", recargada.get("reunion_fuente")
        assert recargada.get("voz_nombre") == "es-ES-AlvaroNeural", recargada.get("voz_nombre")
        assert recargada.get("voz_ingles") == "en-GB-RyanNeural", recargada.get("voz_ingles")
        assert "Asistente Renombrado" in app.title(), app.title()
        assert "NexoOffice" in app.title(), app.title()

        # Con un auricular Bluetooth conectado, el selector ofrece solo 2 opciones
        # y guarda el valor estable "bluetooth".
        if panel._bt is not None:
            etiqueta_bt = f"Bluetooth ({panel._bt['nombre']})"
            assert etiqueta_bt in [etiqueta for etiqueta, _v in panel._mic_opciones]
            panel.var_mic.set(etiqueta_bt)
            panel._guardar()
            assert Config.cargar().get("mic_nombre") == "bluetooth"
        return "configuración aplicada en vivo"
    finally:
        app._cerrar()


@prueba("El confirmador de la interfaz espera respuesta y no se cuelga")
def _confirmador():
    import threading

    from nexo.gui import VentanaNexo

    app = VentanaNexo(config=_config())
    app.withdraw()
    try:
        # No se ejecuta el bucle de eventos: así no se abre el diálogo modal real.
        resultado = {}
        hilo = threading.Thread(
            target=lambda: resultado.update(
                v=app._pedir_confirmacion("escribir_archivo", "resumen")
            ),
            daemon=True,
        )
        hilo.start()

        tipo, datos = app.cola.get(timeout=5)
        assert tipo == "confirmar", tipo
        nombre, _resumen, evento, caja = datos
        assert nombre == "escribir_archivo"

        hilo.join(timeout=1.0)
        assert hilo.is_alive(), "el confirmador no bloqueó al hilo de trabajo"
        assert resultado == {}, "devolvió un valor antes de que el usuario respondiera"

        # El usuario responde "No": el hilo debe desbloquearse con False.
        caja["permitir"] = False
        evento.set()
        hilo.join(timeout=3)
        assert not hilo.is_alive(), "el hilo no se desbloqueó al responder"
        assert resultado.get("v") is False, resultado
        return "bloquea, espera y respeta la respuesta"
    finally:
        app._cerrar()


@prueba("Las herramientas registradas aparecen en el pie de la ventana")
def _pie():
    from nexo import registry
    from nexo.gui import VentanaNexo

    app = VentanaNexo(config=_config())
    app.withdraw()
    try:
        total = len(registry.todas())
        assert total >= 25, f"solo {total} herramientas"
        assert str(total) in app.lbl_pie.cget("text"), app.lbl_pie.cget("text")
        return f"{total} herramientas"
    finally:
        app._cerrar()


class MotorVozFalso:
    """Motor de voz de prueba: respuestas preparadas, sin micrófono ni audio."""

    def __init__(self, respuestas=("hola",)):
        self.respuestas = list(respuestas)
        self.hablados: list[str] = []
        self.detenciones = 0
        self.idiomas: list[object] = []

    @property
    def disponible(self) -> bool:
        return True

    def stt_disponible(self) -> bool:
        return True

    def escuchar(self, segundos_max=9.0, silencio_fin=1.3, idioma=None, cancelar=None):
        self.idiomas.append(idioma)
        if self.respuestas:
            return self.respuestas.pop(0)
        # Sin guion: simula una escucha real (espera) y respeta la cancelación.
        for _ in range(60):
            if cancelar is not None and cancelar.is_set():
                return ""
            time.sleep(0.01)
        return ""

    def hablar(self, texto, al_terminar=None):
        self.hablados.append(str(texto))
        if callable(al_terminar):
            al_terminar()

    def esperar(self, timeout=30.0):
        return None

    def detener(self):
        self.detenciones += 1


class AgenteFalso:
    """Imita a Agente: responde y emite los eventos que la interfaz espera."""

    def __init__(self, respuesta="respuesta de prueba", emitir=None):
        self.respuesta = respuesta
        self.emitir = emitir
        self.recibidos: list[str] = []
        self.tokens_pedidos: list[object] = []

    def responder(self, texto, on_delta=None, max_tokens=None):
        self.recibidos.append(texto)
        self.tokens_pedidos.append(max_tokens)
        if callable(self.emitir):
            self.emitir("texto", self.respuesta)
            self.emitir("fin", None)
        return self.respuesta


@prueba("Los modos de voz arrancan apagados y detenerlos es seguro")
def _modos_apagados():
    from nexo.gui import VentanaNexo

    app = VentanaNexo(config=_config())
    app.withdraw()
    try:
        assert app.boton_continuo.cget("text") == "Manos libres", app.boton_continuo.cget("text")
        assert app.boton_interprete.cget("text") == "Intérprete"
        assert app._modo_voz_activo() is False
        assert not app.barra_modo.winfo_children()
        app._detener_modos()  # no debe fallar sin nada activo
        assert app._modo_voz_activo() is False
        return "ok"
    finally:
        app._cerrar()


@prueba("Modo manos libres: escucha, responde y se cierra solo")
def _manos_libres():
    from nexo.gui import VentanaNexo

    cfg = _config()
    cfg.voz_activa = True
    cfg.manos_libres_silencios = 1
    app = VentanaNexo(config=cfg)
    app.withdraw()
    motor = MotorVozFalso(["hola Nexo"])
    agente = AgenteFalso("respuesta de prueba", emitir=app.emitir)
    app.motor_voz = lambda forzar=False: motor
    app.agente = agente
    try:
        app._alternar_continuo()
        assert app._modo_voz_activo() is True, "no arrancó el modo manos libres"
        assert app.boton_continuo.cget("text") == "Detener"
        assert str(app.boton_mic.cget("state")) == "disabled"
        assert app.barra_modo.winfo_children(), "no se mostró la franja del modo"

        fin = time.time() + 10
        while time.time() < fin and app._modo_voz_activo():
            app.update()
            time.sleep(0.02)
        for _ in range(80):
            app.update()
            if app._bucle_voz is None:
                break
            time.sleep(0.02)

        assert agente.recibidos == ["hola Nexo"], agente.recibidos
        # En manos libres no se recorta la respuesta a 400 tokens: si el modelo
        # crea un documento, el JSON de la herramienta necesita espacio.
        assert agente.tokens_pedidos == [None], agente.tokens_pedidos
        assert motor.hablados == ["respuesta de prueba"], motor.hablados
        assert "respuesta de prueba" in app.chat.get("1.0", "end")
        assert app.boton_continuo.cget("text") == "Manos libres"
        assert str(app.boton_mic.cget("state")) == "normal"
        assert not app.barra_modo.winfo_children(), "no limpió la franja del modo"
        return "ciclo completo"
    finally:
        app._detener_modos()
        app._cerrar()


@prueba("Manos libres: el botón Detener corta el modo")
def _detener_continuo():
    from nexo.gui import VentanaNexo

    cfg = _config()
    cfg.voz_activa = True
    cfg.manos_libres_silencios = 20
    app = VentanaNexo(config=cfg)
    app.withdraw()
    motor = MotorVozFalso([])  # nunca devuelve texto: escucha indefinidamente
    app.motor_voz = lambda forzar=False: motor
    app.agente = AgenteFalso()
    try:
        app._alternar_continuo()
        assert app._modo_voz_activo() is True
        app._detener_modos()
        for _ in range(100):
            app.update()
            if not app._modo_voz_activo() and app._bucle_voz is None:
                break
            time.sleep(0.02)
        assert app._bucle_voz is None
        assert app.boton_continuo.cget("text") == "Manos libres"
        assert str(app.boton_mic.cget("state")) == "normal"
        assert motor.detenciones >= 1, "no se detuvo el motor de voz"
        return "detenido a mano"
    finally:
        app._detener_modos()
        app._cerrar()


@prueba("Sin clave API los modos de voz no arrancan")
def _sin_clave_modos():
    from unittest import mock

    import nexo.gui as gui_mod

    cfg = _config()
    cfg.api_key = ""
    cfg.voz_activa = True
    app = gui_mod.VentanaNexo(config=cfg)
    app.withdraw()
    app.motor_voz = lambda forzar=False: MotorVozFalso()
    try:
        # Los avisos son modales: se silencian para que la prueba no se quede esperando.
        with mock.patch.object(gui_mod.messagebox, "showinfo"), mock.patch.object(
            gui_mod.messagebox, "showwarning"
        ):
            assert app._puede_usar_modo_voz() is False, "dejó arrancar sin clave"
        cfg.api_key = "sk-de-prueba"
        assert app._puede_usar_modo_voz() is True, "no dejó arrancar con clave"
        return "ok"
    finally:
        app._cerrar()


@prueba("_procesar_turno_voz dicta al agente y devuelve la respuesta")
def _procesar_turno():
    from nexo.gui import VentanaNexo

    cfg = _config()
    cfg.voz_activa = True
    app = VentanaNexo(config=cfg)
    app.withdraw()
    motor = MotorVozFalso([])
    app.motor_voz = lambda forzar=False: motor
    app.agente = AgenteFalso("te escuché", emitir=app.emitir)
    try:
        respuesta = app._procesar_turno_voz("hola desde el micrófono")
        # Ahora la respuesta se habla por frases dentro del procesador: el bucle
        # no recibe texto para volver a decirlo.
        assert respuesta == "", respuesta
        assert motor.hablados == ["te escuché"], motor.hablados
        for _ in range(20):  # deja que la interfaz procese los eventos encolados
            app.update()
            time.sleep(0.02)
        contenido = app.chat.get("1.0", "end")
        assert "hola desde el micrófono" in contenido, contenido[-300:]
        assert "te escuché" in contenido, contenido[-300:]
        return "ok"
    finally:
        app._cerrar()


@prueba("El menú desplegable muestra y oculta las opciones")
def _menu():
    from types import SimpleNamespace

    from nexo.gui import VentanaNexo

    app = VentanaNexo(config=_config())
    app.withdraw()
    try:
        assert app.panel_menu.winfo_manager() == "", "el menú debe empezar oculto"
        assert app.boton_menu.cget("text") == "☰ Menú"
        for nombre in ("boton_voz", "boton_continuo", "boton_interprete", "boton_reunion"):
            assert hasattr(app, nombre) and getattr(app, nombre).winfo_exists(), nombre
        app._alternar_menu()
        app.update()
        assert app.panel_menu.winfo_manager() == "place", app.panel_menu.winfo_manager()
        app._clic_fuera_menu(SimpleNamespace(widget=app.chat))
        app.update()
        assert app.panel_menu.winfo_manager() == "", "no se cerró al hacer clic fuera"
        app._alternar_menu()
        app.update()
        marcado = []
        app._ejecutar_opcion(lambda: marcado.append(True))
        assert marcado == [True] and app.panel_menu.winfo_manager() == ""
        assert app.agente.memoria_auto is True, "la app real debe activar la memoria automática"
        return "menú y memoria automática"
    finally:
        app._cerrar()


@prueba("Ajustes: fuente y tamaño del chat se aplican y se guardan")
def _fuente_chat():
    from tkinter import font as tkfont

    from nexo.gui import PanelAjustes, VentanaNexo

    app = VentanaNexo(config=_config())
    app.withdraw()
    try:
        panel = PanelAjustes(app)
        panel.update_idletasks()
        assert hasattr(panel, "var_fuente"), "falta el selector de fuente"
        assert hasattr(panel, "var_tamano"), "falta el selector de tamaño"
        panel.var_fuente.set("Georgia")
        panel.var_tamano.set("14")
        panel._guardar()
        assert app.config_obj.get("fuente_chat") == "Georgia", app.config_obj.get("fuente_chat")
        assert int(app.config_obj.get("tamano_fuente")) == 14
        assert app.chat._fuente == "Georgia", app.chat._fuente
        assert app.chat._tamanio == 14, app.chat._tamanio
        app._agregar_usuario("Prueba de fuente")
        etiqueta = app.chat._items[-1]["label"]
        fuente = tkfont.Font(font=etiqueta.cget("font")).actual()
        assert str(fuente["family"]).lower().startswith("georgia"), fuente
        assert abs(int(fuente["size"])) == 14, fuente
        return "Georgia 14"
    finally:
        app._cerrar()


def resumen() -> int:
    total = len(_resultados)
    bien = sum(1 for _, ok, _ in _resultados if ok)
    mal = total - bien
    print("\n" + "=" * 60)
    print(f"RESUMEN GUI: {bien}/{total} correctas" + (f", {mal} fallidas" if mal else ""))
    if _omitidas:
        print(f"Omitidas por falta de entorno gráfico: {len(_omitidas)}")
    for nombre, ok, detalle in _resultados:
        if not ok:
            print(f"  · FALLÓ {nombre}: {detalle[:250]}")
    print("=" * 60)
    return 0 if mal == 0 else 1


if __name__ == "__main__":
    sys.exit(resumen())
