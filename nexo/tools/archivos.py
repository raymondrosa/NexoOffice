"""Herramientas de archivos y carpetas."""

from __future__ import annotations

import ctypes
import importlib
import logging
import os
import shutil
from ctypes import wintypes
from pathlib import Path

from .. import rutas
from ..registry import herramienta, params

log = logging.getLogger(__name__)

MAX_LECTURA = 20000
LECTORES_OFFICE = {".docx": "word_leer", ".xlsx": "excel_leer", ".pptx": "ppt_leer"}


# ----------------------------------------------------------------------
def _enviar_a_papelera(ruta: Path) -> bool:
    """Mueve a la Papelera de reciclaje de Windows (reversible)."""

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND),
            ("wFunc", wintypes.UINT),
            ("pFrom", ctypes.c_wchar_p),
            ("pTo", ctypes.c_wchar_p),
            ("fFlags", ctypes.c_uint16),
            ("fAnyOperationsAborted", wintypes.BOOL),
            ("hNameMappings", ctypes.c_void_p),
            ("lpszProgressTitle", ctypes.c_wchar_p),
        ]

    try:
        op = SHFILEOPSTRUCTW()
        op.wFunc = 3  # FO_DELETE
        op.pFrom = str(ruta) + "\0"
        op.fFlags = 0x40 | 0x10 | 0x04  # ALLOWUNDO | NOCONFIRMATION | SILENT
        resultado = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        return resultado == 0 and not op.fAnyOperationsAborted
    except Exception as exc:  # noqa: BLE001
        log.warning("No se pudo usar la papelera: %s", exc)
        return False


def _leer_texto(ruta: Path, max_caracteres: int) -> tuple[str, bool]:
    datos = ruta.read_bytes()[: max(max_caracteres * 4, 65536)]
    if b"\x00" in datos[:4096]:
        raise ValueError("el archivo parece binario, no texto")
    for codificacion in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return datos.decode(codificacion), False
        except UnicodeDecodeError:
            continue
    return datos.decode("utf-8", errors="replace"), False


def _paginas_pedidas(total: int, paginas) -> list[int] | None:
    """Convierte «1-3,5» en [1, 2, 3, 5]; None si no se pidió un rango."""
    texto = str(paginas or "").strip()
    if not texto:
        return None
    elegidas: set[int] = set()
    for trozo in texto.replace(";", ",").split(","):
        trozo = trozo.strip()
        if not trozo:
            continue
        try:
            if "-" in trozo:
                inicio, fin = (int(parte) for parte in trozo.split("-", 1))
                if inicio > fin:
                    inicio, fin = fin, inicio
                elegidas.update(range(max(1, inicio), min(total, fin) + 1))
            else:
                numero = int(trozo)
                if 1 <= numero <= total:
                    elegidas.add(numero)
        except ValueError:
            raise ValueError(
                f"rango de páginas inválido «{trozo}». Usa por ejemplo «1-3» o «2,5»."
            ) from None
    if not elegidas:
        raise ValueError(f"no hay páginas válidas en «{texto}» (el PDF tiene {total}).")
    return sorted(elegidas)[:12]


