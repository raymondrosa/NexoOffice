"""Vista de chat con estilo de mensajería claro (parecido a WhatsApp).

Mantiene la API mínima que usaba el antiguo ``tk.Text`` (``get``, ``delete``,
``see``, ``configure(state=...)`` e ``insertar``) para no tocar el resto de la
interfaz, pero dibuja burbujas reales colocadas sobre el lienzo: así se ve la
imagen de fondo elegida en Ajustes.
"""

from __future__ import annotations

import logging
import tkinter as tk
from typing import Optional

log = logging.getLogger(__name__)


class ChatView(tk.Frame):
    """Chat con burbujas, colores claros y fondo de imagen opcional."""

    def __init__(
        self,
        maestro,
        *,
        fondo: str = "#efeae2",
        color_usuario: str = "#d9fdd3",
        color_asistente: str = "#ffffff",
        color_error: str = "#fdecea",
        color_texto: str = "#111b21",
        color_tenue: str = "#667781",
        fuente: str = "Segoe UI",
        tamanio: int = 10,
        fondo_imagen: str = "",
        **kw,
    ):
        super().__init__(maestro, bg=fondo, **kw)
        self._fondo = fondo
        self._color_usuario = color_usuario
        self._color_asistente = color_asistente
        self._color_error = color_error
        self._color_texto = color_texto
        self._color_tenue = color_tenue
        self._fuente = fuente
        self._tamanio = max(8, int(tamanio))

        self._lienzo = tk.Canvas(self, bg=fondo, highlightthickness=0, bd=0)
        self._barra = tk.Scrollbar(self, orient="vertical", command=self._lienzo.yview)
        self._lienzo.configure(yscrollcommand=self._barra.set)
        self._barra.pack(side="right", fill="y")
        self._lienzo.pack(side="left", fill="both", expand=True)
        self._lienzo.bind("<Configure>", self._al_redimensionar)

        self._items: list[dict] = []
        self._texto_plano = ""
        self._imagen_fondo: Optional[tk.PhotoImage] = None
        self._original_fondo = None
        self._ruta_fondo = ""
        self._tarea_fondo = None
        self._ancho = 700

        if fondo_imagen:
            self.set_fondo(fondo_imagen)

    # ------------------------------------------------------------------
    # API compatible con el antiguo tk.Text
    # ------------------------------------------------------------------
    def get(self, *args) -> str:  # noqa: ARG002 - misma firma que Text
        return self._texto_plano

    def delete(self, *args) -> None:  # noqa: ARG002
        self.limpiar()

    def see(self, *args) -> None:  # noqa: ARG002
        self._al_final()

    def tag_configure(self, *args, **kwargs) -> None:  # noqa: ARG002
        """El estilo va por burbujas; se ignora para compatibilidad."""

    def yview(self, *args):
        return self._lienzo.yview(*args)

    def configure(self, cnf=None, **kw):  # noqa: D401 - compatibilidad con Tk
        for clave in ("state",):
            kw.pop(clave, None)
        for clave in ("bg", "background"):
            if clave in kw:
                self._fondo = kw.pop(clave)
                self._lienzo.configure(bg=self._fondo)
        if cnf is not None or kw:
            return super().configure(cnf, **kw)
        return super().configure()

    def insert(self, *args, **kwargs) -> None:  # noqa: ARG002
        """Compatibilidad: ``insert("end", texto, etiquetas)``."""
        if len(args) >= 2:
            self.insertar(str(args[1]), str(args[2]) if len(args) > 2 else "mensaje")

    # ------------------------------------------------------------------
    # API propia
    # ------------------------------------------------------------------
    def insertar(self, texto: str, etiqueta: str = "mensaje") -> None:
        """Añade texto al chat (burbuja, línea de sistema o aviso)."""
        limpio = str(texto or "")
        if not limpio:
            return
        etiqueta = str(etiqueta or "mensaje")
        self._texto_plano += limpio

        if etiqueta in ("titulo_usuario", "titulo_asistente"):
            return  # la burbuja ya indica quién habla

        if etiqueta in ("herramienta", "resultado"):
            self._linea(limpio.strip())
            return

        if etiqueta == "sistema":
            self._linea(limpio.strip(), cursiva=True)
            return

        if etiqueta == "error":
            self._burbuja("error", limpio)
            return

        rol = "usuario" if etiqueta == "mensaje_usuario" else "asistente"
        ultimo = self._items[-1] if self._items else None
        if ultimo and ultimo["rol"] == rol:
            ultimo["texto"] += limpio
            ultimo["label"].configure(text=ultimo["texto"].strip())
            self._programar_reubicar()
            self._al_final()
        else:
            self._burbuja(rol, limpio.strip())

    def limpiar(self) -> None:
        for item in self._items:
            try:
                if item.get("marco") is not None:
                    item["marco"].destroy()
                if item.get("win"):
                    self._lienzo.delete(item["win"])
                if item.get("item"):
                    self._lienzo.delete(item["item"])
            except tk.TclError:
                pass
        self._items.clear()
        self._texto_plano = ""
        self._lienzo.configure(scrollregion=(0, 0, 0, 0))
        self._lienzo.yview_moveto(0.0)

    def set_fondo(self, ruta: str) -> None:
        """Cambia la imagen de fondo ("" = color plano)."""
        self._ruta_fondo = str(ruta or "").strip()
        if not self._ruta_fondo:
            self._borrar_fondo()
            return
        try:
            from PIL import Image
        except Exception:  # noqa: BLE001
            log.debug("PIL no está disponible; sin fondo de imagen")
            return
        try:
            self._original_fondo = Image.open(self._ruta_fondo).convert("RGB")
        except Exception as exc:  # noqa: BLE001
            log.warning("No se pudo abrir la imagen de fondo: %s", exc)
            self._original_fondo = None
            self._borrar_fondo()
            return
        self._programar_fondo()

    # ------------------------------------------------------------------
    def _borrar_fondo(self) -> None:
        self._lienzo.delete("fondo")
        self._imagen_fondo = None

    def _programar_fondo(self) -> None:
        if self._tarea_fondo is not None:
            try:
                self.after_cancel(self._tarea_fondo)
            except tk.TclError:
                pass
        self._tarea_fondo = self.after(150, self._pintar_fondo)

    def _pintar_fondo(self) -> None:
        self._tarea_fondo = None
        if self._original_fondo is None:
            return
        try:
            from PIL import ImageTk
        except Exception:  # noqa: BLE001
            return
        ancho = max(200, self._lienzo.winfo_width())
        alto = max(200, self._lienzo.winfo_height())
        imagen = self._original_fondo.copy()
        # Recorte tipo «cover»: cubre todo el lienzo sin deformar.
        factor = max(ancho / imagen.width, alto / imagen.height)
        nueva = (max(1, int(imagen.width * factor)), max(1, int(imagen.height * factor)))
        imagen = imagen.resize(nueva)
        izquierda = max(0, (imagen.width - ancho) // 2)
        arriba = max(0, (imagen.height - alto) // 2)
        imagen = imagen.crop((izquierda, arriba, izquierda + ancho, arriba + alto))
        self._imagen_fondo = ImageTk.PhotoImage(imagen)
        self._lienzo.delete("fondo")
        self._lienzo.create_image(0, 0, image=self._imagen_fondo, anchor="nw", tags="fondo")
        self._lienzo.tag_lower("fondo")

    def _ancho_texto(self) -> int:
        return max(220, int(self._ancho * 0.72))

    def _programar_reubicar(self) -> None:
        if getattr(self, "_tarea_reubicar", None) is None:
            self._tarea_reubicar = self.after_idle(self._reubicar)

    def _al_redimensionar(self, evento) -> None:
        self._ancho = max(320, int(evento.width))
        for item in self._items:
            etiqueta = item.get("label")
            if etiqueta is None:
                continue
            try:
                etiqueta.configure(wraplength=self._ancho_texto())
            except tk.TclError:
                pass
        if self._original_fondo is not None:
            self._programar_fondo()
        self._programar_reubicar()

    def _reubicar(self) -> None:
        self._tarea_reubicar = None
        ancho = max(320, self._lienzo.winfo_width())
        self._ancho = ancho
        margen = 12
        y = 10
        for item in self._items:
            if item.get("tipo") == "texto":
                elemento = item.get("item")
                if not elemento:
                    continue
                try:
                    self._lienzo.coords(elemento, margen, y)
                    self._lienzo.itemconfigure(elemento, width=self._ancho_texto())
                    caja = self._lienzo.bbox(elemento) or (margen, y, margen + 80, y + 16)
                except tk.TclError:
                    continue
                este_ancho = max(40, caja[2] - caja[0])
                x = max(margen, (ancho - este_ancho) // 2)
                self._lienzo.coords(elemento, x, y)
                y += max(16, caja[3] - caja[1]) + 6
                continue

            marco = item.get("marco")
            etiqueta = item.get("label")
            if marco is None or etiqueta is None:
                continue
            try:
                etiqueta.configure(wraplength=self._ancho_texto())
                marco.update_idletasks()
                alto = max(20, marco.winfo_reqheight())
                este_ancho = max(60, marco.winfo_reqwidth())
            except tk.TclError:
                continue
            if item["rol"] == "usuario":
                x = max(margen, ancho - este_ancho - margen)
            elif item["rol"] == "sistema":
                x = max(margen, (ancho - este_ancho) // 2)
            else:
                x = margen
            ventana = item.get("win")
            if ventana:
                self._lienzo.coords(ventana, x, y)
            else:
                item["win"] = self._lienzo.create_window(x, y, window=marco, anchor="nw")
            y += alto + 8
        self._lienzo.configure(scrollregion=(0, 0, ancho, max(y + 6, 10)))

    def _al_final(self) -> None:
        try:
            self._programar_reubicar()
            self.update_idletasks()
            self._reubicar()
            self._lienzo.yview_moveto(1.0)
        except tk.TclError:
            pass

    def set_fuente(self, fuente: str, tamanio: int) -> None:
        """Cambia la tipografía del chat y redibuja los mensajes existentes."""
        self._fuente = str(fuente or "").strip() or self._fuente
        try:
            self._tamanio = max(8, int(tamanio))
        except (TypeError, ValueError):
            pass
        tamano_linea = max(8, self._tamanio - 2)
        for item in self._items:
            try:
                if item.get("label") is not None:
                    item["label"].configure(font=(self._fuente, self._tamanio))
                elif item.get("item") is not None:
                    estilo = "italic" if item.get("cursiva") else "normal"
                    self._lienzo.itemconfigure(
                        item["item"], font=(self._fuente, tamano_linea, estilo)
                    )
            except tk.TclError:
                continue
        self._programar_reubicar()
        self._al_final()

    def _burbuja(self, rol: str, texto: str) -> None:
        colores = {
            "usuario": self._color_usuario,
            "asistente": self._color_asistente,
            "error": self._color_error,
        }
        color = colores.get(rol, self._color_asistente)
        marco = tk.Frame(
            self._lienzo,
            bg=color,
            padx=12,
            pady=8,
            highlightthickness=1,
            highlightbackground="#dfe3e6",
        )
        etiqueta = tk.Label(
            marco,
            text=texto,
            bg=color,
            fg="#a61b1b" if rol == "error" else self._color_texto,
            font=(self._fuente, self._tamanio),
            justify="left",
            anchor="nw",
            wraplength=self._ancho_texto(),
        )
        etiqueta.pack(anchor="w")
        self._items.append(
            {"rol": rol, "texto": texto, "marco": marco, "label": etiqueta, "win": None}
        )
        self._programar_reubicar()
        self._al_final()

    def _linea(self, texto: str, cursiva: bool = False) -> None:
        """Texto suelto sobre el fondo (herramientas, resultados, sistema)."""
        if not texto:
            return
        tamano_linea = max(8, self._tamanio - 2)
        elemento = self._lienzo.create_text(
            16,
            10,
            text=texto,
            anchor="nw",
            fill=self._color_tenue,
            font=(self._fuente, tamano_linea, "italic" if cursiva else "normal"),
            width=self._ancho_texto(),
        )
        self._items.append(
            {
                "rol": "sistema",
                "tipo": "texto",
                "texto": texto,
                "item": elemento,
                "cursiva": bool(cursiva),
            }
        )
        self._programar_reubicar()
        self._al_final()
