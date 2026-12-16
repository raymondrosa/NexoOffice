"""Ventana principal de Nexo: chat, voz, ajustes y confirmaciones.

Toda la interfaz vive en el hilo principal de Tkinter. El agente trabaja en un hilo
aparte y se comunica mediante una cola de eventos; las confirmaciones se piden a la
interfaz y el hilo de trabajo espera bloqueado hasta que el usuario responde.
"""

from __future__ import annotations

import datetime
import logging
import os
import queue
import threading
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, ttk

from . import modos, registry, rutas
from .agent import Agente
from .config import PROVEEDORES, RAIZ, RUTA_CONFIG, Config

log = logging.getLogger(__name__)

# ---------------------------------------------------------------- paleta clara
FONDO = "#efeae2"  # fondo del chat (estilo mensajería)
PANEL = "#ffffff"
PANEL_ALT = "#f0f2f5"
BORDE = "#d1d7db"
TEXTO = "#111b21"
TEXTO_SUAVE = "#3b4a54"
TENUE = "#667781"
ACENTO = "#128c7e"
ACENTO_SUAVE = "#075e54"
USUARIO = "#075e54"
AVISO = "#b7791f"
ERROR = "#c0392b"
BURBUJA_USUARIO = "#d9fdd3"
BURBUJA_ASISTENTE = "#ffffff"
FUENTE = "Segoe UI"
MONO = "Consolas"
FUENTES_CHAT = (
    "Segoe UI",
    "Calibri",
    "Arial",
    "Verdana",
    "Tahoma",
    "Georgia",
    "Trebuchet MS",
    "Consolas",
)
TAMANOS_CHAT = ("9", "10", "11", "12", "13", "14", "16", "18", "20")
FUENTES_REUNION = (
    ("Micrófono (solo tu micrófono)", "microfono"),
    ("Audio del sistema (lo que suena en la PC)", "sistema"),
    ("Micrófono + audio del sistema", "ambos"),
)

from .voces import (  # noqa: E402  (catálogo de voces neuronales)
    VOZ_ES_DEFECTO,
    etiqueta_de,
    etiquetas,
    id_desde_etiqueta,
)


def _hora() -> str:
    return datetime.datetime.now().strftime("%H:%M")


def configurar_estilos(raiz) -> None:
    """Tema claro coherente para los widgets ttk (combos, barras, deslizadores)."""
    estilo = ttk.Style(raiz)
    try:
        estilo.theme_use("clam")
    except tk.TclError:
        pass
    estilo.configure(
        "Nexo.TCombobox",
        fieldbackground=PANEL_ALT,
        background=PANEL_ALT,
        foreground=TEXTO,
        arrowcolor=TEXTO,
        bordercolor=BORDE,
        lightcolor=PANEL_ALT,
        darkcolor=PANEL_ALT,
        selectbackground=PANEL_ALT,
        selectforeground=TEXTO,
        padding=4,
    )
    estilo.map(
        "Nexo.TCombobox",
        fieldbackground=[("readonly", PANEL_ALT)],
        foreground=[("readonly", TEXTO)],
        arrowcolor=[("active", ACENTO_SUAVE)],
    )
    estilo.configure(
        "Nexo.Vertical.TScrollbar",
        background=PANEL_ALT,
        troughcolor=FONDO,
        bordercolor=FONDO,
        arrowcolor=TENUE,
        darkcolor=PANEL_ALT,
        lightcolor=PANEL_ALT,
    )
    estilo.map("Nexo.Vertical.TScrollbar", background=[("active", BORDE)])
    estilo.configure(
        "Nexo.Horizontal.TScale",
        background=FONDO,
        troughcolor=BORDE,
        bordercolor=FONDO,
        lightcolor=ACENTO,
        darkcolor=ACENTO,
    )
    estilo.map("Nexo.Horizontal.TScale", background=[("active", FONDO)])
    estilo.configure(
        "Nexo.Treeview",
        background=PANEL_ALT,
        fieldbackground=PANEL_ALT,
        foreground=TEXTO,
        bordercolor=BORDE,
        rowheight=24,
    )
    estilo.configure(
        "Nexo.Treeview.Heading", background=PANEL, foreground=TENUE, relief="flat", padding=4
    )
    estilo.map(
        "Nexo.Treeview",
        background=[("selected", ACENTO)],
        foreground=[("selected", "#ffffff")],
    )


# ================================================================ ajustes
class _DialogoConCola:
    """Permite que un hilo de trabajo actualice widgets de un Toplevel sin riesgos.

    Tkinter no admite tocar widgets desde otro hilo; el hilo solo encola funciones y
    el hilo principal las ejecuta en su bucle de eventos.
    """

    def _iniciar_cola(self) -> None:
        self._cola_dialogo: queue.Queue = queue.Queue()
        try:
            self.after(120, self._procesar_cola_dialogo)
        except tk.TclError:
            pass

    def _procesar_cola_dialogo(self) -> None:
        try:
            while True:
                tarea = self._cola_dialogo.get_nowait()
                try:
                    tarea()
                except tk.TclError:
                    return  # la ventana se cerró
                except Exception:  # noqa: BLE001
                    log.exception("Error en una tarea de diálogo")
        except queue.Empty:
            pass
        try:
            if self.winfo_exists():
                self.after(120, self._procesar_cola_dialogo)
        except tk.TclError:
            pass

    def en_ui(self, funcion) -> None:
        """Encola `funcion` para que se ejecute en el hilo de la interfaz."""
        try:
            self._cola_dialogo.put(funcion)
        except AttributeError:  # la cola no se inició: ejecuta directo
            funcion()