def _leer_pdf(archivo: Path, limite: int, paginas="") -> str:
    """Extrae texto de un PDF por páginas; si está escaneado, intenta OCR."""
    lector = None
    for modulo in ("pypdf", "PyPDF2"):
        try:
            lector = importlib.import_module(modulo)
            break
        except ImportError:
            continue
    if lector is None:
        return (
            "ERROR: para leer PDF falta la librería «pypdf». Ejecuta instalar.bat "
            "o `pip install pypdf` en el entorno de Nexo."
        )

    try:
        pdf = lector.PdfReader(str(archivo))
        if getattr(pdf, "is_encrypted", False):
            try:
                pdf.decrypt("")
            except Exception:  # noqa: BLE001
                return "ERROR: el PDF está protegido con contraseña; no puedo leerlo."
        total = len(pdf.pages)
        try:
            seleccion = _paginas_pedidas(total, paginas)
        except ValueError as exc:
            return f"ERROR: {exc}"
        if seleccion is None:
            # PDF grande: no volcar cientos de páginas; se leen las primeras.
            if total > 8:
                seleccion = list(range(1, min(6, total) + 1))
            else:
                seleccion = list(range(1, total + 1))

        bloques: list[str] = []
        acumulado = 0
        leidas: list[int] = []
        for numero in seleccion:
            try:
                texto = pdf.pages[numero - 1].extract_text() or ""
            except Exception:  # noqa: BLE001 - una página rara no corta el resto
                log.debug("No se pudo extraer la página %d", numero, exc_info=True)
                continue
            texto = texto.strip()
            if not texto:
                continue
            bloque = f"--- Página {numero} ---\n{texto}"
            if bloques and acumulado + len(bloque) > limite:
                # Mejor devolver páginas completas que una página a medias.
                break
            if not bloques and len(bloque) > limite:
                bloque = bloque[:limite]
            bloques.append(bloque)
            leidas.append(numero)
            acumulado += len(bloque)
            if acumulado >= limite:
                break
    except Exception as exc:  # noqa: BLE001
        return f"ERROR al leer el PDF: {exc}"

    if not bloques:
        from .. import ocr

        if ocr.hay_ocr():
            texto_ocr = ocr.ocr_pdf(archivo, limite=limite, paginas=seleccion)
            if texto_ocr:
                return (
                    f"PDF: {archivo} ({total} páginas, escaneado)\n\n"
                    "Texto obtenido con OCR (puede tener pequeños errores):\n\n"
                    f"{texto_ocr}"
                )
        return (
            f"El PDF «{archivo.name}» no tiene texto seleccionable (parece escaneado, "
            "solo imágenes) y el OCR no pudo leerlo. Pide al usuario una versión con "
            "texto u OCR."
        )

    cuerpo = "\n\n".join(bloques)
    nota = ""
    if len(cuerpo) > limite:
        nota = f"\n\n[... PDF recortado: se muestran {limite} de {len(cuerpo)} caracteres]"
        cuerpo = cuerpo[:limite]
    leidas_txt = ", ".join(str(numero) for numero in leidas) if leidas else "ninguna"
    pendientes = [numero for numero in range(1, total + 1) if numero not in leidas]
    if pendientes:
        siguientes = f"{pendientes[0]}-{pendientes[min(5, len(pendientes) - 1)]}"
        nota += (
            f"\n\n[Páginas incluidas: {leidas_txt} de {total}. Si necesitas más, "
            f"llama con paginas='{siguientes}' o sube max_caracteres (hasta 60000). "
            "NO repitas la misma llamada.]"
        )
    return f"PDF: {archivo} ({total} páginas)\n\n{cuerpo}{nota}"


EXTENSIONES_IMAGEN = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".tif", ".tiff"}


def _leer_imagen(archivo: Path, limite: int) -> str:
    """Lee el texto de una imagen (OCR nativo de Windows)."""
    from .. import ocr

    cabecera = f"Imagen: {archivo}\n\n"
    if not ocr.hay_ocr():
        return (
            "ERROR: el OCR no está disponible en este equipo. Hay que instalar el "
            "reconocimiento de Windows (winsdk) y ejecutar instalar.bat."
        )
    texto = ocr.ocr_imagen(archivo)
    if not texto:
        return (
            cabecera
            + "No se reconoció texto en la imagen (puede ser una foto sin texto). "
            "Si quieres una descripción visual, pídele «describe esta imagen»."
        )
    if len(texto) > limite:
        texto = texto[:limite] + "\n\n[... recortado]"
    return f"{cabecera}Texto reconocido (OCR):\n\n{texto}"


# ----------------------------------------------------------------------
@herramienta(
    nombre="listar_carpeta",
    descripcion=(
        "Lista el contenido de una carpeta (archivos y subcarpetas con tamaño y fecha). "
        "Si no se indica ruta, usa la carpeta de trabajo."
    ),
    parametros=params(
        {
            "ruta": {"type": "string", "description": "Carpeta a listar. Vacío = carpeta de trabajo."},
            "patron": {"type": "string", "description": "Filtro opcional, ej. '*.xlsx'."},
            "max_entradas": {"type": "integer", "description": "Máximo de entradas (por defecto 200)."},
        }
    ),
)
def listar_carpeta(ruta: str = "", patron: str = "", max_entradas: int = 200) -> str:
    destino = rutas.resolver(ruta)
    if not destino.exists():
        return f"ERROR: la carpeta no existe: {destino}"
    if not destino.is_dir():
        return f"ERROR: no es una carpeta: {destino}"

    limite = max(1, min(int(max_entradas or 200), 1000))
    try:
        entradas = sorted(
            destino.glob(patron or "*"),
            key=lambda p: (not p.is_dir(), p.name.lower()),
        )
    except (OSError, ValueError) as exc:
        return f"ERROR al listar {destino}: {exc}"
    entradas = [e for e in entradas if not e.name.startswith("~$")]

    lineas = [f"Carpeta: {destino}"]
    if patron:
        lineas[0] += f"  (filtro: {patron})"
    carpetas = [e for e in entradas if e.is_dir()]
    archivos = [e for e in entradas if e.is_file()]
    lineas.append(f"{len(carpetas)} carpeta(s) y {len(archivos)} archivo(s):")
    for e in entradas[:limite]:
        try:
            if e.is_dir():
                lineas.append(f"  [DIR] {e.name}")
            else:
                est = e.stat()
                fecha = e.stat().st_mtime
                import datetime

                cuando = datetime.datetime.fromtimestamp(fecha).strftime("%Y-%m-%d %H:%M")
                lineas.append(f"  {rutas.tamano_legible(est.st_size):>10}  {cuando}  {e.name}")
        except OSError:
            lineas.append(f"  ???  {e.name}")
    if len(entradas) > limite:
        lineas.append(f"  ... y {len(entradas) - limite} entrada(s) más.")
    return "\n".join(lineas)


@herramienta(
    nombre="leer_archivo",
    descripcion=(
        "Lee un archivo: texto, Word (.docx), Excel (.xlsx), PowerPoint (.pptx), PDF "
        "(.pdf) e imágenes (OCR). Para PDF grandes usa paginas='1-6'."
    ),
    parametros=params(
        {
            "ruta": {"type": "string", "description": "Ruta del archivo a leer."},
            "max_caracteres": {
                "type": "integer",
                "description": "Cuántos caracteres devolver como máximo (por defecto 20000).",
            },
            "paginas": {
                "type": "string",
                "description": "Solo PDF: páginas a leer, ej. '1-6' o '7,9'. Vacío = primeras páginas.",
            },
        },
        requeridos=["ruta"],
    ),
)
def leer_archivo(ruta: str, max_caracteres: int = MAX_LECTURA, paginas: str = "") -> str:
    archivo = rutas.resolver(ruta)
    if not archivo.exists():
        return f"ERROR: no existe el archivo: {archivo}"
    if archivo.is_dir():
        return f"ERROR: «{archivo}» es una carpeta. Usa listar_carpeta."

    extension = archivo.suffix.lower()
    limite = max(500, min(int(max_caracteres or MAX_LECTURA), 60000))

    if extension in LECTORES_OFFICE:
        from .. import registry

        lector = registry.obtener(LECTORES_OFFICE[extension])
        if lector is not None:
            return registry.ejecutar(LECTORES_OFFICE[extension], {"ruta": str(archivo)})

    if extension == ".pdf":
        return _leer_pdf(archivo, limite, paginas)

    if extension in EXTENSIONES_IMAGEN:
        return _leer_imagen(archivo, limite)

    try:
        texto, _ = _leer_texto(archivo, limite)
    except (OSError, ValueError) as exc:
        return f"ERROR al leer {archivo.name}: {exc}"

    nota = ""
    if len(texto) > limite:
        nota = f"\n\n[... archivo recortado: se muestran {limite} de {len(texto)} caracteres]"
        texto = texto[:limite]
    return f"Archivo: {archivo}\n\n{texto}{nota}"