class PanelAjustes(_DialogoConCola, tk.Toplevel):
    """Ventana modal de configuración."""

    def __init__(self, padre: "VentanaNexo"):
        super().__init__(padre)
        self.padre = padre
        self.config_obj: Config = padre.config_obj
        self.guardado = False
        self.title("Ajustes de Nexo")
        self.configure(bg=FONDO)
        self.resizable(False, False)
        self.transient(padre)
        self.grab_set()

        self.var_nombre = tk.StringVar(value=self.config_obj.nombre_asistente)
        self.var_usuario = tk.StringVar(value=self.config_obj.nombre_usuario)
        self.var_proveedor = tk.StringVar(
            value=PROVEEDORES.get(self.config_obj.proveedor, {}).get("etiqueta", "DeepSeek")
        )
        self.var_modelo = tk.StringVar(value=self.config_obj.modelo)
        self.var_base = tk.StringVar(value=self.config_obj.base_url)
        # Claves por proveedor: cambiar de proveedor no borra las demás.
        self.claves: dict[str, str] = dict(self.config_obj.get("claves") or {})
        self.var_clave = tk.StringVar(
            value=self.claves.get(self.config_obj.proveedor, "") or self.config_obj.api_key
        )
        self.var_carpeta = tk.StringVar(value=str(self.config_obj.get("carpeta_trabajo") or ""))
        self.var_temperatura = tk.DoubleVar(value=float(self.config_obj.temperatura))
        self.var_pasos = tk.IntVar(value=int(self.config_obj.max_pasos))
        self.var_confirmar = tk.BooleanVar(value=bool(self.config_obj.confirmar_acciones))
        self.var_memoria_auto = tk.BooleanVar(
            value=bool(self.config_obj.get("memoria_automatica", True))
        )
        self.var_voz = tk.BooleanVar(value=bool(self.config_obj.voz_activa))
        self.var_leer = tk.BooleanVar(value=bool(self.config_obj.voz_leer_respuestas))
        self.var_avisos = tk.BooleanVar(value=bool(self.config_obj.get("avisos_sonoros", True)))
        self.var_vision = tk.StringVar(value=str(self.config_obj.get("modelo_vision") or ""))
        self.var_fondo = tk.StringVar(value=str(self.config_obj.get("fondo_chat") or ""))
        self.var_fuente = tk.StringVar(value=str(self.config_obj.get("fuente_chat") or FUENTE))
        try:
            tamano_actual = int(self.config_obj.get("tamano_fuente") or 11)
        except (TypeError, ValueError):
            tamano_actual = 11
        self.var_tamano = tk.StringVar(value=str(tamano_actual))
        _fuente_reunion = str(self.config_obj.get("reunion_fuente") or "microfono")
        self.var_reunion_fuente = tk.StringVar(
            value=next(
                (etiqueta for etiqueta, valor in FUENTES_REUNION if valor == _fuente_reunion),
                FUENTES_REUNION[0][0],
            )
        )
        self.var_voz_nombre = tk.StringVar(
            value=etiqueta_de(
                self.config_obj.voz_nombre or VOZ_ES_DEFECTO, "es"
            )
        )
        voz_ingles_actual = str(self.config_obj.get("voz_ingles") or "").strip()
        self.var_voz_ingles = tk.StringVar(
            value=(
                etiqueta_de(voz_ingles_actual, "en")
                if voz_ingles_actual
                else "Automática (misma que la principal)"
            )
        )
        from .voz import microfono_bluetooth

        # Selector simple: predeterminado de Windows o el auricular Bluetooth.
        self._bt = microfono_bluetooth()
        self._mic_opciones = [("Predeterminado de Windows", "")]
        if self._bt is not None:
            self._mic_opciones.append(
                (f"Bluetooth ({self._bt['nombre']})", "bluetooth")
            )
        mic_actual = str(self.config_obj.get("mic_nombre") or "").strip().lower()
        if mic_actual == "bluetooth" or (
            self._bt is not None and mic_actual == self._bt["nombre"].lower()
        ):
            valor_actual = "bluetooth"
        else:
            valor_actual = ""
        self.var_mic = tk.StringVar(
            value=next(
                (etiqueta for etiqueta, valor in self._mic_opciones if valor == valor_actual),
                self._mic_opciones[0][0],
            )
        )
        self.var_velocidad = tk.IntVar(value=int(self.config_obj.voz_velocidad))
        self._idiomas_voz = [
            ("Detectar (español/inglés)", "auto"),
            ("Español", "es"),
            ("Inglés", "en"),
        ]
        idioma_voz_actual = str(self.config_obj.get("idioma_voz") or "auto")
        self.var_idioma_voz = tk.StringVar(
            value=next(
                (etiqueta for etiqueta, valor in self._idiomas_voz if valor == idioma_voz_actual),
                self._idiomas_voz[0][0],
            )
        )
        self.var_motor_busqueda = tk.StringVar(
            value=str(self.config_obj.get("motor_busqueda", "auto") or "auto")
        )
        self.var_clave_busqueda = tk.StringVar(
            value=str(self.config_obj.get("clave_busqueda", "") or "")
        )

        self._construir()
        self.update_idletasks()
        self._centrar(padre)
        self._iniciar_cola()

    # ------------------------------------------------------------
    def _etiqueta(self, padre, texto: str) -> tk.Label:
        return tk.Label(
            padre, text=texto, bg=FONDO, fg=TENUE, font=(FUENTE, 9), anchor="w"
        )

    def _escala(self, padre, variable, desde: float, hasta: float, decimales: int = 0) -> tk.Frame:
        """Deslizador oscuro con su valor numérico al lado."""
        marco = tk.Frame(padre, bg=FONDO)
        escala = ttk.Scale(
            marco,
            from_=desde,
            to=hasta,
            orient="horizontal",
            variable=variable,
            style="Nexo.Horizontal.TScale",
        )
        escala.pack(side="left", fill="x", expand=True)
        valor = tk.Label(marco, text="", bg=FONDO, fg=TENUE, font=(FUENTE, 8), width=5, anchor="e")
        valor.pack(side="left", padx=(8, 0))

        def _refrescar(*_args) -> None:
            try:
                numero = float(variable.get())
            except Exception:  # noqa: BLE001
                return
            valor.config(text=f"{numero:.{decimales}f}")

        try:
            variable.trace_add("write", _refrescar)
        except Exception:  # noqa: BLE001
            pass
        _refrescar()
        return marco

    def _entrada(self, padre, var, oculto: bool = False) -> tk.Entry:
        return tk.Entry(
            padre,
            textvariable=var,
            show="•" if oculto else "",
            bg=PANEL_ALT,
            fg=TEXTO,
            insertbackground=TEXTO,
            relief="flat",
            font=(FUENTE, 10),
            highlightthickness=1,
            highlightbackground=BORDE,
            highlightcolor=ACENTO,
        )

    def _construir(self) -> None:
        # Pie fijo (botones siempre visibles) + zona desplazable para los campos.
        pie = tk.Frame(self, bg=PANEL, padx=18, pady=12)
        pie.pack(fill="x", side="bottom")
        tk.Frame(self, bg=BORDE, height=1).pack(fill="x", side="bottom")

        zona = tk.Frame(self, bg=FONDO)
        zona.pack(fill="both", expand=True)
        lienzo = tk.Canvas(zona, bg=FONDO, highlightthickness=0, bd=0)
        barra = ttk.Scrollbar(
            zona, orient="vertical", command=lienzo.yview, style="Nexo.Vertical.TScrollbar"
        )
        lienzo.configure(yscrollcommand=barra.set)
        barra.pack(side="right", fill="y")
        lienzo.pack(side="left", fill="both", expand=True)

        cont = tk.Frame(lienzo, bg=FONDO, padx=22, pady=16)
        ventana_lienzo = lienzo.create_window((0, 0), window=cont, anchor="nw")

        def _ajustar_regiones(_evento=None) -> None:
            lienzo.configure(scrollregion=lienzo.bbox("all"))
            lienzo.itemconfigure(ventana_lienzo, width=lienzo.winfo_width())

        cont.bind("<Configure>", _ajustar_regiones)
        lienzo.bind("<Configure>", _ajustar_regiones)

        def _rueda(evento) -> None:
            paso = -1 if getattr(evento, "delta", 0) > 0 else 1
            lienzo.yview_scroll(paso * 3, "units")

        for objetivo in (self, lienzo, cont):
            objetivo.bind("<MouseWheel>", _rueda)

        tk.Label(
            cont,
            text="Ajustes del asistente",
            bg=FONDO,
            fg=TEXTO,
            font=(FUENTE, 14, "bold"),
            anchor="w",
        ).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 4))
        tk.Label(
            cont,
            text="Los cambios se guardan en config.json y se aplican al instante.",
            bg=FONDO,
            fg=TENUE,
            font=(FUENTE, 9),
            anchor="w",
        ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(0, 14))

        fila = 2
        self._etiqueta(cont, "Nombre del asistente").grid(row=fila, column=0, sticky="w", pady=4)
        self._entrada(cont, self.var_nombre).grid(row=fila, column=1, columnspan=2, sticky="we", pady=4)

        fila += 1
        self._etiqueta(cont, "Tu nombre").grid(row=fila, column=0, sticky="w", pady=4)
        self._entrada(cont, self.var_usuario).grid(row=fila, column=1, columnspan=2, sticky="we", pady=4)

        fila += 1
        self._etiqueta(cont, "Modelo de visión (opcional)").grid(
            row=fila, column=0, sticky="w", pady=4
        )
        self._entrada(cont, self.var_vision).grid(
            row=fila, column=1, columnspan=2, sticky="we", pady=4
        )
        fila += 1
        tk.Label(
            cont,
            text="Para describir imágenes: p. ej. google/gemini-2.5-flash (si lo dejas vacío, se usa el modelo principal).",
            bg=FONDO,
            fg=TENUE,
            font=(FUENTE, 8),
            anchor="w",
            justify="left",
            wraplength=520,
        ).grid(row=fila, column=1, columnspan=2, sticky="we")

        fila += 1
        self._etiqueta(cont, "Fondo del chat").grid(row=fila, column=0, sticky="w", pady=4)
        marco_fondo = tk.Frame(cont, bg=FONDO)
        marco_fondo.grid(row=fila, column=1, columnspan=2, sticky="we", pady=4)
        self._entrada(marco_fondo, self.var_fondo).pack(side="left", fill="x", expand=True)
        self.padre._boton(marco_fondo, "Elegir…", self._elegir_fondo, ancho=9).pack(
            side="left", padx=(6, 0)
        )
        self.padre._boton(marco_fondo, "Quitar", self._quitar_fondo, ancho=7).pack(
            side="left", padx=(6, 0)
        )

        fila += 1
        self._etiqueta(cont, "Fuente del chat").grid(row=fila, column=0, sticky="w", pady=4)
        ttk.Combobox(
            cont,
            textvariable=self.var_fuente,
            values=list(FUENTES_CHAT),
            state="readonly",
            font=(FUENTE, 10),
            width=24,
            style="Nexo.TCombobox",
        ).grid(row=fila, column=1, columnspan=2, sticky="w", pady=4)

        fila += 1
        self._etiqueta(cont, "Tamaño de letra").grid(row=fila, column=0, sticky="w", pady=4)
        ttk.Combobox(
            cont,
            textvariable=self.var_tamano,
            values=list(TAMANOS_CHAT),
            state="readonly",
            font=(FUENTE, 10),
            width=6,
            style="Nexo.TCombobox",
        ).grid(row=fila, column=1, sticky="w", pady=4)

        fila += 1
        self._etiqueta(cont, "Proveedor de IA").grid(row=fila, column=0, sticky="w", pady=(14, 4))
        combo = ttk.Combobox(
            cont,
            textvariable=self.var_proveedor,
            values=[p["etiqueta"] for p in PROVEEDORES.values()],
            state="readonly",
            font=(FUENTE, 10),
            width=34,
            style="Nexo.TCombobox",
        )
        combo.grid(row=fila, column=1, columnspan=2, sticky="we", pady=(14, 4))
        combo.bind("<<ComboboxSelected>>", self._cambiarpoveedor)

        fila += 1
        self._etiqueta(cont, "Clave API").grid(row=fila, column=0, sticky="w", pady=4)
        self._entrada(cont, self.var_clave, oculto=True).grid(
            row=fila, column=1, sticky="we", pady=4
        )
        tk.Button(
            cont,
            text="¿Cómo obtengo una?",
            command=self._abrir_claves,
            bg=PANEL,
            fg=ACENTO_SUAVE,
            activebackground=PANEL_ALT,
            activeforeground=TEXTO,
            relief="flat",
            font=(FUENTE, 8),
            cursor="hand2",
            bd=0,
        ).grid(row=fila, column=2, sticky="e", padx=(8, 0))

        fila += 1
        self._etiqueta(cont, "Modelo").grid(row=fila, column=0, sticky="w", pady=4)
        self._entrada(cont, self.var_modelo).grid(row=fila, column=1, sticky="we", pady=4)
        tk.Button(
            cont,
            text="Modelos gratis",
            command=self._abrir_catalogo,
            bg=PANEL_ALT,
            fg=ACENTO_SUAVE,
            activebackground=BORDE,
            activeforeground=TEXTO,
            relief="flat",
            font=(FUENTE, 8, "bold"),
            cursor="hand2",
            bd=0,
            padx=8,
        ).grid(row=fila, column=2, sticky="e", padx=(8, 0))

        fila += 1
        self._etiqueta(cont, "URL del servicio").grid(row=fila, column=0, sticky="w", pady=4)
        self._entrada(cont, self.var_base).grid(row=fila, column=1, columnspan=2, sticky="we", pady=4)

        fila += 1
        self._etiqueta(cont, "Carpeta de trabajo").grid(row=fila, column=0, sticky="w", pady=4)
        self._entrada(cont, self.var_carpeta).grid(row=fila, column=1, sticky="we", pady=4)
        tk.Button(
            cont,
            text="Elegir…",
            command=self._elegir_carpeta,
            bg=PANEL,
            fg=TEXTO,
            activebackground=PANEL_ALT,
            relief="flat",
            font=(FUENTE, 9),
            cursor="hand2",
            bd=0,
            padx=8,
        ).grid(row=fila, column=2, sticky="e", padx=(8, 0))

        # --- separador: voz
        fila += 1
        tk.Frame(cont, bg=BORDE, height=1).grid(
            row=fila, column=0, columnspan=3, sticky="we", pady=12
        )

        fila += 1
        tk.Label(
            cont, text="Voz", bg=FONDO, fg=ACENTO_SUAVE, font=(FUENTE, 10, "bold"), anchor="w"
        ).grid(row=fila, column=0, columnspan=3, sticky="w", pady=(0, 6))

        fila += 1
        tk.Checkbutton(
            cont,
            text="Activar voz (hablar y escuchar)",
            variable=self.var_voz,
            bg=FONDO,
            fg=TEXTO,
            selectcolor=PANEL_ALT,
            activebackground=FONDO,
            activeforeground=TEXTO,
            font=(FUENTE, 10),
            anchor="w",
            highlightthickness=0,
        ).grid(row=fila, column=0, columnspan=2, sticky="w", pady=2)

        fila += 1
        tk.Checkbutton(
            cont,
            text="Leer en voz alta las respuestas",
            variable=self.var_leer,
            bg=FONDO,
            fg=TEXTO,
            selectcolor=PANEL_ALT,
            activebackground=FONDO,
            activeforeground=TEXTO,
            font=(FUENTE, 10),
            anchor="w",
            highlightthickness=0,
        ).grid(row=fila, column=0, columnspan=2, sticky="w", pady=2)

        fila += 1
        tk.Checkbutton(
            cont,
            text="Avisos sonoros al escuchar (pitido al empezar y al captar tu voz)",
            variable=self.var_avisos,
            bg=FONDO,
            fg=TEXTO,
            selectcolor=PANEL_ALT,
            activebackground=FONDO,
            activeforeground=TEXTO,
            font=(FUENTE, 10),
            anchor="w",
            highlightthickness=0,
        ).grid(row=fila, column=0, columnspan=3, sticky="w", pady=2)

        fila += 1
        self._etiqueta(cont, "Voz").grid(row=fila, column=0, sticky="w", pady=4)
        ttk.Combobox(
            cont,
            textvariable=self.var_voz_nombre,
            values=etiquetas("es"),
            state="readonly",
            font=(FUENTE, 10),
            width=34,
            style="Nexo.TCombobox",
        ).grid(row=fila, column=1, columnspan=2, sticky="we", pady=4)
        fila += 1
        tk.Label(
            cont,
            text="Voces masculinas y femeninas de locución (M = masculino, F = femenino). "
            "Pulsa «Probar voz» para escucharla.",
            bg=FONDO,
            fg=TEXTO_SUAVE,
            font=(FUENTE, 8),
            anchor="w",
            justify="left",
            wraplength=520,
        ).grid(row=fila, column=1, columnspan=2, sticky="we")

        fila += 1
        self._etiqueta(cont, "Voz en inglés").grid(row=fila, column=0, sticky="w", pady=4)
        ttk.Combobox(
            cont,
            textvariable=self.var_voz_ingles,
            values=["Automática (misma que la principal)", *etiquetas("en")],
            state="readonly",
            font=(FUENTE, 10),
            width=34,
            style="Nexo.TCombobox",
        ).grid(row=fila, column=1, columnspan=2, sticky="we", pady=4)

        fila += 1
        self._etiqueta(cont, "Micrófono").grid(row=fila, column=0, sticky="w", pady=4)
        ttk.Combobox(
            cont,
            textvariable=self.var_mic,
            values=[etiqueta for etiqueta, _valor in self._mic_opciones],
            state="readonly",
            font=(FUENTE, 10),
            width=34,
            style="Nexo.TCombobox",
        ).grid(row=fila, column=1, columnspan=2, sticky="we", pady=4)
        fila += 1
        hint_mic = (
            "«Bluetooth» usa tu auricular; «Predeterminado» usa el micrófono de Windows."
            if self._bt is not None
            else "Conecta tu auricular Bluetooth en Windows y vuelve a abrir Ajustes para elegirlo."
        )
        tk.Label(
            cont,
            text=hint_mic,
            bg=FONDO,
            fg=TEXTO_SUAVE,
            font=(FUENTE, 8),
            anchor="w",
            justify="left",
            wraplength=520,
        ).grid(row=fila, column=1, columnspan=2, sticky="we")

        fila += 1
        self._etiqueta(cont, "Idioma de voz").grid(row=fila, column=0, sticky="w", pady=4)
        ttk.Combobox(
            cont,
            textvariable=self.var_idioma_voz,
            values=[etiqueta for etiqueta, _valor in self._idiomas_voz],
            state="readonly",
            font=(FUENTE, 10),
            width=34,
            style="Nexo.TCombobox",
        ).grid(row=fila, column=1, columnspan=2, sticky="we", pady=4)
        fila += 1
        tk.Label(
            cont,
            text="«Detectar» reconoce español e inglés a la vez (recomendado si hablas inglés).",
            bg=FONDO,
            fg=TEXTO_SUAVE,
            font=(FUENTE, 8),
            anchor="w",
            justify="left",
            wraplength=520,
        ).grid(row=fila, column=1, columnspan=2, sticky="we")

        fila += 1
        self._etiqueta(cont, "Reunión: escuchar").grid(row=fila, column=0, sticky="w", pady=4)
        ttk.Combobox(
            cont,
            textvariable=self.var_reunion_fuente,
            values=[etiqueta for etiqueta, _valor in FUENTES_REUNION],
            state="readonly",
            font=(FUENTE, 10),
            width=34,
            style="Nexo.TCombobox",
        ).grid(row=fila, column=1, columnspan=2, sticky="we", pady=4)
        fila += 1
        tk.Label(
            cont,
            text=(
                "Para videollamadas elige «Audio del sistema» o «Micrófono + audio del "
                "sistema»: así se transcribe lo que sale por los altavoces aunque tu "
                "micrófono esté silenciado. El botón «Reunión» te deja cambiarlo al empezar."
            ),
            bg=FONDO,
            fg=TEXTO_SUAVE,
            font=(FUENTE, 8),
            anchor="w",
            justify="left",
            wraplength=520,
        ).grid(row=fila, column=1, columnspan=2, sticky="we")

        fila += 1
        self._etiqueta(cont, "Velocidad").grid(row=fila, column=0, sticky="w", pady=4)
        self._escala(cont, self.var_velocidad, 120, 260).grid(
            row=fila, column=1, columnspan=2, sticky="we", pady=4
        )

        # --- separador: comportamiento
        fila += 1
        tk.Frame(cont, bg=BORDE, height=1).grid(
            row=fila, column=0, columnspan=3, sticky="we", pady=12
        )

        fila += 1
        tk.Label(
            cont,
            text="Comportamiento",
            bg=FONDO,
            fg=ACENTO_SUAVE,
            font=(FUENTE, 10, "bold"),
            anchor="w",
        ).grid(row=fila, column=0, columnspan=3, sticky="w", pady=(0, 6))

        fila += 1
        tk.Checkbutton(
            cont,
            text="Pedir confirmación antes de acciones peligrosas (recomendado)",
            variable=self.var_confirmar,
            bg=FONDO,
            fg=TEXTO,
            selectcolor=PANEL_ALT,
            activebackground=FONDO,
            activeforeground=TEXTO,
            font=(FUENTE, 10),
            anchor="w",
            highlightthickness=0,
        ).grid(row=fila, column=0, columnspan=3, sticky="w", pady=2)

        fila += 1
        tk.Checkbutton(
            cont,
            text="Memoria automática: guardar datos duraderos de cada asistente",
            variable=self.var_memoria_auto,
            bg=FONDO,
            fg=TEXTO,
            selectcolor=PANEL_ALT,
            activebackground=FONDO,
            activeforeground=TEXTO,
            font=(FUENTE, 10),
            anchor="w",
            highlightthickness=0,
        ).grid(row=fila, column=0, columnspan=3, sticky="w", pady=2)

        fila += 1
        self._etiqueta(cont, "Pasos máximos por pedido").grid(row=fila, column=0, sticky="w", pady=4)
        tk.Spinbox(
            cont,
            from_=3,
            to=60,
            textvariable=self.var_pasos,
            bg=PANEL_ALT,
            fg=TEXTO,
            relief="flat",
            font=(FUENTE, 10),
            width=6,
            buttonbackground=PANEL_ALT,
            highlightthickness=1,
            highlightbackground=BORDE,
        ).grid(row=fila, column=1, sticky="w", pady=4)

        fila += 1
        self._etiqueta(cont, "Creatividad (0 = precisa)").grid(row=fila, column=0, sticky="w", pady=4)
        self._escala(cont, self.var_temperatura, 0.0, 1.0, decimales=2).grid(
            row=fila, column=1, columnspan=2, sticky="we", pady=4
        )

        # --- separador: búsqueda web
        fila += 1
        tk.Frame(cont, bg=BORDE, height=1).grid(
            row=fila, column=0, columnspan=3, sticky="we", pady=12
        )

        fila += 1
        tk.Label(
            cont,
            text="Búsqueda web (opcional)",
            bg=FONDO,
            fg=ACENTO_SUAVE,
            font=(FUENTE, 10, "bold"),
            anchor="w",
        ).grid(row=fila, column=0, columnspan=3, sticky="w", pady=(0, 6))

        fila += 1
        tk.Label(
            cont,
            text=(
                "Sin clave, la búsqueda usa Wikipedia como respaldo. Con una clave gratuita "
                "de Tavily o Brave funciona como la de un navegador."
            ),
            bg=FONDO,
            fg="#6f7891",
            font=(FUENTE, 8),
            anchor="w",
            justify="left",
            wraplength=430,
        ).grid(row=fila, column=0, columnspan=3, sticky="w", pady=(0, 6))

        fila += 1
        self._etiqueta(cont, "Motor").grid(row=fila, column=0, sticky="w", pady=4)
        ttk.Combobox(
            cont,
            textvariable=self.var_motor_busqueda,
            values=["auto", "gratis", "tavily", "brave"],
            state="readonly",
            font=(FUENTE, 10),
            width=34,
            style="Nexo.TCombobox",
        ).grid(row=fila, column=1, columnspan=2, sticky="we", pady=4)

        fila += 1
        self._etiqueta(cont, "Clave de búsqueda").grid(row=fila, column=0, sticky="w", pady=4)
        self._entrada(cont, self.var_clave_busqueda, oculto=True).grid(
            row=fila, column=1, columnspan=2, sticky="we", pady=4
        )

        # --- acciones (van en el pie fijo, siempre visibles)
        self.lbl_prueba = tk.Label(
            pie, text="", bg=PANEL, fg=TENUE, font=(FUENTE, 9), anchor="w", wraplength=430
        )
        self.lbl_prueba.pack(fill="x", pady=(0, 8))

        acciones = tk.Frame(pie, bg=PANEL)
        acciones.pack(fill="x")

        for texto, comando, color in (
            ("Probar conexión", self._probar_conexion, PANEL_ALT),
            ("Probar voz", self._probar_voz, PANEL_ALT),
            ("Cancelar", self.destroy, PANEL_ALT),
            ("Guardar", self._guardar, ACENTO),
        ):
            tk.Button(
                acciones,
                text=texto,
                command=comando,
                bg=color,
                fg="#ffffff" if color == ACENTO else TEXTO,
                activebackground=ACENTO_SUAVE if color == ACENTO else BORDE,
                activeforeground=FONDO if color == ACENTO else TEXTO,
                relief="flat",
                font=(FUENTE, 9, "bold"),
                cursor="hand2",
                bd=0,
                padx=12,
                pady=6,
            ).pack(side="right", padx=(6, 0))
        tk.Label(
            acciones, text=str(RUTA_CONFIG), bg=PANEL, fg="#4b5266", font=(FUENTE, 7)
        ).pack(side="left")

        cont.columnconfigure(1, weight=1)
        self.bind("<Escape>", lambda _e: self.destroy())

    # ------------------------------------------------------------
    def _centrar(self, padre) -> None:
        """Tamaño fijo que siempre cabe en pantalla, centrado sobre la ventana principal."""
        try:
            pantalla_ancho = self.winfo_screenwidth()
            pantalla_alto = self.winfo_screenheight()
            ancho = max(560, min(820, pantalla_ancho - 80))
            alto = max(420, min(700, pantalla_alto - 100))
        except Exception:  # noqa: BLE001
            ancho, alto = 800, 660
        self.tamano_inicial = (int(ancho), int(alto))  # verificable en las pruebas
        self.geometry(f"{int(ancho)}x{int(alto)}")
        self.update_idletasks()
        x = padre.winfo_rootx() + max(0, (padre.winfo_width() - ancho) // 2)
        y = max(8, padre.winfo_rooty() + max(0, (padre.winfo_height() - alto) // 4))
        self.geometry(f"+{int(x)}+{int(y)}")

    def _cambiarpoveedor(self, _evento=None) -> None:
        etiqueta = self.var_proveedor.get()
        anterior = str(self.config_obj.proveedor or "")
        for clave, datos in PROVEEDORES.items():
            if datos["etiqueta"] == etiqueta:
                if anterior and anterior != clave:
                    # Guarda la clave del proveedor que se abandona...
                    actual = self.var_clave.get().strip()
                    if actual:
                        self.claves[anterior] = actual
                self.config_obj.proveedor = clave
                if datos["base_url"]:
                    self.var_base.set(datos["base_url"])
                if datos["modelo"]:
                    self.var_modelo.set(datos["modelo"])
                # ...y restaura la del nuevo, si ya la tenía guardada.
                self.var_clave.set(self.claves.get(clave, ""))
                self.lbl_prueba.config(
                    text=(
                        f"Proveedor: {datos['etiqueta']}."
                        if self.claves.get(clave)
                        else f"Proveedor: {datos['etiqueta']}. Falta pegar su clave API."
                    ),
                    fg=TENUE if self.claves.get(clave) else AVISO,
                )
                break

    def _abrir_claves(self) -> None:
        proveedor = self.config_obj.proveedor
        datos = PROVEEDORES.get(proveedor, {})
        url = datos.get("clave_url")
        if url:
            webbrowser.open(url)
        else:
            messagebox.showinfo(
                "Clave API",
                "Tu proveedor te dará una clave API en su panel de desarrollador.\n"
                "Pégala en el campo «Clave API».",
                parent=self,
            )

    def _abrir_catalogo(self) -> None:
        """Muestra el catálogo de OpenRouter y permite elegir un modelo."""
        if self.config_obj.proveedor != "openrouter":
            cambiar = messagebox.askyesno(
                "OpenRouter",
                "El catálogo de modelos gratuitos pertenece a OpenRouter.\n\n"
                "¿Cambiar ahora a ese proveedor?\n"
                "(necesitarás una clave gratuita de openrouter.ai/keys)",
                parent=self,
            )
            if not cambiar:
                return
            self.var_proveedor.set(PROVEEDORES["openrouter"]["etiqueta"])
            self._cambiarpoveedor()
        CatalogoModelos(self)

    def _elegir_carpeta(self) -> None:
        carpeta = filedialog.askdirectory(parent=self, title="Elige la carpeta de trabajo")
        if carpeta:
            self.var_carpeta.set(os.path.normpath(carpeta))

    def _elegir_fondo(self) -> None:
        """Elige una imagen de fondo para el chat."""
        ruta = filedialog.askopenfilename(
            parent=self,
            title="Elige una imagen de fondo",
            filetypes=[("Imágenes", "*.png *.jpg *.jpeg *.bmp *.webp"), ("Todos", "*.*")],
        )
        if ruta:
            self.var_fondo.set(os.path.normpath(ruta))

    def _quitar_fondo(self) -> None:
        self.var_fondo.set("")

    def _probar_conexion(self) -> None:
        desde_ui = {
            "base_url": self.var_base.get().strip(),
            "modelo": self.var_modelo.get().strip(),
            "api_key": self.var_clave.get().strip(),
        }
        self.lbl_prueba.config(text="Probando conexión…", fg=AVISO)

        def tarea():
            from .llm import ClienteLLM

            prueba = Config(self.config_obj.como_dict() | desde_ui)
            ok, mensaje = ClienteLLM(prueba).probar_conexion()
            self.en_ui(
                lambda: self.lbl_prueba.config(text=mensaje, fg=USUARIO if ok else ERROR)
            )

        if not desde_ui["api_key"]:
            self.lbl_prueba.config(text="Escribe primero la clave API.", fg=ERROR)
            return
        threading.Thread(target=tarea, daemon=True).start()

    def _probar_voz(self) -> None:
        motor = self.padre.motor_voz(forzar=True)
        if motor is None:
            self.lbl_prueba.config(text="El módulo de voz no está disponible.", fg=ERROR)
            return
        self.lbl_prueba.config(text="Hablando…", fg=AVISO)
        self.update_idletasks()
        try:
            ok = motor.probar_tts("Hola, soy tu asistente. La voz funciona correctamente.")
        except Exception as exc:  # noqa: BLE001
            self.lbl_prueba.config(text=f"Fallo de voz: {exc}", fg=ERROR)
            return
        self.lbl_prueba.config(
            text="La voz funciona." if ok else "No se pudo reproducir audio.",
            fg=USUARIO if ok else ERROR,
        )

    def _guardar(self) -> None:
        cfg = self.config_obj
        cfg.nombre_asistente = self.var_nombre.get().strip() or "Nexo"
        cfg.nombre_usuario = self.var_usuario.get().strip()
        cfg.modelo = self.var_modelo.get().strip() or cfg.modelo
        cfg.base_url = self.var_base.get().strip() or cfg.base_url
        cfg.api_key = self.var_clave.get().strip()
        cfg.carpeta_trabajo = self.var_carpeta.get().strip()
        cfg.temperatura = round(float(self.var_temperatura.get()), 2)
        cfg.max_pasos = max(3, min(int(self.var_pasos.get()), 60))
        cfg.confirmar_acciones = bool(self.var_confirmar.get())
        cfg.memoria_automatica = bool(self.var_memoria_auto.get())
        cfg.voz_activa = bool(self.var_voz.get())
        cfg.voz_leer_respuestas = bool(self.var_leer.get())
        cfg.avisos_sonoros = bool(self.var_avisos.get())
        cfg.reunion_fuente = next(
            (
                valor
                for etiqueta, valor in FUENTES_REUNION
                if etiqueta == self.var_reunion_fuente.get().strip()
            ),
            "microfono",
        )
        cfg.voz_nombre = (
            id_desde_etiqueta(self.var_voz_nombre.get(), "es") or cfg.voz_nombre
        )
        etiqueta_ingles = self.var_voz_ingles.get().strip()
        cfg.voz_ingles = (
            ""
            if etiqueta_ingles.startswith("Automática")
            else id_desde_etiqueta(etiqueta_ingles, "en")
        )
        etiqueta_mic = self.var_mic.get().strip()
        cfg.mic_nombre = next(
            (valor for etiqueta, valor in self._mic_opciones if etiqueta == etiqueta_mic),
            "",
        )
        etiqueta_idioma = self.var_idioma_voz.get().strip()
        cfg.idioma_voz = next(
            (valor for etiqueta, valor in self._idiomas_voz if etiqueta == etiqueta_idioma),
            "auto",
        )
        cfg.voz_velocidad = int(self.var_velocidad.get())
        cfg.motor_busqueda = self.var_motor_busqueda.get().strip() or "auto"
        cfg.clave_busqueda = self.var_clave_busqueda.get().strip()
        cfg.modelo_vision = self.var_vision.get().strip()
        cfg.fondo_chat = self.var_fondo.get().strip()
        cfg.fuente_chat = self.var_fuente.get().strip() or FUENTE
        try:
            cfg.tamano_fuente = max(8, min(int(self.var_tamano.get()), 28))
        except (TypeError, ValueError):
            cfg.tamano_fuente = 11

        # Recuerda la clave de este proveedor sin borrar las de los demás.
        cfg.recordar_clave(cfg.proveedor, cfg.api_key)

        # Coherencia proveedor <-> URL: evita configuraciones que nunca funcionarán.
        datos_proveedor = PROVEEDORES.get(cfg.proveedor, {})
        esperada = str(datos_proveedor.get("base_url") or "").rstrip("/")
        actual = str(cfg.base_url or "").rstrip("/")
        if esperada and actual != esperada:
            seguir = messagebox.askyesno(
                "Revisar configuración",
                "Elegiste el proveedor «{}», pero la URL del servicio es:\n{}\n\n"
                "Lo habitual para ese proveedor es:\n{}\n\n"
                "¿Guardar así de todos modos? (elige No para corregirlo)".format(
                    datos_proveedor.get("etiqueta", cfg.proveedor),
                    actual or "(vacía)",
                    esperada,
                ),
                parent=self,
            )
            if not seguir:
                self.var_base.set(esperada)
                self.lbl_prueba.config(
                    text="Corregido: se ajustó la URL al proveedor elegido. Revisa el modelo y pulsa Guardar otra vez.",
                    fg=AVISO,
                )
                return

        try:
            cfg.guardar()
        except OSError as exc:
            messagebox.showerror("Ajustes", f"No se pudo guardar config.json:\n{exc}", parent=self)
            return
        self.guardado = True
        self.padre.aplicar_config()
        try:
            self.padre.chat.set_fondo(cfg.get("fondo_chat") or "")
        except Exception:  # noqa: BLE001
            log.debug("No se pudo aplicar el fondo del chat", exc_info=True)
        self.destroy()


# ================================================================ oficina
class DialogoOficina(tk.Toplevel):
    """Elige un agente fijo de NexoOffice o deja que la oficina decida."""

    def __init__(self, padre: "VentanaNexo"):
        super().__init__(padre)
        self.padre = padre
        self.config_obj: Config = padre.config_obj
        self.title("Oficina de NexoOffice")
        self.configure(bg=FONDO)
        self.transient(padre)
        self.grab_set()
        self.resizable(False, False)

        cabecera = tk.Frame(self, bg=PANEL, padx=18, pady=12)
        cabecera.pack(fill="x")
        tk.Label(
            cabecera, text="Oficina central", bg=PANEL, fg=TEXTO, font=(FUENTE, 13, "bold")
        ).pack(anchor="w")
        tk.Label(
            cabecera,
            text="Elige quién te atiende o deja «Auto» para que la oficina asigne el agente "
            "según la tarea. Con «Editar» cambias el nombre o los datos de cualquier agente; "
            "con «Nuevo colaborador» creas uno tuyo.",
            bg=PANEL,
            fg=TENUE,
            font=(FUENTE, 9),
            justify="left",
            wraplength=600,
        ).pack(anchor="w", pady=(4, 0))

        cuerpo = tk.Frame(self, bg=FONDO, padx=16, pady=12)
        cuerpo.pack(fill="both", expand=True)

        actual = str(self.config_obj.get("agente_oficina") or "auto")
        self.var = tk.StringVar(value=actual)

        tk.Radiobutton(
            cuerpo,
            text="🏢  Auto — la oficina decide el agente según lo que pidas",
            variable=self.var,
            value="auto",
            bg=FONDO,
            fg=TEXTO,
            activebackground=FONDO,
            activeforeground=TEXTO,
            selectcolor=PANEL_ALT,
            font=(FUENTE, 10),
            anchor="w",
            justify="left",
            highlightthickness=0,
        ).pack(anchor="w", pady=(0, 6))

        from .oficina import listar

        for agente in listar(self.config_obj):
            if agente.id == "nexo":
                continue
            tk.Radiobutton(
                cuerpo,
                text=f"{agente.emoji}  {agente.nombre} — {agente.descripcion}",
                variable=self.var,
                value=agente.id,
                bg=FONDO,
                fg=TEXTO,
                activebackground=FONDO,
                activeforeground=TEXTO,
                selectcolor=PANEL_ALT,
                font=(FUENTE, 10),
                anchor="w",
                justify="left",
                highlightthickness=0,
            ).pack(anchor="w", pady=1)

        acciones = tk.Frame(cuerpo, bg=FONDO)
        acciones.pack(fill="x", pady=(10, 0))
        padre._boton(acciones, "＋ Nuevo colaborador", self._nuevo, ancho=18).pack(side="left")
        padre._boton(acciones, "Editar", self._editar, ancho=8).pack(side="left", padx=(8, 0))
        padre._boton(acciones, "Eliminar", self._eliminar, ancho=8).pack(side="left", padx=(8, 0))

        pie = tk.Frame(self, bg=PANEL, padx=16, pady=10)
        pie.pack(fill="x")
        padre._boton(pie, "Guardar", self._guardar, ancho=10, acento=True).pack(side="right")
        padre._boton(pie, "Cancelar", self.destroy, ancho=10).pack(side="right", padx=(0, 8))

    def _agente_elegido(self):
        from .oficina import obtener

        return obtener(self.var.get(), self.config_obj)

    def _guardar(self) -> None:
        self.config_obj.agente_oficina = self.var.get() or "auto"
        try:
            self.config_obj.guardar()
        except OSError as exc:
            messagebox.showerror("Oficina", f"No se pudo guardar:\n{exc}", parent=self)
            return
        self.padre._refrescar_agentes()
        self.padre._actualizar_agente_etiqueta()
        self.destroy()

    def _recargar(self) -> None:
        """Reabre el diálogo para reflejar altas, ediciones o bajas."""
        padre = self.padre
        self.destroy()
        DialogoOficina(padre)

    def _nuevo(self) -> None:
        DialogoColaborador(self.padre, self, None)

    def _editar(self) -> None:
        agente = self._agente_elegido()
        if str(agente.id).startswith("custom_"):
            DialogoColaborador(self.padre, self, agente)
        else:
            DialogoNombreAgente(self.padre, self, agente)

    def _eliminar(self) -> None:
        agente = self._agente_elegido()
        if not str(agente.id).startswith("custom_"):
            messagebox.showinfo(
                "Colaboradores",
                "Solo se pueden eliminar los colaboradores personalizados.",
                parent=self,
            )
            return
        if not messagebox.askyesno(
            "Eliminar colaborador",
            f"¿Eliminar a «{agente.nombre}» de la oficina?",
            parent=self,
        ):
            return
        cfg = self.config_obj
        cfg.colaboradores = [
            item
            for item in (cfg.get("colaboradores") or [])
            if str(item.get("id")) != agente.id
        ]
        nombres = dict(cfg.get("nombres_agentes") or {})
        nombres.pop(agente.id, None)
        cfg.nombres_agentes = nombres
        if str(cfg.get("agente_oficina") or "") == agente.id:
            cfg.agente_oficina = "auto"
        try:
            cfg.guardar()
        except OSError as exc:
            messagebox.showerror("Colaboradores", f"No se pudo guardar:\n{exc}", parent=self)
            return
        self.padre._refrescar_agentes()
        self.padre._actualizar_agente_etiqueta()
        self._recargar()


class DialogoColaborador(tk.Toplevel):
    """Alta o edición de un colaborador de IA personalizado."""

    def __init__(self, padre: "VentanaNexo", oficina_dialog: DialogoOficina, agente=None):
        super().__init__(padre)
        self.padre = padre
        self.oficina_dialog = oficina_dialog
        self.agente = agente
        self.config_obj: Config = padre.config_obj
        self.title("Editar colaborador" if agente else "Nuevo colaborador")
        self.configure(bg=FONDO)
        self.transient(padre)
        self.grab_set()
        self.resizable(False, False)

        cuerpo = tk.Frame(self, bg=FONDO, padx=18, pady=14)
        cuerpo.pack(fill="both", expand=True)

        def etiqueta(texto, fila):
            tk.Label(
                cuerpo, text=texto, bg=FONDO, fg=TEXTO, font=(FUENTE, 10), anchor="w"
            ).grid(row=fila, column=0, sticky="w", pady=4)

        def entrada(var, fila, ancho=40):
            campo = tk.Entry(
                cuerpo,
                textvariable=var,
                bg=PANEL_ALT,
                fg=TEXTO,
                insertbackground=TEXTO,
                relief="flat",
                font=(FUENTE, 10),
                width=ancho,
                highlightthickness=1,
                highlightbackground=BORDE,
                highlightcolor=ACENTO,
            )
            campo.grid(row=fila, column=1, sticky="we", pady=4, padx=(8, 0))
            return campo

        self.var_nombre = tk.StringVar(value=agente.nombre if agente else "")
        self.var_emoji = tk.StringVar(value=agente.emoji if agente else "🤖")
        self.var_descripcion = tk.StringVar(value=agente.descripcion if agente else "")
        self.var_claves = tk.StringVar(
            value=", ".join(agente.palabras_clave) if agente else ""
        )

        etiqueta("Nombre", 0)
        entrada(self.var_nombre, 0)
        etiqueta("Emoji", 1)
        entrada(self.var_emoji, 1, ancho=6)
        etiqueta("Descripción corta", 2)
        entrada(self.var_descripcion, 2)
        etiqueta("Palabras clave", 3)
        entrada(self.var_claves, 3)
        tk.Label(
            cuerpo,
            text="Sepáralas con comas. Si el usuario menciona alguna, la oficina le asigna este colaborador.",
            bg=FONDO,
            fg=TENUE,
            font=(FUENTE, 8),
            wraplength=420,
            justify="left",
        ).grid(row=4, column=1, sticky="w", padx=(8, 0))

        etiqueta("Instrucciones", 5)
        self.txt_rol = tk.Text(
            cuerpo,
            bg=PANEL_ALT,
            fg=TEXTO,
            insertbackground=TEXTO,
            relief="flat",
            height=7,
            width=44,
            wrap="word",
            font=(FUENTE, 10),
            highlightthickness=1,
            highlightbackground=BORDE,
            highlightcolor=ACENTO,
        )
        self.txt_rol.grid(row=5, column=1, sticky="we", pady=4, padx=(8, 0))
        if agente is not None:
            self.txt_rol.insert("1.0", agente.rol)

        pie = tk.Frame(self, bg=PANEL, padx=16, pady=10)
        pie.pack(fill="x")
        padre._boton(pie, "Guardar", self._guardar, ancho=10, acento=True).pack(side="right")
        padre._boton(pie, "Cancelar", self.destroy, ancho=10).pack(side="right", padx=(0, 8))

    def _guardar(self) -> None:
        from .oficina import nuevo_id_colaborador

        nombre = self.var_nombre.get().strip()
        if not nombre:
            messagebox.showinfo("Colaborador", "Escribe un nombre.", parent=self)
            return
        rol = self.txt_rol.get("1.0", "end").strip()
        claves = [parte.strip() for parte in self.var_claves.get().split(",") if parte.strip()]
        cfg = self.config_obj
        lista = [dict(item) for item in (cfg.get("colaboradores") or []) if isinstance(item, dict)]
        datos = {
            "nombre": nombre,
            "emoji": self.var_emoji.get().strip() or "🤖",
            "descripcion": self.var_descripcion.get().strip() or "Colaborador personalizado",
            "rol": rol
            or f"Eres «{nombre}», {self.var_descripcion.get().strip() or 'un colaborador de la oficina'}. Ayuda al usuario con esa especialidad.",
            "palabras_clave": claves,
        }
        if self.agente is not None:
            datos["id"] = self.agente.id
            for indice, item in enumerate(lista):
                if str(item.get("id")) == self.agente.id:
                    lista[indice] = {**item, **datos}
                    break
            else:
                lista.append(datos)
        else:
            datos["id"] = nuevo_id_colaborador(nombre, cfg)
            lista.append(datos)
        cfg.colaboradores = lista
        try:
            cfg.guardar()
        except OSError as exc:
            messagebox.showerror("Colaborador", f"No se pudo guardar:\n{exc}", parent=self)
            return
        self.padre._refrescar_agentes()
        self.destroy()
        try:
            self.oficina_dialog._recargar()
        except Exception:  # noqa: BLE001
            log.debug("No se pudo recargar el diálogo de oficina", exc_info=True)


class DialogoNombreAgente(tk.Toplevel):
    """Cambiar el nombre visible de cualquier asistente (también los de fábrica)."""

    def __init__(self, padre: "VentanaNexo", oficina_dialog: DialogoOficina, agente):
        super().__init__(padre)
        self.padre = padre
        self.oficina_dialog = oficina_dialog
        self.agente = agente
        self.config_obj: Config = padre.config_obj
        self.title("Cambiar nombre del asistente")
        self.configure(bg=FONDO)
        self.transient(padre)
        self.grab_set()
        self.resizable(False, False)

        cuerpo = tk.Frame(self, bg=FONDO, padx=18, pady=14)
        cuerpo.pack(fill="both", expand=True)
        tk.Label(
            cuerpo, text="Nombre del asistente", bg=FONDO, fg=TEXTO, font=(FUENTE, 10)
        ).pack(anchor="w")
        self.var_nombre = tk.StringVar(value=agente.nombre)
        campo = tk.Entry(
            cuerpo,
            textvariable=self.var_nombre,
            bg=PANEL_ALT,
            fg=TEXTO,
            insertbackground=TEXTO,
            relief="flat",
            font=(FUENTE, 11),
            width=38,
            highlightthickness=1,
            highlightbackground=BORDE,
            highlightcolor=ACENTO,
        )
        campo.pack(fill="x", pady=(4, 8))
        campo.focus_set()
        campo.select_range(0, "end")
        tk.Label(
            cuerpo,
            text="Se usa en la pestaña, la cabecera y como identidad del asistente.",
            bg=FONDO,
            fg=TENUE,
            font=(FUENTE, 8),
            wraplength=360,
            justify="left",
        ).pack(anchor="w")

        pie = tk.Frame(self, bg=PANEL, padx=16, pady=10)
        pie.pack(fill="x")
        padre._boton(pie, "Guardar", self._guardar, ancho=10, acento=True).pack(side="right")
        padre._boton(pie, "Cancelar", self.destroy, ancho=10).pack(side="right", padx=(0, 8))

    def _guardar(self) -> None:
        from .oficina import OFICINA

        nombre = " ".join(self.var_nombre.get().split())
        if not nombre:
            messagebox.showinfo("Asistente", "Escribe un nombre.", parent=self)
            return
        cfg = self.config_obj
        agente = self.agente
        nombres = dict(cfg.get("nombres_agentes") or {})
        if str(agente.id).startswith("custom_"):
            lista = [
                dict(item)
                for item in (cfg.get("colaboradores") or [])
                if isinstance(item, dict)
            ]
            for item in lista:
                if str(item.get("id")) == agente.id:
                    item["nombre"] = nombre
                    item["corto"] = nombre[:12]
                    break
            cfg.colaboradores = lista
            nombres.pop(agente.id, None)
            cfg.nombres_agentes = nombres
        else:
            original = next((a.nombre for a in OFICINA if a.id == agente.id), "")
            if nombre == original:
                nombres.pop(agente.id, None)
            else:
                nombres[agente.id] = nombre
            cfg.nombres_agentes = nombres
        try:
            cfg.guardar()
        except OSError as exc:
            messagebox.showerror("Asistente", f"No se pudo guardar:\n{exc}", parent=self)
            return
        self.padre._refrescar_agentes()
        self.padre._actualizar_agente_etiqueta()
        self.destroy()
        try:
            self.oficina_dialog._recargar()
        except Exception:  # noqa: BLE001
            log.debug("No se pudo recargar el diálogo de oficina", exc_info=True)


class DialogoMemoria(tk.Toplevel):
    """Muestra la memoria persistente del asistente actual y la compartida."""

    def __init__(self, padre: "VentanaNexo"):
        super().__init__(padre)
        self.padre = padre
        self.config_obj: Config = padre.config_obj
        self.title("Memoria persistente")
        self.configure(bg=FONDO)
        self.transient(padre)
        try:
            ancho = max(600, min(760, self.winfo_screenwidth() - 120))
            alto = max(460, min(620, self.winfo_screenheight() - 160))
            self.geometry(f"{ancho}x{alto}+{padre.winfo_rootx() + 60}+{padre.winfo_rooty() + 40}")
        except Exception:  # noqa: BLE001
            self.geometry("700x560")

        from . import oficina as oficina_mod

        self.agente = oficina_mod.resolver(
            str(self.config_obj.get("agente_oficina") or "auto"),
            "",
            perfil=str(self.config_obj.get("perfil") or ""),
            config=self.config_obj,
        )
        cabecera = tk.Frame(self, bg=PANEL, padx=18, pady=12)
        cabecera.pack(fill="x")
        tk.Label(
            cabecera,
            text=f"Memoria de {self.agente.emoji} {self.agente.nombre}",
            bg=PANEL,
            fg=TEXTO,
            font=(FUENTE, 13, "bold"),
        ).pack(anchor="w")
        tk.Label(
            cabecera,
            text=(
                "Cada asistente guarda sus propias notas en memorias/<id>.md y las comparte "
                "con la memoria común (memoria.md). Se guardan solas al detectar datos "
                "duraderos; también puedes pedir «recuerda que…»."
            ),
            bg=PANEL,
            fg=TENUE,
            font=(FUENTE, 9),
            justify="left",
            wraplength=660,
        ).pack(anchor="w", pady=(4, 0))

        cuerpo = tk.Frame(self, bg=FONDO, padx=16, pady=12)
        cuerpo.pack(fill="both", expand=True)

        def seccion(titulo: str) -> tk.Text:
            tk.Label(
                cuerpo, text=titulo, bg=FONDO, fg=ACENTO_SUAVE, font=(FUENTE, 10, "bold")
            ).pack(anchor="w", pady=(8, 2))
            texto = tk.Text(
                cuerpo,
                bg=PANEL,
                fg=TEXTO,
                relief="flat",
                font=(FUENTE, 10),
                height=7,
                wrap="word",
                padx=8,
                pady=6,
                highlightthickness=1,
                highlightbackground=BORDE,
            )
            texto.pack(fill="both", expand=True)
            return texto

        self.txt_agente = seccion(f"Notas propias de {self.agente.nombre}")
        self.txt_comunal = seccion("Notas compartidas de la oficina (memoria.md)")

        pie = tk.Frame(self, bg=PANEL, padx=16, pady=10)
        pie.pack(fill="x")
        padre._boton(
            pie, "Borrar memoria de este asistente", self._borrar_agente, ancho=28
        ).pack(side="left")
        padre._boton(pie, "Cerrar", self.destroy, ancho=10, acento=True).pack(side="right")
        self._refrescar()

    def _refrescar(self) -> None:
        from . import memoria as memoria_mod

        propio = memoria_mod.leer_agente(self.agente.id, 6000) or "(todavía no hay notas)"
        comun = memoria_mod.leer_compartida(4000) or "(todavía no hay notas compartidas)"
        for campo, contenido in ((self.txt_agente, propio), (self.txt_comunal, comun)):
            campo.configure(state="normal")
            campo.delete("1.0", "end")
            campo.insert("1.0", contenido)
            campo.configure(state="disabled")

    def _borrar_agente(self) -> None:
        from . import memoria as memoria_mod

        if not messagebox.askyesno(
            "Borrar memoria",
            f"¿Borrar todas las notas propias de «{self.agente.nombre}»?\n"
            "La memoria compartida no se toca.",
            parent=self,
        ):
            return
        memoria_mod.limpiar_agente(self.agente.id)
        self._refrescar()


# ================================================================ catálogo
class CatalogoModelos(_DialogoConCola, tk.Toplevel):
    """Selector de modelos de OpenRouter que soportan herramientas."""

    def __init__(self, panel: "PanelAjustes"):
        super().__init__(panel)
        self.panel = panel
        self.modelos: list[dict] = []
        self.title("Modelos de OpenRouter")
        self.configure(bg=FONDO)
        self.transient(panel)
        self.grab_set()
        try:
            ancho = max(620, min(860, self.winfo_screenwidth() - 120))
            alto = max(420, min(560, self.winfo_screenheight() - 180))
            x = panel.winfo_rootx() + 40
            y = max(20, panel.winfo_rooty() + 40)
            self.geometry(f"{ancho}x{alto}+{x}+{y}")
        except Exception:  # noqa: BLE001
            self.geometry("800x520")

        cont = tk.Frame(self, bg=FONDO, padx=16, pady=12)
        cont.pack(fill="both", expand=True)

        tk.Label(
            cont,
            text="Modelos de OpenRouter compatibles con Nexo",
            bg=FONDO,
            fg=TEXTO,
            font=(FUENTE, 13, "bold"),
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            cont,
            text=(
                "Solo aparecen modelos que admiten herramientas (necesario para operar la PC). "
                "Los «:free» cuestan 0 pero tienen límite diario de peticiones; los de pago "
                "muestran su precio por millón de tokens."
            ),
            bg=FONDO,
            fg=TENUE,
            font=(FUENTE, 8),
            anchor="w",
            justify="left",
            wraplength=780,
        ).pack(fill="x", pady=(2, 8))

        marco = tk.Frame(cont, bg=FONDO)
        marco.pack(fill="both", expand=True)

        self.arbol = ttk.Treeview(
            marco,
            columns=("modelo", "contexto", "precio"),
            show="headings",
            style="Nexo.Treeview",
            selectmode="browse",
        )
        self.arbol.heading("modelo", text="Modelo")
        self.arbol.heading("contexto", text="Contexto")
        self.arbol.heading("precio", text="Precio (entrada/salida por 1M)")
        self.arbol.column("modelo", width=380, anchor="w")
        self.arbol.column("contexto", width=100, anchor="e")
        self.arbol.column("precio", width=220, anchor="e")
        barra = ttk.Scrollbar(
            marco, orient="vertical", command=self.arbol.yview, style="Nexo.Vertical.TScrollbar"
        )
        self.arbol.configure(yscrollcommand=barra.set)
        barra.pack(side="right", fill="y")
        self.arbol.pack(side="left", fill="both", expand=True)
        self.arbol.bind("<Double-1>", lambda _e: self._usar_seleccionado())

        pie = tk.Frame(cont, bg=FONDO)
        pie.pack(fill="x", pady=(10, 0))
        self.lbl_estado = tk.Label(
            pie,
            text="Consultando el catálogo de OpenRouter…",
            bg=FONDO,
            fg=AVISO,
            font=(FUENTE, 8),
            anchor="w",
        )
        self.lbl_estado.pack(side="left")

        self._boton(pie, "Cerrar", self.destroy, acento=False).pack(side="right", padx=(6, 0))
        self._boton(pie, "Usar este modelo", self._usar_seleccionado, acento=True).pack(side="right")
        self._boton(pie, "Recargar", self._cargar, acento=False).pack(side="right", padx=(0, 6))

        self._iniciar_cola()
        threading.Thread(target=self._descargar, daemon=True).start()

    def _boton(self, padre, texto, comando, acento: bool) -> tk.Button:
        return tk.Button(
            padre,
            text=texto,
            command=comando,
            bg=ACENTO if acento else PANEL_ALT,
            fg="#ffffff" if acento else TEXTO,
            activebackground=ACENTO_SUAVE if acento else BORDE,
            activeforeground=FONDO if acento else TEXTO,
            relief="flat",
            font=(FUENTE, 9, "bold"),
            cursor="hand2",
            bd=0,
            padx=12,
            pady=6,
        )

    def _descargar(self) -> None:
        self.en_ui(lambda: self.lbl_estado.config(text="Consultando el catálogo…", fg=AVISO))
        try:
            from . import openrouter

            gratuitos = openrouter.modelos_gratuitos()
            economicos = openrouter.modelos_economicos(limite=12)
            self.en_ui(lambda: self._mostrar(gratuitos + economicos))
        except Exception as exc:  # noqa: BLE001
            mensaje = f"No se pudo consultar OpenRouter: {type(exc).__name__}: {exc}"
            self.en_ui(lambda: self.lbl_estado.config(text=mensaje, fg=ERROR))

    def _cargar(self) -> None:
        for fila in self.arbol.get_children():
            self.arbol.delete(fila)
        self.modelos = []
        threading.Thread(target=self._descargar, daemon=True).start()

    def _mostrar(self, modelos: list[dict]) -> None:
        self.modelos = modelos
        for fila in self.arbol.get_children():
            self.arbol.delete(fila)
        for m in modelos:
            if m["gratis"]:
                precio = "gratis"
            else:
                precio = f"${m['entrada_millon']:.3f} / ${m['salida_millon']:.3f}"
            contexto = f"{m['contexto']:,}".replace(",", ".")
            self.arbol.insert("", "end", values=(m["id"], contexto, precio))
        gratuitos = sum(1 for m in modelos if m["gratis"])
        self.lbl_estado.config(
            text=f"{len(modelos)} modelos ({gratuitos} gratuitos). Doble clic para elegir uno.",
            fg=USUARIO,
        )

    def _usar_seleccionado(self) -> None:
        seleccion = self.arbol.selection()
        if not seleccion:
            self.lbl_estado.config(text="Elige primero un modelo de la lista.", fg=AVISO)
            return
        valores = self.arbol.item(seleccion[0], "values")
        if not valores:
            return
        modelo = str(valores[0])
        self.panel.var_modelo.set(modelo)
        self.panel.lbl_prueba.config(
            text=f"Modelo seleccionado: {modelo}. Pulsa «Guardar» para aplicarlo.", fg=USUARIO
        )
        self.destroy()


# ================================================================ idiomas
class DialogoIdiomas(tk.Toplevel):
    """Pide los dos idiomas del modo intérprete (modal)."""

    def __init__(self, padre, idiomas: dict[str, dict[str, str]]):
        super().__init__(padre)
        self.resultado: tuple[str, str] | None = None
        self.idiomas = idiomas
        self.title("Modo intérprete")
        self.configure(bg=FONDO)
        self.resizable(False, False)
        self.transient(padre)
        self.grab_set()

        preferido_a = str(getattr(padre.config_obj, "interprete_a", "es") or "es")
        preferido_b = str(getattr(padre.config_obj, "interprete_b", "en") or "en")
        if preferido_a not in idiomas:
            preferido_a = "es"
        if preferido_b not in idiomas or preferido_b == preferido_a:
            preferido_b = "en" if preferido_a != "en" else "pt"

        cont = tk.Frame(self, bg=FONDO, padx=22, pady=18)
        cont.pack(fill="both", expand=True)
        tk.Label(
            cont,
            text="¿Entre qué idiomas traduzco?",
            bg=FONDO,
            fg=TEXTO,
            font=(FUENTE, 13, "bold"),
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            cont,
            text=(
                "Empiezo escuchando en el idioma A y respondo en el B; después se alterna solo "
                "según quién habla."
            ),
            bg=FONDO,
            fg=TENUE,
            font=(FUENTE, 8),
            anchor="w",
            justify="left",
            wraplength=420,
        ).pack(fill="x", pady=(4, 12))

        nombres = [datos["nombre"] for datos in idiomas.values()]
        self.var_a = tk.StringVar(value=idiomas[preferido_a]["nombre"])
        self.var_b = tk.StringVar(value=idiomas[preferido_b]["nombre"])
        for etiqueta, variable in (("Idioma A", self.var_a), ("Idioma B", self.var_b)):
            fila = tk.Frame(cont, bg=FONDO)
            fila.pack(fill="x", pady=4)
            tk.Label(
                fila, text=etiqueta, bg=FONDO, fg=TENUE, font=(FUENTE, 9), width=9, anchor="w"
            ).pack(side="left")
            ttk.Combobox(
                fila,
                textvariable=variable,
                values=nombres,
                state="readonly",
                font=(FUENTE, 10),
                style="Nexo.TCombobox",
            ).pack(side="left", fill="x", expand=True)

        botones = tk.Frame(cont, bg=FONDO)
        botones.pack(fill="x", pady=(16, 0))
        tk.Button(
            botones, text="Cancelar", command=self.destroy, bg=PANEL_ALT, fg=TEXTO,
            activebackground=BORDE, relief="flat", font=(FUENTE, 9, "bold"),
            cursor="hand2", bd=0, padx=12, pady=6,
        ).pack(side="right", padx=(6, 0))
        tk.Button(
            botones, text="Empezar", command=self._empezar, bg=ACENTO, fg="#ffffff",
            activebackground=ACENTO_SUAVE, relief="flat", font=(FUENTE, 9, "bold"),
            cursor="hand2", bd=0, padx=12, pady=6,
        ).pack(side="right")

        self.bind("<Escape>", lambda _e: self.destroy())
        self.update_idletasks()
        x = padre.winfo_rootx() + max(0, (padre.winfo_width() - self.winfo_width()) // 2)
        y = padre.winfo_rooty() + max(0, (padre.winfo_height() - self.winfo_height()) // 3)
        self.geometry(f"+{x}+{y}")
        self.wait_window(self)

    def _empezar(self) -> None:
        por_nombre = {datos["nombre"]: codigo for codigo, datos in self.idiomas.items()}
        idioma_a = por_nombre.get(self.var_a.get())
        idioma_b = por_nombre.get(self.var_b.get())
        if not idioma_a or not idioma_b or idioma_a == idioma_b:
            messagebox.showwarning(
                "Modo intérprete", "Elige dos idiomas distintos.", parent=self
            )
            return
        self.resultado = (idioma_a, idioma_b)
        self.destroy()


class DialogoFuenteReunion(tk.Toplevel):
    """Elige si la reunión escucha el micrófono, el audio del sistema o ambos."""

    def __init__(self, padre, actual: str = "microfono"):
        super().__init__(padre)
        self.resultado: str | None = None
        self.title("Modo reunión")
        self.configure(bg=FONDO)
        self.resizable(False, False)
        self.transient(padre)
        self.grab_set()

        from . import audio_sistema

        self._hay_sistema = audio_sistema.loopback_disponible()
        self._salida = audio_sistema.nombre_salida() if self._hay_sistema else ""
        deseado = str(actual or "microfono").strip().lower()
        if deseado not in ("microfono", "sistema", "ambos"):
            deseado = "microfono"
        if deseado != "microfono" and not self._hay_sistema:
            deseado = "microfono"
        self.var = tk.StringVar(value=deseado)

        cont = tk.Frame(self, bg=FONDO, padx=22, pady=18)
        cont.pack(fill="both", expand=True)
        tk.Label(
            cont,
            text="¿Qué debe escuchar la reunión?",
            bg=FONDO,
            fg=TEXTO,
            font=(FUENTE, 13, "bold"),
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            cont,
            text=(
                "En videollamadas, «Audio del sistema» transcribe lo que se oye en la PC "
                "aunque tu micrófono esté silenciado. «Micrófono + audio del sistema» "
                "captura también a quienes están en la sala; se evitan frases duplicadas."
            ),
            bg=FONDO,
            fg=TENUE,
            font=(FUENTE, 9),
            anchor="w",
            justify="left",
            wraplength=470,
        ).pack(fill="x", pady=(4, 12))

        for etiqueta, valor in FUENTES_REUNION:
            disponible = valor == "microfono" or self._hay_sistema
            boton = tk.Radiobutton(
                cont,
                text=etiqueta,
                variable=self.var,
                value=valor,
                bg=FONDO,
                fg=TEXTO if disponible else TENUE,
                activebackground=FONDO,
                activeforeground=TEXTO,
                selectcolor=PANEL_ALT,
                font=(FUENTE, 10),
                anchor="w",
                justify="left",
                highlightthickness=0,
                state="normal" if disponible else "disabled",
            )
            boton.pack(fill="x", pady=2)

        if self._hay_sistema:
            detalle = (
                f"Salida que se escuchará: {self._salida} (la salida predeterminada de Windows)."
                if self._salida
                else "Se escuchará la salida predeterminada de Windows."
            )
            tk.Label(
                cont,
                text=detalle + " No se guarda audio, solo el texto transcrito.",
                bg=FONDO,
                fg=TEXTO_SUAVE,
                font=(FUENTE, 8),
                anchor="w",
                justify="left",
                wraplength=470,
            ).pack(fill="x", pady=(8, 0))
        else:
            tk.Label(
                cont,
                text=(
                    "No se detectó audio del sistema. Ejecuta instalar.bat (instala "
                    "pyaudiowpatch) o revisa que Windows tenga una salida de audio activa."
                ),
                bg=FONDO,
                fg=AVISO,
                font=(FUENTE, 8),
                anchor="w",
                justify="left",
                wraplength=470,
            ).pack(fill="x", pady=(8, 0))

        botones = tk.Frame(cont, bg=FONDO)
        botones.pack(fill="x", pady=(16, 0))
        tk.Button(
            botones,
            text="Cancelar",
            command=self.destroy,
            bg=PANEL_ALT,
            fg=TEXTO,
            activebackground=BORDE,
            relief="flat",
            font=(FUENTE, 9, "bold"),
            cursor="hand2",
            bd=0,
            padx=12,
            pady=6,
        ).pack(side="right", padx=(6, 0))
        tk.Button(
            botones,
            text="Comenzar",
            command=self._empezar,
            bg=ACENTO,
            fg="#ffffff",
            activebackground=ACENTO_SUAVE,
            relief="flat",
            font=(FUENTE, 9, "bold"),
            cursor="hand2",
            bd=0,
            padx=12,
            pady=6,
        ).pack(side="right")

        self.bind("<Escape>", lambda _e: self.destroy())
        self.update_idletasks()
        x = padre.winfo_rootx() + max(0, (padre.winfo_width() - self.winfo_width()) // 2)
        y = padre.winfo_rooty() + max(0, (padre.winfo_height() - self.winfo_height()) // 3)
        self.geometry(f"+{x}+{y}")
        self.wait_window(self)

    def _empezar(self) -> None:
        seleccion = str(self.var.get() or "microfono")
        if seleccion in ("sistema", "ambos") and not self._hay_sistema:
            messagebox.showwarning(
                "Modo reunión", "No hay audio del sistema disponible.", parent=self
            )
            return
        self.resultado = seleccion
        self.destroy()


# ================================================================ ventana
class VentanaNexo(tk.Tk):
    def __init__(self, config: Config | None = None) -> None:
        super().__init__()
        configurar_estilos(self)
        self.config_obj = config or Config.cargar()
        self.cola: queue.Queue = queue.Queue()
        self.ocupado = False
        self._voz = None
        self._voz_fallida = False
        self._pensando = False
        self._contador_pensando = 0
        self._bucle_voz = None
        self._interprete = None
        self._reunion = None
        self._ruta_acta = ""
        self._en_stream = False
        self._stream_acumulado = ""
        self._chips_agentes: list[tk.Button] = []
        # Petición de cambio de modo hecha por el propio asistente.
        self._pedido_modo = None
        modos.configurar_ejecutor(self._recibir_pedido_modo)

        self.title("NexoOffice — Oficina de agentes IA")
        self.minsize(720, 520)
        self.configure(bg=FONDO)
        self._geometria_inicial()
        self._poner_icono()

        rutas.configurar(self.config_obj)
        self.agente = Agente(self.config_obj, emit=self.emitir, memoria_auto=True)
        self._aplicar_confirmador()

        self._construir()
        self.aplicar_config()
        self.motor_voz()  # precarga en segundo plano

        self.protocol("WM_DELETE_WINDOW", self._cerrar)
        self.report_callback_exception = self._reportar_excepcion
        self.after(80, self._procesar_cola)
        self.after(300, self._animar)
        self.after(600, self._registrar_listo)

        self._bienvenida()

    # ------------------------------------------------------------ errores
    def _poner_icono(self) -> None:
        try:
            icono = RAIZ / "assets" / "nexo.ico"
            if icono.exists():
                self.iconbitmap(default=str(icono))
        except Exception:  # noqa: BLE001 - un icono no debe impedir arrancar
            log.debug("No se pudo aplicar el icono", exc_info=True)

    def _geometria_inicial(self) -> None:
        """Tamaño cómodo y centrado, sin salirse de la pantalla."""
        try:
            pantalla_ancho = self.winfo_screenwidth()
            pantalla_alto = self.winfo_screenheight()
            ancho = max(720, min(1000, pantalla_ancho - 80))
            alto = max(520, min(700, pantalla_alto - 120))
            x = max(0, (pantalla_ancho - ancho) // 2)
            y = max(0, (pantalla_alto - alto) // 4)
            self.geometry(f"{int(ancho)}x{int(alto)}+{int(x)}+{int(y)}")
        except Exception:  # noqa: BLE001
            self.geometry("980x680")

    def _reportar_excepcion(self, exc, valor, tb) -> None:
        """Nunca dejes que un callback de Tkinter cierre la aplicación."""
        log.error("Excepción no controlada en la interfaz", exc_info=(exc, valor, tb))
        try:
            self._insertar(f"⚠ Error interno controlado: {valor}\n", "error")
            self.ocupado = False
            self._pensando = False
            self.boton_enviar.config(state="normal")
            self.boton_mic.config(state="normal")
            self.lbl_estado.config(text="Listo")
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------ UI
    def _construir(self) -> None:
        cabecera = tk.Frame(self, bg=PANEL, padx=16, pady=10)
        cabecera.pack(fill="x", side="top")
        tk.Frame(self, bg=BORDE, height=1).pack(fill="x", side="top")

        self.lbl_nombre = tk.Label(
            cabecera, text="NexoOffice", bg=PANEL, fg=TEXTO, font=(FUENTE, 14, "bold")
        )
        self.lbl_nombre.pack(side="left")
        self.lbl_agente = tk.Label(
            cabecera, text="", bg=PANEL, fg=ACENTO_SUAVE, font=(FUENTE, 9, "bold")
        )
        self.lbl_agente.pack(side="left", padx=(10, 0), pady=(4, 0))

        botones = tk.Frame(cabecera, bg=PANEL)
        botones.pack(side="right")

        self.boton_menu = self._boton(botones, "☰ Menú", self._alternar_menu)
        self.boton_menu.pack(side="right")

        # Panel desplegable (oculto hasta pulsar «☰ Menú»).
        self.panel_menu = tk.Frame(
            self, bg=PANEL, highlightthickness=1, highlightbackground=BORDE, padx=8, pady=8
        )
        self._crear_opciones_menu()

        # --- pestaña de selección de agentes (siempre visible)
        self.barra_agentes = tk.Frame(self, bg=PANEL, padx=10, pady=5)
        self.barra_agentes.pack(fill="x", side="top")
        tk.Frame(self, bg=BORDE, height=1).pack(fill="x", side="top")
        self._refrescar_agentes()
        self.bind("<Escape>", lambda _e: self._ocultar_menu(), add="+")
        self.bind("<Button-1>", self._clic_fuera_menu, add="+")

        # --- chat (se empaqueta al final para que la entrada tenga su espacio)
        cuerpo = tk.Frame(self, bg=FONDO)

        from .chatview import ChatView

        fuente_chat = str(self.config_obj.get("fuente_chat") or FUENTE)
        try:
            tamano_chat = int(self.config_obj.get("tamano_fuente") or 11)
        except (TypeError, ValueError):
            tamano_chat = 11
        self.chat = ChatView(
            cuerpo,
            fondo=FONDO,
            color_usuario=BURBUJA_USUARIO,
            color_asistente=BURBUJA_ASISTENTE,
            color_error="#fdecea",
            color_texto=TEXTO,
            color_tenue=TENUE,
            fuente=fuente_chat,
            tamanio=tamano_chat,
            fondo_imagen=str(self.config_obj.get("fondo_chat") or ""),
        )
        self.chat.pack(fill="both", expand=True)

        # --- estado
        fila_estado = tk.Frame(self, bg=FONDO, padx=18)
        self.lbl_estado = tk.Label(
            fila_estado, text="Listo", bg=FONDO, fg=TENUE, font=(FUENTE, 8), anchor="w"
        )
        self.lbl_estado.pack(side="left")
        self.lbl_pie = tk.Label(
            fila_estado, text="", bg=FONDO, fg=TENUE, font=(FUENTE, 8), anchor="e"
        )
        self.lbl_pie.pack(side="right")

        # --- entrada (se empaqueta desde abajo: entrada, separador, estado, chat)
        zona = tk.Frame(self, bg=PANEL, padx=12, pady=10)
        zona.pack(fill="x", side="bottom")
        tk.Frame(self, bg=BORDE, height=1).pack(fill="x", side="bottom")
        self.barra_modo = tk.Frame(self, bg=PANEL_ALT)
        self.barra_modo.pack(fill="x", side="bottom")
        fila_estado.pack(fill="x", side="bottom", pady=(4, 2))
        cuerpo.pack(fill="both", expand=True, padx=16, pady=(10, 0))

        self.marco_entrada = tk.Frame(zona, bg=PANEL_ALT, highlightthickness=1, highlightbackground=BORDE)
        self.marco_entrada.pack(fill="x", expand=True)

        self.entrada = tk.Text(
            self.marco_entrada,
            bg=PANEL_ALT,
            fg=TEXTO,
            insertbackground=TEXTO,
            relief="flat",
            height=3,
            wrap="word",
            font=(fuente_chat, max(9, tamano_chat)),
            padx=10,
            pady=8,
            highlightthickness=0,
        )
        self.entrada.pack(fill="both", expand=True, side="left")
        self.entrada.bind("<Return>", self._tecla_enter)
        self.entrada.bind("<Shift-Return>", lambda _e: None)
        self.entrada.focus_set()

        columna = tk.Frame(self.marco_entrada, bg=PANEL_ALT)
        columna.pack(side="right", fill="y", padx=(0, 8), pady=8)
        self.boton_mic = self._boton(columna, "Hablar", self._escuchar_microfono, ancho=9)
        self.boton_mic.pack(side="top", pady=(0, 6))
        self.boton_enviar = self._boton(columna, "Enviar", self._enviar, ancho=9, acento=True)
        self.boton_enviar.pack(side="top")

        tk.Label(
            zona,
            text="Enter para enviar · Shift+Enter para una línea nueva · Ctrl+M para hablar",
            bg=PANEL,
            fg="#4b5266",
            font=(FUENTE, 7),
            anchor="w",
        ).pack(fill="x", pady=(6, 0))

        self.bind("<Control-m>", lambda _e: self._escuchar_microfono())
        self.bind("<Control-M>", lambda _e: self._escuchar_microfono())
        self.bind("<Control-comma>", lambda _e: self._abrir_ajustes())
        self._actualizar_agente_etiqueta()

    def _boton(self, padre, texto, comando, ancho=None, acento=False):
        return tk.Button(
            padre,
            text=texto,
            command=comando,
            bg=ACENTO if acento else PANEL_ALT,
            fg="#ffffff" if acento else TEXTO,
            activebackground=ACENTO_SUAVE if acento else BORDE,
            activeforeground=FONDO if acento else TEXTO,
            relief="flat",
            font=(FUENTE, 9, "bold"),
            cursor="hand2",
            bd=0,
            padx=10,
            pady=6,
            width=ancho or 0,
        )

    # ------------------------------------------------------------ estado
    def emitir(self, tipo: str, datos=None) -> None:
        """Hilo de trabajo -> cola de la interfaz."""
        self.cola.put((tipo, datos))

    def _aplicar_confirmador(self) -> None:
        if self.config_obj.confirmar_acciones:
            registry.set_confirmador(self._pedir_confirmacion)
        else:
            registry.set_confirmador(None)

    def aplicar_config(self) -> None:
        """Refresca textos y módulos tras cambiar ajustes."""
        cfg = self.config_obj
        self.title(f"NexoOffice · {cfg.nombre_asistente}")
        self.lbl_nombre.config(text="NexoOffice")
        self._actualizar_agente_etiqueta()
        self.boton_voz.config(text="Voz: sí" if cfg.voz_activa else "Voz: no")
        rutas.configurar(cfg)
        self.agente.recargar_llm()
        self._aplicar_confirmador()
        self._aplicar_fuente_chat()
        self._voz = None  # se recrea con la nueva configuración
        self._voz_fallida = False
        herramientas = len(registry.todas())
        modelo = str(cfg.modelo or "")
        lento = modelo.endswith(":free") or modelo.startswith("openrouter/free")
        self.lbl_pie.config(
            text=f"{herramientas} herramientas · {modelo}"
            + ("" if cfg.tiene_clave else " · falta la clave API")
            + (" · modelo gratis: puede ir lento" if lento else "")
        )

    # ------------------------------------------------------------ chat
    def _aplicar_fuente_chat(self) -> None:
        """Aplica la fuente y el tamaño elegidos al chat y a la entrada."""
        fuente = str(self.config_obj.get("fuente_chat") or FUENTE)
        try:
            tamano = max(8, min(int(self.config_obj.get("tamano_fuente") or 11), 28))
        except (TypeError, ValueError):
            tamano = 11
        try:
            self.chat.set_fuente(fuente, tamano)
        except Exception:  # noqa: BLE001
            log.debug("No se pudo aplicar la fuente al chat", exc_info=True)
        try:
            self.entrada.configure(font=(fuente, max(9, tamano)))
        except Exception:  # noqa: BLE001
            log.debug("No se pudo aplicar la fuente a la entrada", exc_info=True)

    def _insertar(self, texto: str, *etiquetas) -> None:
        etiqueta = etiquetas[0] if etiquetas else "mensaje"
        self.chat.insertar(texto, etiqueta)

    def _agregar_usuario(self, texto: str) -> None:
        self._insertar(f"\nTú · {_hora()}\n", "titulo_usuario")
        self._insertar(f"{texto}\n", "mensaje_usuario")

    def _agregar_asistente(self, texto: str) -> None:
        self._insertar(f"\n{self.config_obj.nombre_asistente} · {_hora()}\n", "titulo_asistente")
        self._insertar(f"{texto}\n", "mensaje")

    def _agregar_sistema(self, texto: str) -> None:
        self._insertar(f"{texto}\n", "sistema")

    def _bienvenida(self) -> None:
        cfg = self.config_obj
        self._agregar_sistema(
            "NexoOffice está listo: una oficina con varios agentes de IA que trabajan "
            "contigo según la tarea. Elige el agente en la pestaña de arriba (o déjalo en "
            "«Auto»).\nAgentes: MisterBot académico, Asesor, Revisor de Cálculos, "
            "Redactor, Tutor, Planificador, Analista de Datos, Documentos e Investigador Web.\n"
            "Nuevo: botón «Reunión» para tomar apuntes de una reunión y generar un acta en Word."
        )
        if not cfg.tiene_clave:
            self._agregar_sistema(
                "Falta tu clave API para conversar. Abre «Ajustes» y pégala; "
                "el resto ya está instalado y probado."
            )
            self.after(400, self._abrir_ajustes)

    def _limpiar_chat(self) -> None:
        self.chat.configure(state="normal")
        self.chat.delete("1.0", "end")
        self.chat.configure(state="disabled")
        self.agente.limpiar()
        self._agregar_sistema("Conversación reiniciada. Contexto anterior borrado.")

    # ------------------------------------------------------------ oficina
    def _abrir_oficina(self) -> None:
        DialogoOficina(self)

    def _abrir_memoria(self) -> None:
        DialogoMemoria(self)

    def _abrir_reunion(self) -> None:
        """Botón/menú Reunión: pregunta la fuente de audio y arranca el modo."""
        if self._modo_voz_activo():
            self._detener_modos()
            return
        actual = str(self.config_obj.get("reunion_fuente") or "microfono")
        dialogo = DialogoFuenteReunion(self, actual=actual)
        if not dialogo.resultado:
            return
        self.config_obj.reunion_fuente = dialogo.resultado
        try:
            self.config_obj.guardar()
        except OSError:
            pass
        self._iniciar_reunion(fuente=dialogo.resultado)

    # ------------------------------------------------------------ menú
    def _crear_opciones_menu(self) -> None:
        """Crea las opciones del menú desplegable de la cabecera."""

        def cabecera(texto: str) -> None:
            tk.Label(
                self.panel_menu,
                text=texto,
                bg=PANEL,
                fg=TENUE,
                font=(FUENTE, 8, "bold"),
                anchor="w",
            ).pack(fill="x", pady=(4, 2))

        def separador() -> None:
            tk.Frame(self.panel_menu, bg=BORDE, height=1).pack(fill="x", pady=4)

        def opcion(texto: str, accion):
            boton = self._boton(
                self.panel_menu, texto, lambda: self._ejecutar_opcion(accion)
            )
            boton.configure(anchor="w", padx=12, pady=6)
            boton.pack(fill="x", pady=1)
            return boton

        cabecera("NEXOFFICE")
        opcion("Limpiar chat", self._limpiar_chat)
        opcion("Oficina (colaboradores)", self._abrir_oficina)
        opcion("Memoria…", self._abrir_memoria)
        opcion("Ajustes", self._abrir_ajustes)
        separador()
        cabecera("MODOS DE VOZ")
        self.boton_voz = opcion("Voz: sí", self._alternar_voz)
        self.boton_continuo = opcion("Manos libres", self._alternar_continuo)
        self.boton_interprete = opcion("Intérprete", self._iniciar_interprete)
        self.boton_reunion = opcion("Reunión", self._abrir_reunion)

    def _alternar_menu(self) -> None:
        """Muestra u oculta el menú desplegable."""
        try:
            if self.panel_menu.winfo_manager():
                self._ocultar_menu()
                return
            self.update_idletasks()
            y = self.barra_agentes.winfo_y() + self.barra_agentes.winfo_height() + 2
            self.panel_menu.place(relx=1.0, x=-12, y=y, anchor="ne")
            self.panel_menu.lift()
        except Exception:  # noqa: BLE001
            log.debug("No se pudo mostrar el menú", exc_info=True)

    def _ocultar_menu(self) -> None:
        try:
            self.panel_menu.place_forget()
        except Exception:  # noqa: BLE001
            pass

    def _ejecutar_opcion(self, accion) -> None:
        """Cierra el menú y ejecuta la acción elegida."""
        self._ocultar_menu()
        try:
            accion()
        except Exception:  # noqa: BLE001
            log.exception("Falló una opción del menú")

    def _clic_fuera_menu(self, evento) -> None:
        try:
            if not self.panel_menu.winfo_manager():
                return
            actual = evento.widget
            while actual is not None:
                if actual in (self.panel_menu, self.boton_menu):
                    return
                actual = getattr(actual, "master", None)
            self._ocultar_menu()
        except Exception:  # noqa: BLE001
            pass

    def _refrescar_agentes(self) -> None:
        """Redibuja la pestaña de selección de agentes (Auto + colaboradores)."""
        try:
            from .oficina import listar

            for chip in getattr(self, "_chips_agentes", []):
                try:
                    chip.destroy()
                except tk.TclError:
                    pass
            self._chips_agentes = []
            seleccion = str(self.config_obj.get("agente_oficina") or "auto")
            opciones = [("auto", "🎯 Auto")] + [
                (agente.id, agente.etiqueta_corta) for agente in listar(self.config_obj)
            ]
            for identificador, etiqueta in opciones:
                elegido = identificador == seleccion
                chip = tk.Button(
                    self.barra_agentes,
                    text=etiqueta,
                    command=lambda valor=identificador: self._elegir_agente(valor),
                    bg=ACENTO if elegido else PANEL_ALT,
                    fg="#ffffff" if elegido else TEXTO,
                    activebackground=ACENTO_SUAVE if elegido else BORDE,
                    activeforeground="#ffffff" if elegido else TEXTO,
                    relief="flat",
                    bd=0,
                    font=(FUENTE, 8, "bold"),
                    cursor="hand2",
                    padx=7,
                    pady=4,
                )
                chip.pack(side="left", padx=2)
                self._chips_agentes.append(chip)
        except Exception:  # noqa: BLE001 - la barra nunca debe tumbar la ventana
            log.debug("No se pudo dibujar la barra de agentes", exc_info=True)

    def _elegir_agente(self, identificador: str) -> None:
        """Fija el agente seleccionado desde la pestaña de la ventana."""
        self.config_obj.agente_oficina = identificador or "auto"
        try:
            self.config_obj.guardar()
        except OSError:
            log.debug("No se pudo guardar el agente elegido", exc_info=True)
        self._refrescar_agentes()
        self._actualizar_agente_etiqueta()

    def _actualizar_agente_etiqueta(self) -> None:
        """Muestra en la cabecera el agente fijo elegido (o «auto»)."""
        seleccion = str(self.config_obj.get("agente_oficina") or "auto")
        if seleccion == "auto":
            texto = "🏢 Oficina · auto"
        else:
            try:
                from .oficina import obtener

                agente = obtener(seleccion, self.config_obj)
                texto = f"{agente.emoji} {agente.nombre}"
            except Exception:  # noqa: BLE001
                texto = "🏢 Oficina"
        try:
            self.lbl_agente.config(text=texto)
        except Exception:  # noqa: BLE001
            pass

    def _mostrar_agente(self, datos: dict) -> None:
        """La oficina eligió un agente para este turno."""
        try:
            nombre = str(datos.get("nombre") or "Oficina")
            emoji = str(datos.get("emoji") or "🏢")
            self.lbl_agente.config(text=f"{emoji} {nombre}")
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------ envío
    def _tecla_enter(self, evento):
        if evento.state & 0x0001:  # Shift
            return None
        self._enviar()
        return "break"

    def _enviar(self) -> None:
        if self.ocupado:
            return
        texto = self.entrada.get("1.0", "end").strip()
        if not texto:
            return

        if not self.config_obj.tiene_clave:
            self._agregar_sistema("Antes de conversar necesitas la clave API (botón «Ajustes»).")
            self._abrir_ajustes()
            return

        self.entrada.delete("1.0", "end")
        self._agregar_usuario(texto)
        self.ocupado = True
        self.boton_enviar.config(state="disabled")
        self.boton_mic.config(state="disabled")
        self.lbl_estado.config(text="Pensando…")
        self._pensando = True
        self._contador_pensando = 0
        threading.Thread(target=self._trabajar, args=(texto,), daemon=True).start()

    def _trabajar(self, texto: str) -> None:
        try:
            self.agente.responder(texto, on_delta=self._delta_stream)
        except Exception as exc:  # noqa: BLE001
            log.exception("Error inesperado en el agente")
            self.emitir("error", f"Error inesperado: {exc}")
        finally:
            self.emitir("fin", None)

    def _delta_stream(self, fragmento: str) -> None:
        """Se llama desde el hilo del agente: encola texto para mostrarlo ya."""
        self.emitir("texto_stream", fragmento)

    # ------------------------------------------------------------ cola
    def _procesar_cola(self) -> None:
        try:
            while True:
                tipo, datos = self.cola.get_nowait()
                try:
                    self._manejar(tipo, datos)
                except Exception:  # noqa: BLE001 - la interfaz no debe morir
                    log.exception("Error procesando evento %s", tipo)
        except queue.Empty:
            pass
        self.after(80, self._procesar_cola)

    def _manejar(self, tipo: str, datos) -> None:
        if tipo == "estado":
            self.lbl_estado.config(text=str(datos))
        elif tipo == "herramienta":
            nombre = datos.get("nombre", "?")
            resumen = datos.get("resumen", "")
            self._insertar(f"  ⚙ {nombre}  {resumen}\n", "herramienta")
        elif tipo == "resultado":
            resumen = str(datos.get("resumen", ""))[:220]
            self._insertar(f"    ↳ {resumen}\n", "resultado")
        elif tipo == "texto_stream":
            fragmento = str(datos or "")
            if not fragmento:
                return
            if not self._en_stream:
                self._en_stream = True
                self._stream_acumulado = ""
                self._insertar(
                    f"\n{self.config_obj.nombre_asistente} · {_hora()}\n", "titulo_asistente"
                )
            self._insertar(fragmento, "mensaje")
            self._stream_acumulado += fragmento
        elif tipo == "texto":
            completo = str(datos)
            if self._en_stream:
                # Ya se mostró parte del texto en streaming: añade solo el resto.
                resto = completo[len(self._stream_acumulado):] if completo.startswith(
                    self._stream_acumulado
                ) else ""
                if resto:
                    self._insertar(resto, "mensaje")
                elif not completo.startswith(self._stream_acumulado):
                    self._insertar(completo, "mensaje")
                self._insertar("\n", "mensaje")
                self._en_stream = False
                self._stream_acumulado = ""
            else:
                self._agregar_asistente(completo)
            self._hablar(completo)
        elif tipo == "agente":
            self._mostrar_agente(dict(datos or {}))
        elif tipo == "texto_parcial":
            pass
        elif tipo == "error":
            if self._en_stream:
                self._insertar("\n", "mensaje")
                self._en_stream = False
                self._stream_acumulado = ""
            self._agregar_sistema("")
            self._insertar(f"⚠ {datos}\n", "error")
        elif tipo == "confirmar":
            nombre, resumen, evento, caja = datos
            self._mostrar_confirmacion(nombre, resumen, evento, caja)
        elif tipo == "dictado":
            self.boton_mic.config(state="normal")
            if datos:
                self.entrada.delete("1.0", "end")
                self.entrada.insert("1.0", str(datos))
                self._enviar()
            else:
                self.lbl_estado.config(text="No se entendió nada. Intenta otra vez.")
        elif tipo == "usuario_voz":
            self._agregar_usuario(str(datos))
        elif tipo == "interprete_texto":
            origen, texto, destino, traduccion = datos
            from .interprete import IDIOMAS

            nombre_origen = IDIOMAS.get(origen, {}).get("nombre", origen)
            nombre_destino = IDIOMAS.get(destino, {}).get("nombre", destino)
            self._insertar(f"\n[{nombre_origen}] {texto}\n", "mensaje_usuario")
            self._insertar(f"[{nombre_destino}] {traduccion}\n", "mensaje")
        elif tipo == "pedido_modo":
            self._pedido_modo = dict(datos or {})
        elif tipo == "reunion_texto":
            partes = tuple(datos or ())
            if len(partes) >= 3:
                idioma, texto, origen = partes[0], partes[1], partes[2]
            elif len(partes) >= 2:
                idioma, texto, origen = partes[0], partes[1], "microfono"
            else:
                idioma, texto, origen = "es", "", "microfono"
            etiqueta = "ES" if str(idioma).lower().startswith("es") else "EN"
            if origen == "sistema":
                etiqueta += " · Sistema"
            elif getattr(self, "_reunion_fuente_actual", "microfono") == "ambos":
                etiqueta += " · Micrófono"
            self._insertar(f"\n[{etiqueta} · {_hora()}] {texto}\n", "mensaje_usuario")
        elif tipo == "reunion_fin":
            transcripcion, motivo = datos
            self._reunion = None
            self._reset_ui_modos()
            self._agregar_sistema("Reunión terminada. Preparando el acta en Word…")
            self.lbl_estado.config(text="Generando acta…")
            threading.Thread(
                target=self._generar_acta, args=(transcripcion,), daemon=True
            ).start()
        elif tipo == "reunion_notas":
            datos = dict(datos or {})
            ruta = str(datos.get("ruta") or "")
            error = str(datos.get("error") or "")
            resumen = str(datos.get("resumen") or "")
            self.lbl_estado.config(text="Listo")
            if ruta:
                self._agregar_sistema(f"Acta guardada en: {ruta}")
                self._agregar_asistente(
                    (resumen + "\n\n" if resumen else "")
                    + f"El acta de la reunión quedó en {ruta}."
                )
            if error:
                self._agregar_sistema(error)
        elif tipo == "modo_voz_fin":
            self._bucle_voz = None
            self._interprete = None
            self._reset_ui_modos()
            motivos = {
                "sin_voz": "Dejé de escuchar voz, así que salí del modo manos libres.",
                "frase_parada": "Salí del modo por tu orden.",
                "detenido": "Modo de voz detenido.",
                "error": "Hubo un error y salí del modo de voz.",
            }
            self._agregar_sistema(motivos.get(str(datos), "Modo de voz terminado."))
            self._aplicar_pedido_modo()
        elif tipo == "fin":
            if self._en_stream:
                self._insertar("\n", "mensaje")
                self._en_stream = False
                self._stream_acumulado = ""
            self.ocupado = False
            self._pensando = False
            self.boton_enviar.config(state="normal")
            self.boton_mic.config(state="normal")
            self.entrada.focus_set()
            if not str(self.lbl_estado.cget("text")).startswith("No se entendió"):
                self.lbl_estado.config(text="Listo")
            self._aplicar_pedido_modo()

    def _animar(self) -> None:
        if self._pensando:
            self._contador_pensando = (self._contador_pensando + 1) % 4
            base = str(self.lbl_estado.cget("text")).rstrip(".").rstrip()
            if base in ("Pensando", "Trabajando"):
                self.lbl_estado.config(text=base + "." * (self._contador_pensando + 1))
        self.after(400, self._animar)

    # ------------------------------------------------------------ confirmación
    def _pedir_confirmacion(self, nombre: str, resumen: str) -> bool:
        """Se ejecuta en el hilo de trabajo: delega en la UI y espera la respuesta."""
        evento = threading.Event()
        caja = {"permitir": False}
        self.cola.put(("confirmar", (nombre, resumen, evento, caja)))
        evento.wait(timeout=600)
        return bool(caja["permitir"])

    def _mostrar_confirmacion(self, nombre, resumen, evento, caja) -> None:
        self.lbl_estado.config(text="Esperando tu confirmación…")
        try:
            respuesta = messagebox.askyesno(
                f"{self.config_obj.nombre_asistente} pide permiso",
                f"Herramienta: {nombre}\n\n{resumen}\n\n¿Permitir esta acción?",
                parent=self,
                icon="warning",
            )
        except Exception:  # noqa: BLE001
            respuesta = False
        caja["permitir"] = bool(respuesta)
        evento.set()
        self.lbl_estado.config(text="Pensando…" if self.ocupado else "Listo")
        self.entrada.focus_set()

    # ------------------------------------------------------------ voz
    def motor_voz(self, forzar: bool = False):
        if self._voz is not None and not forzar:
            return self._voz
        if self._voz_fallida and not forzar:
            return None
        try:
            from .voz import crear_motor

            self._voz = crear_motor(self.config_obj)
            if self._voz is None:
                self._voz_fallida = True
                return None
            return self._voz
        except Exception:  # noqa: BLE001
            log.exception("No se pudo crear el motor de voz")
            self._voz_fallida = True
            self._voz = None
            return None

    def _hablar(self, texto: str) -> None:
        if self._modo_voz_activo():
            return  # en manos libres o intérprete, habla el propio bucle
        if not (self.config_obj.voz_activa and self.config_obj.voz_leer_respuestas):
            return
        if not texto.strip():
            return
        motor = self.motor_voz()
        if motor is None:
            return
        try:
            motor.hablar(texto)
        except Exception:  # noqa: BLE001
            log.exception("Fallo al hablar")

    def _alternar_voz(self) -> None:
        self.config_obj.voz_activa = not bool(self.config_obj.voz_activa)
        if not self.config_obj.voz_activa and self._voz is not None:
            try:
                self._voz.detener()
            except Exception:  # noqa: BLE001
                pass
        self.boton_voz.config(text="Voz: sí" if self.config_obj.voz_activa else "Voz: no")
        try:
            self.config_obj.guardar()
        except OSError:
            pass

    # ------------------------------------------------------------ modos de voz
    def _modo_voz_activo(self) -> bool:
        """True si está corriendo manos libres, el intérprete o la reunión."""
        if self._bucle_voz is not None and self._bucle_voz.activo:
            return True
        if self._interprete is not None and self._interprete.activo:
            return True
        if self._reunion is not None and self._reunion.activo:
            return True
        return False

    def _puede_usar_modo_voz(
        self,
        silencioso: bool = False,
        *,
        solo_escucha: bool = False,
        requiere_microfono: bool = True,
    ) -> bool:
        """Comprueba clave, voz, motor y micrófono antes de arrancar un modo.

        Con ``silencioso=True`` (petición natural del asistente) los avisos van al
        chat en vez de abrir ventanas modales. Con ``solo_escucha=True`` (modo
        reunión) no exige voz ni altavoz, porque solo transcribe. Con
        ``requiere_microfono=False`` permite reuniones solo con audio del sistema.
        """

        def avisar(titulo: str, texto: str, icono: str = "info") -> None:
            if silencioso:
                self._agregar_sistema(f"{titulo}: {texto}")
            elif icono == "warning":
                messagebox.showwarning(titulo, texto, parent=self)
            else:
                messagebox.showinfo(titulo, texto, parent=self)

        if not self.config_obj.tiene_clave:
            avisar(
                "Falta la clave API",
                "Para conversar por voz necesito la clave API. Abre Ajustes y pégala.",
            )
            return False
        if not solo_escucha and not self.config_obj.voz_activa:
            avisar("Voz desactivada", "Activa la voz con el botón «Voz» o desde Ajustes.")
            return False
        motor = self.motor_voz()
        if motor is None:
            avisar(
                "Voz no disponible",
                "No se pudo cargar el motor de voz. Revisa logs\\nexo.log.",
                "warning",
            )
            return False
        if requiere_microfono:
            try:
                if not motor.stt_disponible():
                    avisar(
                        "Micrófono",
                        "No hay micrófono disponible o falta el reconocimiento de voz.",
                        "warning",
                    )
                    return False
            except Exception:  # noqa: BLE001
                pass
        if not solo_escucha:
            try:
                if not motor.disponible:
                    avisar(
                        "Altavoz",
                        "No hay ninguna voz para responder. Prueba «Probar voz» en Ajustes.",
                        "warning",
                    )
                    return False
            except Exception:  # noqa: BLE001
                pass
        return True

    def _barra_modo(self, texto: str, accion) -> None:
        """Muestra la franja del modo activo con su botón Detener."""
        self._limpiar_barra_modo()
        marco = tk.Frame(self.barra_modo, bg=PANEL_ALT, padx=12, pady=6)
        marco.pack(fill="x")
        tk.Label(
            marco, text=texto, bg=PANEL_ALT, fg=AVISO, font=(FUENTE, 9), anchor="w",
            justify="left", wraplength=620,
        ).pack(side="left", fill="x", expand=True)
        self._boton(marco, "Detener", accion, ancho=9).pack(side="right")

    def _limpiar_barra_modo(self) -> None:
        for hijo in self.barra_modo.winfo_children():
            hijo.destroy()

    def _alternar_continuo(self) -> None:
        """Activa o desactiva el modo manos libres."""
        if self._modo_voz_activo():
            self._detener_modos()
            return
        if not self._puede_usar_modo_voz():
            return

        from .conversacion import BucleVoz

        motor = self.motor_voz()
        try:
            silencios = int(self.config_obj.get("manos_libres_silencios", 3) or 3)
        except (TypeError, ValueError):
            silencios = 3
        modo_idioma = str(self.config_obj.get("idioma_voz") or "auto")
        idiomas_escucha = ["es", "en"] if modo_idioma == "auto" else None
        bucle = BucleVoz(
            motor,
            self._procesar_turno_voz,
            on_estado=lambda texto: self.emitir("estado", texto),
            on_fin=self._fin_modo_voz,
            idioma=str(self.config_obj.get("idioma", "es") or "es"),
            idiomas=idiomas_escucha,
            max_silencios=max(1, silencios),
            silencio_fin=1.6,
            segundos_max=20.0,
            pausa_eco=0.15,
        )
        if not bucle.iniciar():
            messagebox.showwarning(
                "Manos libres", "No se pudo iniciar el modo manos libres.", parent=self
            )
            return
        self._bucle_voz = bucle
        self.boton_continuo.config(text="Detener", bg=ERROR, activebackground="#ff9a94")
        self.boton_mic.config(state="disabled")
        self._barra_modo(
            "MANOS LIBRES · Habla cuando quieras. Di «adiós» o pulsa Detener para salir.",
            self._detener_modos,
        )
        self._agregar_sistema(
            "Modo manos libres activado: escucharé, responderé en voz alta y volveré a escuchar."
        )

    def _procesar_turno_voz(self, texto: str) -> str:
        """Corre en el hilo del bucle: dicta al agente y va hablando por frases."""
        self.emitir("usuario_voz", texto)
        self.emitir("estado", "Pensando…")

        from .conversacion import HabladorPorFrases

        motor = self.motor_voz()
        hablador = HabladorPorFrases(motor) if motor is not None else None
        estado_hablando = {"dicho": False}

        def al_recibir(fragmento: str) -> None:
            if hablador is None:
                return
            if not estado_hablando["dicho"]:
                estado_hablando["dicho"] = True
                self.emitir("estado", "Hablando…")
            hablador.agregar(fragmento)

        try:
            # Sin tope reducido: si el modelo crea un Word/Excel por voz, el
            # contenido de la herramienta necesita espacio o se corta el JSON.
            respuesta = self.agente.responder(texto, on_delta=al_recibir)
        except Exception:  # noqa: BLE001
            log.exception("Fallo al responder en modo manos libres")
            return "Tuve un problema interno. ¿Puedes repetirlo?"

        if hablador is not None:
            # Respaldo: si el proveedor no entregó fragmentos (sin streaming real),
            # se dice la respuesta completa para no quedarse en silencio.
            if hablador.frases_enviadas == 0 and respuesta:
                hablador.agregar(respuesta)
            hablador.cerrar(esperar=True)
            # Si Nexo pidió cambiar de modo (por ejemplo, pasar a intérprete),
            # se cierra el bucle continuo; la interfaz arrancará el modo pedido.
            if modos.hay_solicitud() and self._bucle_voz is not None:
                self._bucle_voz.detener()
            return ""  # ya se habló por frases; el bucle no debe repetirlo
        return respuesta or "Listo."

    def _iniciar_interprete(self) -> None:
        """Botón «Intérprete»: pregunta los idiomas y activa el modo."""
        if self._modo_voz_activo():
            self._detener_modos()
            return
        if not self._puede_usar_modo_voz():
            return

        from .interprete import IDIOMAS_INTERPRETE

        seleccion = DialogoIdiomas(self, IDIOMAS_INTERPRETE).resultado
        if seleccion is None:
            return
        self._activar_interprete(*seleccion, guardar=True)

    def _activar_interprete(self, idioma_a: str, idioma_b: str, guardar: bool = False) -> bool:
        """Arranca el intérprete sin diálogos (botón o petición natural)."""
        from .interprete import IDIOMAS_INTERPRETE, Interprete

        if idioma_a not in IDIOMAS_INTERPRETE:
            idioma_a = "es"
        if idioma_b not in IDIOMAS_INTERPRETE or idioma_b == idioma_a:
            idioma_b = "en" if idioma_a == "es" else "es"

        if guardar:
            self.config_obj.interprete_a = idioma_a
            self.config_obj.interprete_b = idioma_b
            try:
                self.config_obj.guardar()
            except OSError:
                pass

        interprete = Interprete(
            self.motor_voz(),
            self.config_obj,
            idioma_a=idioma_a,
            idioma_b=idioma_b,
            on_texto=lambda *args: self.emitir("interprete_texto", args),
            on_estado=lambda texto: self.emitir("estado", texto),
            on_fin=self._fin_modo_voz,
        )
        if not interprete.iniciar():
            self._agregar_sistema(
                "No pude iniciar el intérprete. Revisa la clave API y el micrófono."
            )
            return False

        self._interprete = interprete
        nombre_a = IDIOMAS_INTERPRETE[idioma_a]["nombre"]
        nombre_b = IDIOMAS_INTERPRETE[idioma_b]["nombre"]
        self.boton_continuo.config(text="Detener", bg=ERROR, activebackground="#ff9a94")
        self.boton_mic.config(state="disabled")
        self._barra_modo(
            f"INTÉRPRETE {nombre_a} ↔ {nombre_b} · Habla cualquiera de los dos; traduzco en voz "
            "alta. Di «adiós» o pulsa Detener para salir.",
            self._detener_modos,
        )
        self._agregar_sistema(
            f"Modo intérprete activado ({nombre_a} ↔ {nombre_b}). Empiezo escuchando en {nombre_a}."
        )
        return True

    # ------------------------------------------------------------ peticiones del asistente
    def _recibir_pedido_modo(self, pedido: dict) -> None:
        """Callback de `nexo.modos` (puede venir del hilo del agente)."""
        self.cola.put(("pedido_modo", dict(pedido or {})))

    def _aplicar_pedido_modo(self) -> None:
        """Ejecuta la petición pendiente cuando el turno ya terminó."""
        pedido = self._pedido_modo or modos.tomar_solicitud()
        self._pedido_modo = None
        modos.limpiar()
        if not pedido:
            return
        tipo = str(pedido.get("tipo") or "")
        if tipo in ("detener", "detener_interprete", "detener_modo"):
            if self._modo_voz_activo():
                self._detener_modos()
                self._agregar_sistema("Modo de voz detenido, como pediste.")
            return
        if tipo == "interprete":
            if self._modo_voz_activo():
                self._detener_modos()
            if not self._puede_usar_modo_voz(silencioso=True):
                return
            idioma_a = str(pedido.get("idioma_a") or "es")
            idioma_b = str(pedido.get("idioma_b") or "en")
            self._activar_interprete(idioma_a, idioma_b, guardar=True)
            return
        if tipo == "reunion":
            if self._modo_voz_activo():
                self._detener_modos()
            self._iniciar_reunion(
                ruta=str(pedido.get("ruta") or ""),
                fuente=str(pedido.get("fuente") or ""),
                silencioso=True,
            )

    def _iniciar_reunion(self, ruta: str = "", fuente: str = "", silencioso: bool = False) -> bool:
        """Activa el modo reunión: toma apuntes sin responder y luego crea un acta.

        ``fuente``: "microfono", "sistema" (audio del sistema / videollamada) o
        "ambos". Si se omite, usa la preferencia guardada en ``reunion_fuente``.
        """
        from . import audio_sistema
        from .reunion import ModoReunion

        if self._reunion is not None and self._reunion.activo:
            return False
        fuente = str(
            fuente or self.config_obj.get("reunion_fuente") or "microfono"
        ).strip().lower()
        if fuente not in ("microfono", "sistema", "ambos"):
            fuente = "microfono"
        usar_microfono = fuente in ("microfono", "ambos")
        usar_sistema = fuente in ("sistema", "ambos")
        if usar_sistema and not audio_sistema.loopback_disponible():
            self._agregar_sistema(
                "No pude activar el audio del sistema: no encontré una salida de audio WASAPI. "
                "Revisa los altavoces/auriculares de Windows o ejecuta instalar.bat."
            )
            return False
        if not self._puede_usar_modo_voz(
            silencioso=silencioso,
            solo_escucha=True,
            requiere_microfono=usar_microfono,
        ):
            return False
        self._ruta_acta = str(ruta or "").strip()
        self._reunion_fuente_actual = fuente
        motor_microfono = self.motor_voz() if usar_microfono else None
        motor_reconocimiento = motor_microfono or self.motor_voz()
        motor_sistema = (
            audio_sistema.MotorSistema(motor_reconocimiento, self.config_obj)
            if usar_sistema
            else None
        )
        reunion = ModoReunion(
            motor_microfono,
            self.config_obj,
            motor_sistema=motor_sistema,
            on_texto_origen=lambda idioma, texto, origen: self.emitir(
                "reunion_texto", (idioma, texto, origen)
            ),
            on_estado=lambda texto: self.emitir("estado", texto),
            on_fin=self._fin_reunion,
        )
        if not reunion.iniciar():
            self._agregar_sistema(
                "No pude iniciar el modo reunión. Revisa el micrófono o la salida de audio."
            )
            return False
        self._reunion = reunion
        self.boton_continuo.config(text="Detener", bg=ERROR, activebackground="#ff9a94")
        self.boton_mic.config(state="disabled")
        detalle = {
            "microfono": "micrófono",
            "sistema": "audio del sistema",
            "ambos": "micrófono + audio del sistema",
        }[fuente]
        cierre = (
            "Di «terminar reunión» o pulsa Detener"
            if usar_microfono
            else "Pulsa Detener"
        )
        self._barra_modo(
            f"REUNIÓN ({detalle}) · Tomando apuntes en español e inglés. "
            f"Habla cualquiera; no respondo para no interrumpir. {cierre} para generar el acta.",
            self._detener_modos,
        )
        self._agregar_sistema(
            f"Modo reunión activado ({detalle}). Estoy transcribiendo lo que dicen; "
            "al terminar crearé el acta en Word."
        )
        return True

    def _fin_reunion(self, transcripcion: str, motivo: str) -> None:
        """Callback del modo reunión (otro hilo): pasa a la interfaz."""
        self.cola.put(("reunion_fin", (transcripcion, motivo)))

    def _generar_acta(self, transcripcion: str) -> None:
        """Genera el acta con el modelo y la guarda en Word (en segundo plano)."""
        resultado = {"ruta": "", "error": "", "resumen": ""}
        try:
            texto = str(transcripcion or "").strip()
            if not texto:
                resultado["error"] = "No se captó voz durante la reunión; no hay apuntes que guardar."
                self.cola.put(("reunion_notas", resultado))
                return

            acta = ""
            try:
                from .llm import ClienteLLM

                cliente = ClienteLLM(self.config_obj)
                respuesta = cliente.conversar(
                    [
                        {
                            "role": "system",
                            "content": (
                                "Eres un secretario de actas. A partir de la transcripción de una "
                                "reunión (puede tener errores de reconocimiento), redacta un ACTA "
                                "clara en español, en este formato Markdown:\n"
                                "# Acta de reunión\n"
                                "## Datos (fecha y hora)\n"
                                "## Participantes (solo los que se mencionen o se identifiquen)\n"
                                "## Temas tratados\n"
                                "## Acuerdos\n"
                                "## Tareas y responsables (si se mencionan)\n"
                                "## Próximos pasos\n"
                                "No inventes nombres ni acuerdos; si algo no está claro, indícalo. "
                                "Sé concreto y breve. Las líneas marcadas «Sistema» son voces "
                                "que llegan por la computadora (videollamada) y las marcadas "
                                "«Micrófono» son de la sala; úsalas para entender, pero no las "
                                "menciones como etiquetas en el acta."
                            ),
                        },
                        {"role": "user", "content": "Transcripción:\n\n" + texto[:14000]},
                    ],
                    herramientas=None,
                    max_tokens=2500,
                )
                acta = str(respuesta.get("contenido") or "").strip()
            except Exception as exc:  # noqa: BLE001
                log.exception("No se pudo redactar el acta con el modelo")
                resultado["error"] = f"No pude redactar el acta con el modelo ({exc}); guardé la transcripción tal cual."

            contenido = acta or texto
            if not contenido.lstrip().startswith("#"):
                contenido = "# Acta de reunión\n\n" + contenido
            titulo = "Acta de reunión"
            try:
                primera = next(
                    (linea.lstrip("# ").strip() for linea in contenido.splitlines() if linea.strip().startswith("# ")),
                    titulo,
                )
                if primera and primera.lower() not in ("acta de reunion", "acta de reunión"):
                    titulo = primera[:80]
            except Exception:  # noqa: BLE001
                pass

            if self._ruta_acta:
                from . import rutas

                destino = rutas.resolver(self._ruta_acta)
                if destino.suffix.lower() not in (".docx", ".docm"):
                    destino = destino.with_suffix(".docx")
            else:
                import datetime as _dt

                destino = self.config_obj.carpeta_trabajo / (
                    f"Acta_Reunion_{_dt.datetime.now():%Y-%m-%d_%H%M}.docx"
                )
            from .tools.office import word_crear

            respuesta_doc = word_crear(
                ruta=str(destino), titulo=titulo, contenido=contenido, subtitulo="Generada por NexoOffice"
            )
            if str(respuesta_doc).startswith("ERROR"):
                resultado["error"] = str(respuesta_doc)
            else:
                resultado["ruta"] = str(destino)
            if acta:
                resultado["resumen"] = acta[:900]
            else:
                resultado["resumen"] = "Acta guardada con la transcripción literal de la reunión."
        except Exception as exc:  # noqa: BLE001
            log.exception("Falló la generación del acta")
            resultado["error"] = f"No pude generar el acta: {exc}"
        self.cola.put(("reunion_notas", resultado))

    def _fin_modo_voz(self, motivo: str) -> None:
        """Callback del bucle (otro hilo): solo encola el aviso a la interfaz."""
        self.cola.put(("modo_voz_fin", motivo))

    def _detener_modos(self) -> None:
        bucle, interprete, reunion = self._bucle_voz, self._interprete, self._reunion
        self._bucle_voz = None
        self._interprete = None
        self._reunion = None
        for modo in (bucle, interprete, reunion):
            if modo is not None:
                try:
                    modo.detener()
                except Exception:  # noqa: BLE001
                    log.debug("No se pudo detener el modo de voz", exc_info=True)
        self._reset_ui_modos()

    def _reset_ui_modos(self) -> None:
        self.boton_continuo.config(
            text="Manos libres", bg=PANEL_ALT, activebackground=BORDE
        )
        self.boton_mic.config(state="normal")
        self._limpiar_barra_modo()
        self.lbl_estado.config(text="Listo")

    def _escuchar_microfono(self) -> None:
        if self._modo_voz_activo():
            self._agregar_sistema("Ya estás en un modo de voz continuo. Pulsa «Detener» para salir.")
            return
        if self.ocupado:
            return
        if not self.config_obj.voz_activa:
            self._agregar_sistema("La voz está desactivada. Actívala en Ajustes o con el botón «Voz».")
            return
        motor = self.motor_voz()
        if motor is None:
            messagebox.showwarning(
                "Voz no disponible",
                "No se pudo cargar el motor de voz.\nRevisa el registro en logs\\nexo.log.",
                parent=self,
            )
            return
        try:
            if not motor.stt_disponible():
                messagebox.showwarning(
                    "Micrófono",
                    "No hay micrófono disponible o falta el reconocimiento de voz.",
                    parent=self,
                )
                return
        except Exception:  # noqa: BLE001
            pass

        if self._voz is not None:
            try:
                self._voz.detener()
            except Exception:  # noqa: BLE001
                pass

        self.lbl_estado.config(text="Escuchando… habla ahora")
        self.boton_mic.config(state="disabled")

        def tarea():
            texto = ""
            try:
                modo_idioma = str(self.config_obj.get("idioma_voz") or "auto")
                if modo_idioma == "auto" and hasattr(motor, "escuchar_idiomas"):
                    # Reconoce español e inglés a la vez y se queda con la mejor.
                    _idioma, texto = motor.escuchar_idiomas(
                        ["es", "en"], segundos_max=30.0, silencio_fin=2.0
                    )
                else:
                    texto = motor.escuchar(
                        segundos_max=30.0,
                        silencio_fin=2.0,
                        idioma=modo_idioma if modo_idioma in ("es", "en") else None,
                    )
            except Exception:  # noqa: BLE001
                log.exception("Fallo al escuchar")
            self.cola.put(("dictado", texto))

        threading.Thread(target=tarea, daemon=True).start()

    # ------------------------------------------------------------ ajustes / cierre
    def _abrir_ajustes(self) -> None:
        panel = PanelAjustes(self)
        self.wait_window(panel)
        if panel.guardado:
            self._agregar_sistema("Ajustes guardados.")
            if not self.config_obj.tiene_clave:
                self._agregar_sistema("Todavía no hay clave API: no podré conversar hasta que la pongas.")

    def _registrar_listo(self) -> None:
        """Deja constancia de que la ventana se dibujó (lo usa iniciar.bat)."""
        log.info("VENTANA_LISTA")
        try:
            sello = RAIZ / "logs" / "ventana_ok.txt"
            sello.parent.mkdir(parents=True, exist_ok=True)
            sello.write_text(datetime.datetime.now().isoformat(), encoding="utf-8")
        except OSError:
            pass

    def _cerrar(self) -> None:
        for modo in (self._bucle_voz, self._interprete):
            try:
                if modo is not None:
                    modo.detener()
            except Exception:  # noqa: BLE001
                pass
        self._bucle_voz = None
        self._interprete = None
        try:
            if self._voz is not None:
                self._voz.detener()
                self._voz.cerrar()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.config_obj.guardar()
        except OSError:
            pass
        self.destroy()


def iniciar() -> None:
    app = VentanaNexo()
    app.mainloop()