@herramienta(
    nombre="escribir_archivo",
    descripcion=(
        "Crea o sobrescribe un archivo de texto (txt, md, csv, json, py, html, etc.). "
        "El usuario verá una confirmación antes de escribir."
    ),
    parametros=params(
        {
            "ruta": {"type": "string", "description": "Ruta del archivo a escribir."},
            "contenido": {"type": "string", "description": "Texto completo a escribir."},
            "sobrescribir": {
                "type": "boolean",
                "description": "true para reemplazar si ya existe. Por defecto false (crea una copia).",
            },
        },
        requeridos=["ruta", "contenido"],
    ),
    confirmar=True,
    descripcion_confirmacion="Se va a escribir el archivo:\n{ruta}",
)
def escribir_archivo(ruta: str, contenido: str, sobrescribir: bool = False) -> str:
    destino = rutas.resolver(ruta)
    if destino.is_dir():
        return f"ERROR: «{destino}» es una carpeta, no un archivo."
    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.exists() and not sobrescribir:
        destino = rutas.sin_sobrescribir(destino)
    try:
        destino.write_text(contenido or "", encoding="utf-8")
    except OSError as exc:
        return f"ERROR al escribir: {exc}"
    lineas = (contenido or "").count("\n") + 1
    return f"Listo. Archivo guardado: {destino} ({lineas} líneas)."


@herramienta(
    nombre="crear_carpeta",
    descripcion="Crea una carpeta (y sus padres si hacen falta).",
    parametros=params({"ruta": {"type": "string", "description": "Ruta de la carpeta."}}, ["ruta"]),
)
def crear_carpeta(ruta: str) -> str:
    destino = rutas.resolver(ruta)
    try:
        destino.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return f"ERROR al crear la carpeta: {exc}"
    return f"Listo. Carpeta disponible: {destino}"


@herramienta(
    nombre="copiar_archivo",
    descripcion="Copia un archivo o carpeta a otra ubicación.",
    parametros=params(
        {
            "origen": {"type": "string", "description": "Archivo o carpeta de origen."},
            "destino": {
                "type": "string",
                "description": "Ruta de destino (archivo, o carpeta donde copiar).",
            },
        },
        ["origen", "destino"],
    ),
)
def copiar_archivo(origen: str, destino: str) -> str:
    fuente = rutas.resolver(origen)
    if not fuente.exists():
        return f"ERROR: no existe el origen: {fuente}"
    objetivo = rutas.resolver(destino)
    if objetivo.is_dir() or destino.strip().endswith(("\\", "/")):
        objetivo = objetivo / fuente.name
    objetivo = rutas.sin_sobrescribir(objetivo)
    objetivo.parent.mkdir(parents=True, exist_ok=True)
    try:
        if fuente.is_dir():
            shutil.copytree(fuente, objetivo)
        else:
            shutil.copy2(fuente, objetivo)
    except (OSError, shutil.Error) as exc:
        return f"ERROR al copiar: {exc}"
    return f"Listo. Copiado a: {objetivo}"


@herramienta(
    nombre="mover_archivo",
    descripcion="Mueve o renombra un archivo o carpeta.",
    parametros=params(
        {
            "origen": {"type": "string", "description": "Archivo o carpeta a mover."},
            "destino": {"type": "string", "description": "Nueva ruta o carpeta de destino."},
        },
        ["origen", "destino"],
    ),
    confirmar=True,
    descripcion_confirmacion="Se va a mover/renombrar:\n{origen}  ->  {destino}",
)
def mover_archivo(origen: str, destino: str) -> str:
    fuente = rutas.resolver(origen)
    if not fuente.exists():
        return f"ERROR: no existe el origen: {fuente}"
    objetivo = rutas.resolver(destino)
    if objetivo.is_dir() or destino.strip().endswith(("\\", "/")):
        objetivo = objetivo / fuente.name
    if objetivo.exists():
        return f"ERROR: el destino ya existe: {objetivo}"
    objetivo.parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.move(str(fuente), str(objetivo))
    except (OSError, shutil.Error) as exc:
        return f"ERROR al mover: {exc}"
    return f"Listo. Movido a: {objetivo}"


@herramienta(
    nombre="eliminar_archivo",
    descripcion=(
        "Elimina un archivo o carpeta enviándolo a la Papelera de reciclaje de Windows "
        "(se puede recuperar)."
    ),
    parametros=params(
        {"ruta": {"type": "string", "description": "Archivo o carpeta a eliminar."}},
        ["ruta"],
    ),
    confirmar=True,
    descripcion_confirmacion="Se enviará a la PAPELERA DE RECICLAJE:\n{ruta}",
)
def eliminar_archivo(ruta: str) -> str:
    destino = rutas.resolver(ruta)
    if not destino.exists():
        return f"ERROR: no existe: {destino}"
    if _enviar_a_papelera(destino):
        return f"Listo. Enviado a la Papelera de reciclaje: {destino}"
    try:
        if destino.is_dir():
            shutil.rmtree(destino)
        else:
            os.remove(destino)
    except OSError as exc:
        return f"ERROR al eliminar: {exc}"
    return f"Advertencia: se eliminó de forma permanente (no se pudo usar la Papelera): {destino}"


@herramienta(
    nombre="buscar_archivos",
    descripcion=(
        "Busca archivos por nombre o patrón dentro de una carpeta y sus subcarpetas. "
        "Ejemplo de patrón: 'informe*.docx' o '*.pdf'."
    ),
    parametros=params(
        {
            "patron": {"type": "string", "description": "Patrón de búsqueda, ej. '*.pdf'."},
            "ruta": {"type": "string", "description": "Carpeta donde buscar. Vacío = carpeta de trabajo."},
            "max_resultados": {"type": "integer", "description": "Máximo de coincidencias (por defecto 60)."},
        },
        ["patron"],
    ),
)
def buscar_archivos(patron: str, ruta: str = "", max_resultados: int = 60) -> str:
    base = rutas.resolver(ruta)
    if not base.exists():
        return f"ERROR: la carpeta no existe: {base}"
    limite = max(1, min(int(max_resultados or 60), 300))
    encontrados = []
    try:
        for p in base.rglob(patron or "*"):
            if p.is_file():
                encontrados.append(p)
                if len(encontrados) >= limite:
                    break
    except (OSError, ValueError) as exc:
        return f"ERROR en la búsqueda: {exc}"
    if not encontrados:
        return f"No se encontraron archivos con el patrón «{patron}» en {base}."
    lineas = [f"{len(encontrados)} coincidencia(s) para «{patron}» en {base}:"]
    for p in encontrados:
        try:
            lineas.append(f"  {p}  ({rutas.tamano_legible(p.stat().st_size)})")
        except OSError:
            lineas.append(f"  {p}")
    return "\n".join(lineas)


@herramienta(
    nombre="abrir_archivo",
    descripcion=(
        "Abre un archivo o carpeta con la aplicación predeterminada de Windows "
        "(por ejemplo un .docx en Word o un .pdf en el visor)."
    ),
    parametros=params({"ruta": {"type": "string", "description": "Ruta a abrir."}}, ["ruta"]),
)
def abrir_archivo(ruta: str) -> str:
    destino = rutas.resolver(ruta)
    if not destino.exists():
        return f"ERROR: no existe: {destino}"
    try:
        os.startfile(str(destino))  # type: ignore[attr-defined]
    except OSError as exc:
        return f"ERROR al abrir: {exc}"
    return f"Listo. Abriendo: {destino}"
