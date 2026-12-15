"""Herramientas de Office (Word, Excel y PowerPoint) del asistente Nexo.

Diseño:
  * Crear, leer y editar con librerías puras (python-docx, openpyxl,
    python-pptx): son rápidas y no roban el foco de la ventana.
  * COM (pywin32) se usa SOLO para `pdf_convertir`, que necesita la
    aplicación real de Office.
  * Todos los imports de terceros están protegidos: importar este módulo
    nunca lanza excepciones; las herramientas afectadas devuelven
    ``"ERROR: falta la librería ..."`` si falta su dependencia.
  * Cada herramienta devuelve siempre un ``str`` con una observación corta
    en español, pensada para que el modelo decida el siguiente paso.
  * No se usa ``print()``; los detalles van a ``logging``.
"""

from __future__ import annotations

import datetime
import logging
import os
import re
from pathlib import Path
from typing import Any, Iterable, Optional

from nexo.registry import herramienta, params

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Dependencias opcionales
# ---------------------------------------------------------------------------

try:  # Word
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    _DOCX_DISPONIBLE = True
    _DOCX_ERROR = ""
except Exception as exc:  # noqa: BLE001 - una dependencia rota no debe tumbar el asistente
    Document = None  # type: ignore[assignment]
    WD_ALIGN_PARAGRAPH = None  # type: ignore[assignment]
    qn = None  # type: ignore[assignment]
    Pt = None  # type: ignore[assignment]
    RGBColor = None  # type: ignore[assignment]
    _DOCX_DISPONIBLE = False
    _DOCX_ERROR = f"{type(exc).__name__}: {exc}"

try:  # Excel
    import openpyxl
    from openpyxl import Workbook, load_workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    _OPENPYXL_DISPONIBLE = True
    _OPENPYXL_ERROR = ""
except Exception as exc:  # noqa: BLE001
    openpyxl = None  # type: ignore[assignment]
    Workbook = None  # type: ignore[assignment]
    load_workbook = None  # type: ignore[assignment]
    Alignment = None  # type: ignore[assignment]
    Font = None  # type: ignore[assignment]
    PatternFill = None  # type: ignore[assignment]
    get_column_letter = None  # type: ignore[assignment]
    _OPENPYXL_DISPONIBLE = False
    _OPENPYXL_ERROR = f"{type(exc).__name__}: {exc}"

try:  # PowerPoint
    from pptx import Presentation
    from pptx.dml.color import RGBColor as PptxRGBColor
    from pptx.enum.shapes import MSO_SHAPE, PP_PLACEHOLDER
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Inches, Pt as PptxPt

    _PPTX_DISPONIBLE = True
    _PPTX_ERROR = ""
except Exception as exc:  # noqa: BLE001
    Presentation = None  # type: ignore[assignment]
    PptxRGBColor = None  # type: ignore[assignment]
    MSO_SHAPE = None  # type: ignore[assignment]
    PP_PLACEHOLDER = None  # type: ignore[assignment]
    MSO_ANCHOR = None  # type: ignore[assignment]
    PP_ALIGN = None  # type: ignore[assignment]
    Inches = None  # type: ignore[assignment]
    PptxPt = None  # type: ignore[assignment]
    _PPTX_DISPONIBLE = False
    _PPTX_ERROR = f"{type(exc).__name__}: {exc}"


# ---------------------------------------------------------------------------
# Comprobación de dependencias
# ---------------------------------------------------------------------------


def _sin_docx() -> str:
    log.warning("Herramienta de Word sin python-docx: %s", _DOCX_ERROR)
    return (
        "ERROR: falta la librería python-docx (necesaria para Word). "
        f"Instálala con: pip install python-docx. Detalle: {_DOCX_ERROR}"
    )


def _sin_openpyxl() -> str:
    log.warning("Herramienta de Excel sin openpyxl: %s", _OPENPYXL_ERROR)
    return (
        "ERROR: falta la librería openpyxl (necesaria para Excel). "
        f"Instálala con: pip install openpyxl. Detalle: {_OPENPYXL_ERROR}"
    )


def _sin_pptx() -> str:
    log.warning("Herramienta de PowerPoint sin python-pptx: %s", _PPTX_ERROR)
    return (
        "ERROR: falta la librería python-pptx (necesaria para PowerPoint). "
        f"Instálala con: pip install python-pptx. Detalle: {_PPTX_ERROR}"
    )


# ---------------------------------------------------------------------------
# Rutas
# ---------------------------------------------------------------------------

_RE_CARACTERES_INVALIDOS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def _carpeta_documentos() -> Path:
    """Carpeta por defecto para archivos nuevos (Documentos del usuario)."""
    return Path.home() / "Documents"


def _texto_limpio(valor: Any) -> str:
    """Normaliza el texto de una ruta: quita espacios y comillas envolventes."""
    texto = str(valor or "").strip()
    while len(texto) >= 2 and texto[0] == texto[-1] and texto[0] in "\"'":
        texto = texto[1:-1].strip()
    return texto


def _ruta_absoluta(texto: str) -> Path:
    """Expande ~ y variables de entorno; las rutas relativas van a Documentos."""
    expandido = os.path.expandvars(os.path.expanduser(texto))
    ruta = Path(expandido)
    if not ruta.is_absolute():
        ruta = _carpeta_documentos() / ruta
    return ruta


def _nombre_archivo(titulo: Any, defecto: str = "Documento") -> str:
    """Deriva un nombre de archivo seguro a partir de un título."""
    nombre = _RE_CARACTERES_INVALIDOS.sub(" ", str(titulo or ""))
    nombre = re.sub(r"\s+", " ", nombre).strip(" .")
    if not nombre:
        nombre = defecto
    if len(nombre) > 80:
        nombre = nombre[:80].rstrip(" .")
    return nombre or defecto


def _ruta_libre(base: Path) -> Path:
    """Devuelve una ruta que no exista: agrega ' (2)', ' (3)'... si hace falta."""
    if not base.exists():
        return base
    for numero in range(2, 1000):
        candidata = base.with_name(f"{base.stem} ({numero}){base.suffix}")
        if not candidata.exists():
            return candidata
    raise RuntimeError(f"No se encontró un nombre libre para '{base}'")


def _destino(ruta: Any, titulo: Any, extension: str, defecto_nombre: str = "Documento") -> Path:
    """Resuelve la ruta de un archivo nuevo.

    Reglas:
      * Vacía o una carpeta existente: Documentos/<título><extensión>.
      * Sin extensión: se agrega la extensión correcta.
      * Extensión distinta: se reemplaza por la correcta.
      * Nunca se sobrescribe: si existe, se agrega sufijo " (2)", " (3)"...
    """
    texto = _texto_limpio(ruta)
    if not texto:
        base = _carpeta_documentos() / _nombre_archivo(titulo, defecto_nombre)
        base = base.with_name(base.name + extension)
    else:
        ruta_obj = _ruta_absoluta(texto)
        if ruta_obj.is_dir():
            base = _carpeta_documentos() / _nombre_archivo(titulo, defecto_nombre)
            base = base.with_name(base.name + extension)
        elif ruta_obj.suffix.lower() == extension.lower():
            base = ruta_obj
        elif ruta_obj.suffix:
            base = ruta_obj.with_suffix(extension)
        else:
            base = ruta_obj.with_name(ruta_obj.name + extension)
    base.parent.mkdir(parents=True, exist_ok=True)
    return _ruta_libre(base)


def _resolver_lectura(ruta: Any, extensiones: Iterable[str]) -> tuple[Optional[Path], str]:
    """Localiza un archivo existente. Devuelve (ruta, "") o (None, mensaje_ERROR)."""
    texto = _texto_limpio(ruta)
    if not texto:
        return None, "ERROR: falta la ruta del archivo."
    ruta_obj = _ruta_absoluta(texto)
    candidatas: list[Path]
    if ruta_obj.suffix:
        candidatas = [ruta_obj]
    else:
        candidatas = [ruta_obj.with_name(ruta_obj.name + ext) for ext in extensiones]
    for candidata in candidatas:
        if candidata.exists() and candidata.is_file():
            return candidata, ""
    buscadas = ", ".join(str(c) for c in candidatas)
    return None, f"ERROR: no se encontró el archivo: {buscadas}"


# ---------------------------------------------------------------------------
# Utilidades de Word
# ---------------------------------------------------------------------------

_RE_ENCABEZADO_1 = re.compile(r"^#\s+(.+)$")
_RE_ENCABEZADO_2 = re.compile(r"^##\s+(.+)$")
_RE_VINETA = re.compile(r"^[-*•]\s+(.+)$")
_RE_NUMERADA = re.compile(r"^\d{1,3}[.)]\s+(.+)$")
_RE_NEGRITA = re.compile(r"(\*\*[^*\n]+\*\*)")


def _agregar_runs(parrafo: Any, texto: str) -> None:
    """Agrega texto a un párrafo interpretando **negrita**."""
    for parte in _RE_NEGRITA.split(texto):
        if not parte:
            continue
        if len(parte) > 4 and parte.startswith("**") and parte.endswith("**"):
            run = parrafo.add_run(parte[2:-2])
            run.bold = True
        else:
            parrafo.add_run(parte)


def _estilo_normal(doc: Any) -> None:
    """Fija Calibri 11 como fuente base del documento."""
    try:
        estilo = doc.styles["Normal"]
        estilo.font.name = "Calibri"
        estilo.font.size = Pt(11)
        rpr = estilo.element.get_or_add_rPr()
        rfonts = rpr.get_or_add_rFonts()
        rfonts.set(qn("w:eastAsia"), "Calibri")
        rfonts.set(qn("w:cs"), "Calibri")
    except Exception:  # noqa: BLE001 - cosmético, no crítico
        log.debug("No se pudo ajustar el estilo Normal", exc_info=True)


def _parrafo_lista(doc: Any, estilo: str, texto: str, prefijo_respaldo: str) -> None:
    prefijo = ""
    try:
        parrafo = doc.add_paragraph(style=estilo)
    except Exception:  # noqa: BLE001 - plantilla sin ese estilo
        parrafo = doc.add_paragraph()
        prefijo = prefijo_respaldo
    if prefijo:
        parrafo.add_run(prefijo)
    _agregar_runs(parrafo, texto)


def _agregar_contenido(doc: Any, contenido: str) -> int:
    """Agrega párrafos con marcado ligero al final del documento. Devuelve cuántos."""
    agregados = 0
    for linea_cruda in str(contenido or "").splitlines():
        linea = linea_cruda.strip()
        if not linea:
            continue
        coincidencia = _RE_ENCABEZADO_2.match(linea)
        if coincidencia:
            parrafo = doc.add_heading("", level=2)
            _agregar_runs(parrafo, coincidencia.group(1).strip())
            for run in parrafo.runs:
                run.font.name = "Calibri"
                run.font.size = Pt(13.5)
                run.bold = True
                run.font.color.rgb = RGBColor(0x1F, 0x3A, 0x5F)
            agregados += 1
            continue
        coincidencia = _RE_ENCABEZADO_1.match(linea)
        if coincidencia:
            parrafo = doc.add_heading("", level=1)
            _agregar_runs(parrafo, coincidencia.group(1).strip())
            for run in parrafo.runs:
                run.font.name = "Calibri"
                run.font.size = Pt(16)
                run.bold = True
                run.font.color.rgb = RGBColor(0x1F, 0x3A, 0x5F)
            agregados += 1
            continue
        coincidencia = _RE_VINETA.match(linea)
        if coincidencia:
            _parrafo_lista(doc, "List Bullet", coincidencia.group(1), "•  ")
            agregados += 1
            continue
        coincidencia = _RE_NUMERADA.match(linea)
        if coincidencia:
            _parrafo_lista(doc, "List Number", coincidencia.group(1), f"{linea.split()[0]} ")
            agregados += 1
            continue
        parrafo = doc.add_paragraph()
        _agregar_runs(parrafo, linea)
        agregados += 1
    return agregados


def _parrafos_de_tabla(tabla: Any) -> Iterable[Any]:
    for fila in tabla.rows:
        for celda in fila.cells:
            for parrafo in celda.paragraphs:
                yield parrafo
            for anidada in celda.tables:
                yield from _parrafos_de_tabla(anidada)


def _parrafos_de_contenedor(contenedor: Any) -> Iterable[Any]:
    for parrafo in contenedor.paragraphs:
        yield parrafo
    for tabla in contenedor.tables:
        yield from _parrafos_de_tabla(tabla)


def _todos_los_parrafos(doc: Any) -> Iterable[Any]:
    for parrafo in doc.paragraphs:
        yield parrafo
    for tabla in doc.tables:
        yield from _parrafos_de_tabla(tabla)
    for seccion in doc.sections:
        for contenedor in (seccion.header, seccion.footer):
            try:
                yield from _parrafos_de_contenedor(contenedor)
            except Exception:  # noqa: BLE001 - sección sin encabezado/pie
                log.debug("No se pudo leer encabezado/pie", exc_info=True)


def _normalizar_reemplazos(reemplazos: Any) -> list[tuple[str, str]]:
    """Convierte [[viejo, nuevo], ...] en una lista de tuplas válidas."""
    if not reemplazos:
        return []
    if isinstance(reemplazos, dict):
        elementos = list(reemplazos.items())
    elif isinstance(reemplazos, (list, tuple)):
        elementos = list(reemplazos)
    else:
        raise ValueError(
            "formato de 'reemplazos' no válido; se esperaba [[\"viejo\", \"nuevo\"], ...]"
        )
    pares: list[tuple[str, str]] = []
    for elemento in elementos:
        try:
            viejo, nuevo = elemento
        except (TypeError, ValueError):
            raise ValueError(
                f"reemplazo inválido: {elemento!r}; se esperaba [\"viejo\", \"nuevo\"]"
            ) from None
        viejo = str(viejo)
        if not viejo:
            continue
        pares.append((viejo, "" if nuevo is None else str(nuevo)))
    return pares


def _reemplazar_en_parrafo(parrafo: Any, viejo: str, nuevo: str) -> int:
    """Reemplaza texto dentro de un párrafo conservando el formato. Devuelve ocurrencias."""
    if not viejo:
        return 0
    total = 0
    for run in parrafo.runs:
        if viejo in run.text:
            total += run.text.count(viejo)
            run.text = run.text.replace(viejo, nuevo)
    if total:
        return total
    # El texto puede estar partido entre varios runs: rehacer con el formato del primero.
    runs = list(parrafo.runs)
    if not runs:
        return 0
    texto = "".join(run.text for run in runs)
    if viejo not in texto:
        return 0
    ocurrencias = texto.count(viejo)
    nuevo_texto = texto.replace(viejo, nuevo)
    for run in runs:
        run.text = ""
    runs[0].text = nuevo_texto
    return ocurrencias


# ---------------------------------------------------------------------------
# Utilidades de Excel
# ---------------------------------------------------------------------------

_RE_MONEDA = re.compile(
    r"(monto|montos|precio|precios|costo|costos|total|totales|salario|sueldo|ingreso|"
    r"ingresos|gasto|gastos|pago|pagos|importe|importes|venta|ventas|deuda|deudas|"
    r"presupuesto|balance|factura|subtotal|iva|comisión|comision)",
    re.IGNORECASE,
)
_RE_COMA_DECIMAL = re.compile(
    r"^[+-]?\d{1,3}(?:\.\d{3})*,\d+$|^[+-]?\d+,\d+$"
)


def _entero(valor: Any, defecto: int) -> int:
    try:
        numero = int(float(str(valor).strip()))
    except (TypeError, ValueError):
        return defecto
    return numero


def _es_numero(valor: Any) -> bool:
    return isinstance(valor, (int, float)) and not isinstance(valor, bool)


def _numero_a_texto(valor: float) -> str:
    if isinstance(valor, int):
        return str(valor)
    if float(valor).is_integer() and abs(valor) < 1e15:
        return str(int(valor))
    return format(float(valor), ".15g")


def _normalizar_decimal_coma(texto: str) -> str:
    """Convierte textos como '1.234,56' o '12,5' a un número legible ('1234.56')."""
    if not _RE_COMA_DECIMAL.match(texto):
        return texto
    try:
        numero = float(texto.replace(".", "").replace(",", "."))
    except ValueError:
        return texto
    return _numero_a_texto(numero)


def _texto_celda(valor: Any) -> str:
    """Representación de una celda para la observación del modelo."""
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return "VERDADERO" if valor else "FALSO"
    if isinstance(valor, datetime.datetime):
        if valor.hour == valor.minute == valor.second == 0:
            return valor.strftime("%Y-%m-%d")
        return valor.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(valor, datetime.date):
        return valor.strftime("%Y-%m-%d")
    if isinstance(valor, datetime.time):
        return valor.strftime("%H:%M:%S")
    if isinstance(valor, (int, float)):
        return _numero_a_texto(valor)
    return _normalizar_decimal_coma(str(valor).strip())


def _titulo_hoja(hoja: Any, defecto: str = "Hoja1") -> str:
    titulo = re.sub(r"[\[\]:*?/\\]", "", str(hoja or "")).strip("' ")
    if not titulo:
        titulo = defecto
    return titulo[:31]


def _buscar_hoja(wb: Any, nombre: Any) -> Optional[str]:
    buscado = str(nombre or "").strip()
    if not buscado:
        return None
    if buscado in wb.sheetnames:
        return buscado
    for existente in wb.sheetnames:
        if existente.lower() == buscado.lower():
            return existente
    return None


def _filas_normalizadas(datos: Any) -> list[list[Any]]:
    if not datos:
        return []
    if not isinstance(datos, (list, tuple)):
        return [[datos]]
    filas: list[list[Any]] = []
    for fila in datos:
        if isinstance(fila, (list, tuple)):
            filas.append(list(fila))
        else:
            filas.append([fila])
    return filas


def _formato_numerico(valor: Any, monetaria: bool) -> Optional[str]:
    if monetaria:
        return '"$"#,##0.00'
    if _es_numero(valor) and abs(valor) >= 10000:
        if isinstance(valor, float) and not float(valor).is_integer():
            return "#,##0.00"
        return "#,##0"
    return None


def _ajustar_anchos(ws: Any, max_col: int, max_row: int) -> None:
    for columna in range(1, max_col + 1):
        ancho = 8
        for fila in range(1, max_row + 1):
            valor = ws.cell(row=fila, column=columna).value
            if valor is None:
                continue
            if isinstance(valor, str):
                texto = valor
            elif isinstance(valor, (datetime.date, datetime.datetime, datetime.time)):
                texto = "0000-00-00 00:00"
            else:
                texto = str(valor)
            ancho = max(ancho, min(len(texto) + 2, 60))
        ws.column_dimensions[get_column_letter(columna)].width = ancho


def _tsv_hoja(ws: Any, ws_calculado: Any, max_filas: int) -> tuple[str, bool]:
    """Devuelve (TSV de la hoja, truncado)."""
    max_fila = ws.max_row or 0
    max_col = ws.max_column or 0
    if max_fila <= 0 or max_col <= 0:
        return "", False
    limite = max(1, min(max_fila, max_filas))
    filas: list[list[str]] = []
    for indice in range(1, limite + 1):
        valores: list[str] = []
        for columna in range(1, max_col + 1):
            celda = ws.cell(row=indice, column=columna)
            valor = celda.value
            if isinstance(valor, str) and valor.startswith("="):
                texto = valor
                calculado = None
                if ws_calculado is not None:
                    try:
                        calculado = ws_calculado.cell(row=indice, column=columna).value
                    except Exception:  # noqa: BLE001 - hoja calculada distinta
                        calculado = None
                if calculado is not None:
                    texto = f"{valor} → {_texto_celda(calculado)}"
            else:
                texto = _texto_celda(valor)
            valores.append(texto)
        while valores and not valores[-1]:
            valores.pop()
        if valores:
            filas.append(valores)
    tsv = "\n".join("\t".join(fila) for fila in filas)
    truncado = max_fila > limite
    if truncado:
        tsv += f"\n... (truncado: se muestran {limite} de {max_fila} filas)"
    return tsv, truncado


# ---------------------------------------------------------------------------
# Utilidades de PowerPoint
# ---------------------------------------------------------------------------

_AZUL = None
_GRIS = None
_ACENTO = None
if _PPTX_DISPONIBLE:
    _AZUL = PptxRGBColor(0x1F, 0x3A, 0x5F)
    _GRIS = PptxRGBColor(0x3D, 0x3D, 0x3D)
    _ACENTO = PptxRGBColor(0x2E, 0x74, 0xB5)


def _estilo_forma(forma: Any, color: Any) -> None:
    try:
        forma.fill.solid()
        forma.fill.fore_color.rgb = color
        forma.line.fill.background()
        forma.shadow.inherit = False
    except Exception:  # noqa: BLE001 - cosmético
        log.debug("No se pudo decorar la forma", exc_info=True)


def _quitar_marcador_vineta(texto: Any) -> str:
    limpio = str(texto or "").strip()
    while limpio[:1] in ("•", "·", "-", "*") and (
        len(limpio) == 1 or limpio[1] in (" ", "\t")
    ):
        limpio = limpio[1:].strip()
    return limpio


def _agregar_barra(prs: Any, slide: Any, color: Any) -> None:
    """Barra fina superior de acento."""
    try:
        barra = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, Inches(0.28)
        )
        _estilo_forma(barra, color)
    except Exception:  # noqa: BLE001
        log.debug("No se pudo agregar la barra decorativa", exc_info=True)


def _diapositiva_portada(prs: Any, titulo: str) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    _agregar_barra(prs, slide, _ACENTO)
    titulo_ph = slide.shapes.title
    if titulo_ph is not None:
        titulo_ph.left = Inches(0.9)
        titulo_ph.top = Inches(2.1)
        titulo_ph.width = Inches(11.53)
        titulo_ph.height = Inches(1.9)
        marco = titulo_ph.text_frame
        marco.word_wrap = True
        marco.vertical_anchor = MSO_ANCHOR.MIDDLE
        parrafo = marco.paragraphs[0]
        parrafo.text = ""
        parrafo.alignment = PP_ALIGN.CENTER
        run = parrafo.add_run()
        run.text = titulo
        run.font.name = "Calibri"
        run.font.size = PptxPt(44)
        run.font.bold = True
        run.font.color.rgb = _AZUL
    # Fuera el subtítulo vacío de la plantilla (portada limpia).
    for placeholder in list(slide.placeholders):
        try:
            if placeholder.placeholder_format.idx == 1:
                placeholder._element.getparent().remove(placeholder._element)
        except Exception:  # noqa: BLE001
            log.debug("No se pudo quitar el subtítulo de la portada", exc_info=True)
    try:
        linea = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, Inches(5.42), Inches(4.35), Inches(2.5), Inches(0.07)
        )
        _estilo_forma(linea, _ACENTO)
    except Exception:  # noqa: BLE001
        log.debug("No se pudo agregar la línea de acento", exc_info=True)


def _diapositiva_contenido(prs: Any, numero: int, item: dict[str, Any]) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    titulo = str(item.get("titulo") or f"Diapositiva {numero}").strip()
    if not titulo:
        titulo = f"Diapositiva {numero}"
    titulo_ph = slide.shapes.title
    if titulo_ph is not None:
        titulo_ph.left = Inches(0.75)
        titulo_ph.top = Inches(0.5)
        titulo_ph.width = Inches(11.8)
        titulo_ph.height = Inches(0.95)
        marco = titulo_ph.text_frame
        marco.word_wrap = True
        parrafo = marco.paragraphs[0]
        parrafo.text = ""
        parrafo.alignment = PP_ALIGN.LEFT
        run = parrafo.add_run()
        run.text = titulo
        run.font.name = "Calibri"
        run.font.size = PptxPt(30)
        run.font.bold = True
        run.font.color.rgb = _AZUL
    try:
        linea = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, Inches(0.8), Inches(1.52), Inches(1.7), Inches(0.06)
        )
        _estilo_forma(linea, _ACENTO)
    except Exception:  # noqa: BLE001
        log.debug("No se pudo agregar la línea de acento", exc_info=True)

    vinetas = item.get("vinetas") or []
    if isinstance(vinetas, str):
        vinetas = [vinetas]
    vinetas = [str(v).strip() for v in vinetas if str(v).strip()]

    try:
        cuerpo = slide.placeholders[1]
    except (KeyError, IndexError):
        cuerpo = None
    if cuerpo is not None:
        cuerpo.left = Inches(0.9)
        cuerpo.top = Inches(1.78)
        cuerpo.width = Inches(11.6)
        cuerpo.height = Inches(5.1)
        marco = cuerpo.text_frame
        marco.word_wrap = True
        for indice, vineta in enumerate(vinetas):
            parrafo = marco.paragraphs[0] if indice == 0 else marco.add_paragraph()
            parrafo.text = ""
            parrafo.level = 0
            parrafo.space_after = PptxPt(10)
            run = parrafo.add_run()
            run.text = "•  " + _quitar_marcador_vineta(vineta)
            run.font.name = "Calibri"
            run.font.size = PptxPt(20)
            run.font.color.rgb = _GRIS

    notas = str(item.get("notas") or "").strip()
    if notas:
        try:
            slide.notes_slide.notes_text_frame.text = notas
        except Exception:  # noqa: BLE001
            log.debug("No se pudieron escribir las notas", exc_info=True)


# ---------------------------------------------------------------------------
# Herramientas: Word
# ---------------------------------------------------------------------------


@herramienta(
    nombre="word_crear",
    descripcion=(
        "Crea un documento de Word (.docx) nuevo con título y contenido. "
        "El contenido admite marcado ligero: '# ' encabezado, '## ' subencabezado, "
        "'- ' viñeta, '1. ' lista numerada y '**texto**' para negrita. "
        "Devuelve la ruta absoluta del archivo creado."
    ),
    parametros=params(
        {
            "ruta": {
                "type": "string",
                "description": (
                    "Ruta del archivo .docx. Si se deja vacía o se pasa una carpeta, "
                    "se crea en la carpeta Documentos con el título como nombre."
                ),
            },
            "titulo": {"type": "string", "description": "Título del documento."},
            "contenido": {
                "type": "string",
                "description": (
                    "Texto del cuerpo con marcado ligero: '# ' encabezado, "
                    "'## ' subencabezado, '- ' viñeta, '1. ' lista numerada "
                    "y '**texto**' para negrita."
                ),
            },
            "subtitulo": {
                "type": "string",
                "description": "Subtítulo opcional bajo el título.",
            },
        },
        requeridos=["ruta", "titulo"],
    ),
)
def word_crear(ruta: str, titulo: str, contenido: str = "", subtitulo: str = "") -> str:
    """Crea un documento Word con formato limpio (Calibri 11)."""
    if not _DOCX_DISPONIBLE:
        return _sin_docx()
    titulo = str(titulo or "").strip() or "Documento sin título"
    destino = _destino(ruta, titulo, ".docx", "Documento")
    doc = Document()
    _estilo_normal(doc)
    parrafo = doc.add_paragraph()
    parrafo.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = parrafo.add_run(titulo)
    run.bold = True
    run.font.name = "Calibri"
    run.font.size = Pt(20)
    subtitulo = str(subtitulo or "").strip()
    if subtitulo:
        parrafo_sub = doc.add_paragraph()
        parrafo_sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run_sub = parrafo_sub.add_run(subtitulo)
        run_sub.italic = True
        run_sub.font.name = "Calibri"
        run_sub.font.size = Pt(13)
        run_sub.font.color.rgb = RGBColor(0x59, 0x59, 0x59)
    _agregar_contenido(doc, contenido)
    doc.save(str(destino))
    log.info("Documento Word creado: %s", destino)
    return f"Listo. Documento Word creado: {destino} ({len(doc.paragraphs)} párrafos)."


@herramienta(
    nombre="word_leer",
    descripcion=(
        "Lee un documento de Word (.docx) y devuelve sus párrafos numerados "
        "(con su estilo) y el contenido de sus tablas."
    ),
    parametros=params(
        {
            "ruta": {
                "type": "string",
                "description": "Ruta del documento Word (.docx) que se quiere leer.",
            },
        },
        requeridos=["ruta"],
    ),
)
def word_leer(ruta: str) -> str:
    """Devuelve párrafos numerados y tablas de un .docx."""
    if not _DOCX_DISPONIBLE:
        return _sin_docx()
    ruta_obj, error = _resolver_lectura(ruta, (".docx", ".docm", ".doc"))
    if error:
        return error
    if ruta_obj.suffix.lower() not in (".docx", ".docm"):
        return (
            f"ERROR: '{ruta_obj.name}' no es un .docx. Solo puedo leer documentos "
            "Word modernos (.docx); ábrelo y guárdalo como .docx."
        )
    try:
        doc = Document(str(ruta_obj))
        parrafos = [p for p in doc.paragraphs if p.text.strip()]
        lineas = [f"Documento Word: {ruta_obj}", f"Párrafos: {len(parrafos)}"]
        for indice, parrafo in enumerate(parrafos, 1):
            estilo = ""
            try:
                estilo = parrafo.style.name if parrafo.style is not None else ""
            except Exception:  # noqa: BLE001
                estilo = ""
            etiqueta = f" [{estilo}]" if estilo and estilo != "Normal" else ""
            lineas.append(f"{indice}.{etiqueta} {parrafo.text.strip()}")
        tablas = doc.tables
        if tablas:
            lineas.append("")
            lineas.append(f"Tablas: {len(tablas)}")
            for indice, tabla in enumerate(tablas, 1):
                filas = list(tabla.rows)
                lineas.append(
                    f"Tabla {indice} ({len(filas)} filas x {len(tabla.columns)} columnas):"
                )
                for fila in filas[:60]:
                    celdas = [
                        celda.text.replace("\r", " ").replace("\n", " / ").strip()
                        for celda in fila.cells
                    ]
                    lineas.append(" | ".join(celdas))
                if len(filas) > 60:
                    lineas.append(f"... (tabla truncada: se muestran 60 de {len(filas)} filas)")
        return "\n".join(lineas)
    except Exception as exc:  # noqa: BLE001 - el archivo puede estar dañado
        log.exception("No se pudo leer el documento Word %s", ruta_obj)
        return (
            f"ERROR: no se pudo leer el documento Word '{ruta_obj.name}': "
            f"{type(exc).__name__}: {exc}"
        )


@herramienta(
    nombre="word_editar",
    descripcion=(
        "Edita un documento de Word (.docx) existente: agrega párrafos al final "
        "y/o aplica reemplazos de texto en párrafos, tablas y encabezado/pie. "
        "No borra el contenido previo."
    ),
    parametros=params(
        {
            "ruta": {
                "type": "string",
                "description": "Ruta del documento Word (.docx) existente.",
            },
            "texto_adicional": {
                "type": "string",
                "description": (
                    "Párrafos a añadir al final, con el mismo marcado ligero que "
                    "word_crear ('# ', '## ', '- ', '1. ', '**negrita**')."
                ),
            },
            "reemplazos": {
                "type": "array",
                "description": (
                    "Lista de pares [\"viejo\", \"nuevo\"] a reemplazar en párrafos, "
                    "tablas y encabezado/pie, por ejemplo [[\"2024\", \"2025\"]]."
                ),
                "items": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 2,
                    "maxItems": 2,
                },
            },
        },
        requeridos=["ruta"],
    ),
)
def word_editar(
    ruta: str, texto_adicional: str = "", reemplazos: Any = None
) -> str:
    """Añade párrafos y aplica reemplazos en un .docx existente."""
    if not _DOCX_DISPONIBLE:
        return _sin_docx()
    ruta_obj, error = _resolver_lectura(ruta, (".docx", ".docm", ".doc"))
    if error:
        return error
    if ruta_obj.suffix.lower() not in (".docx", ".docm"):
        return (
            f"ERROR: '{ruta_obj.name}' no es un .docx. Solo puedo editar documentos "
            "Word modernos (.docx)."
        )
    texto_adicional = str(texto_adicional or "")
    try:
        pares = _normalizar_reemplazos(reemplazos)
    except ValueError as exc:
        return f"ERROR: {exc}"
    if not texto_adicional.strip() and not pares:
        return (
            "ERROR: no hay cambios que aplicar; indica 'texto_adicional' "
            "y/o 'reemplazos'."
        )
    try:
        doc = Document(str(ruta_obj))
        agregados = _agregar_contenido(doc, texto_adicional) if texto_adicional.strip() else 0
        total_reemplazos = 0
        parrafos_afectados = 0
        for parrafo in _todos_los_parrafos(doc):
            tocados = 0
            for viejo, nuevo in pares:
                tocados += _reemplazar_en_parrafo(parrafo, viejo, nuevo)
            if tocados:
                total_reemplazos += tocados
                parrafos_afectados += 1
        doc.save(str(ruta_obj))
    except Exception as exc:  # noqa: BLE001
        log.exception("No se pudo editar el documento Word %s", ruta_obj)
        return (
            f"ERROR: no se pudo editar el documento Word '{ruta_obj.name}': "
            f"{type(exc).__name__}: {exc}"
        )
    log.info("Documento Word editado: %s", ruta_obj)
    return (
        f"Listo. Documento actualizado: {ruta_obj} "
        f"(+{agregados} párrafos, {total_reemplazos} reemplazos en "
        f"{parrafos_afectados} párrafos)."
    )


# ---------------------------------------------------------------------------
# Herramientas: Excel
# ---------------------------------------------------------------------------


@herramienta(
    nombre="excel_crear",
    descripcion=(
        "Crea un libro de Excel (.xlsx) nuevo con encabezados opcionales y filas "
        "de datos; las celdas que empiezan con '=' se guardan como fórmulas. "
        "Aplica encabezados en negrita con fondo gris, fila superior congelada, "
        "anchos de columna automáticos y formatos de miles/moneda. "
        "Devuelve la ruta del archivo creado."
    ),
    parametros=params(
        {
            "ruta": {
                "type": "string",
                "description": (
                    "Ruta del archivo .xlsx. Si se deja vacía o se pasa una carpeta, "
                    "se crea en Documentos."
                ),
            },
            "hoja": {
                "type": "string",
                "description": "Nombre de la hoja (por defecto 'Hoja1').",
            },
            "datos": {
                "type": "array",
                "description": (
                    "Filas de datos: lista de listas. Las celdas de texto que "
                    "empiezan con '=' se guardan como fórmulas."
                ),
                "items": {"type": "array", "items": {}},
            },
            "encabezados": {
                "type": "array",
                "description": "Nombres de columna para la primera fila (opcional).",
                "items": {"type": "string"},
            },
        },
        requeridos=["ruta"],
    ),
)
def excel_crear(
    ruta: str,
    hoja: str = "Hoja1",
    datos: Any = None,
    encabezados: Any = None,
) -> str:
    """Crea un libro de Excel con estilos y formatos básicos."""
    if not _OPENPYXL_DISPONIBLE:
        return _sin_openpyxl()
    filas = _filas_normalizadas(datos)
    encabezados_lista: list[Any] = []
    if encabezados:
        if isinstance(encabezados, (list, tuple)):
            encabezados_lista = [None if e is None else str(e) for e in encabezados]
        else:
            encabezados_lista = [str(encabezados)]
    titulo_hoja = _titulo_hoja(hoja)
    destino = _destino(ruta, titulo_hoja, ".xlsx", "Libro")
    try:
        libro = Workbook()
        ws = libro.active
        ws.title = titulo_hoja
        if encabezados_lista:
            estilo_encabezado = Font(bold=True, color="FF000000")
            relleno = PatternFill("solid", fgColor="D9D9D9")
            alineacion = Alignment(horizontal="center", vertical="center", wrap_text=True)
            for columna, valor in enumerate(encabezados_lista, 1):
                celda = ws.cell(row=1, column=columna, value=valor)
                celda.font = estilo_encabezado
                celda.fill = relleno
                celda.alignment = alineacion
        fila_inicial = 2 if encabezados_lista else 1
        max_col = len(encabezados_lista)
        for offset, fila in enumerate(filas):
            for columna, valor in enumerate(fila, 1):
                celda = ws.cell(row=fila_inicial + offset, column=columna, value=valor)
                encabezado = (
                    str(encabezados_lista[columna - 1])
                    if columna - 1 < len(encabezados_lista)
                    else ""
                )
                monetaria = bool(_RE_MONEDA.search(encabezado))
                if isinstance(valor, str) and valor.startswith("="):
                    if monetaria:
                        celda.number_format = '"$"#,##0.00'
                else:
                    formato = _formato_numerico(valor, monetaria)
                    if formato:
                        celda.number_format = formato
                max_col = max(max_col, columna)
        ws.freeze_panes = "A2"
        if max_col > 0:
            ultima_fila = fila_inicial + len(filas) - 1
            _ajustar_anchos(ws, max_col, max(1, ultima_fila))
        libro.save(str(destino))
    except Exception as exc:  # noqa: BLE001
        log.exception("No se pudo crear el libro de Excel %s", destino)
        return (
            f"ERROR: no se pudo crear el libro de Excel '{destino.name}': "
            f"{type(exc).__name__}: {exc}"
        )
    log.info("Libro de Excel creado: %s", destino)
    columnas = max(len(encabezados_lista), max((len(f) for f in filas), default=0))
    return (
        f"Listo. Libro de Excel creado: {destino} "
        f"(hoja '{titulo_hoja}': {len(filas)} filas de datos, {columnas} columnas)."
    )


@herramienta(
    nombre="excel_leer",
    descripcion=(
        "Lee un libro de Excel (.xlsx/.xlsm) y devuelve sus datos en formato TSV. "
        "Si 'hoja' va vacía recorre todas las hojas con el encabezado 'Hoja: X'. "
        "Anota las fórmulas e incluye su valor calculado cuando está disponible."
    ),
    parametros=params(
        {
            "ruta": {
                "type": "string",
                "description": "Ruta del libro de Excel (.xlsx/.xlsm).",
            },
            "hoja": {
                "type": "string",
                "description": (
                    "Nombre de la hoja a leer. Vacío = todas las hojas del libro."
                ),
            },
            "max_filas": {
                "type": "integer",
                "description": "Máximo de filas a mostrar por hoja (por defecto 300).",
                "minimum": 1,
            },
        },
        requeridos=["ruta"],
    ),
)
def excel_leer(ruta: str, hoja: str = "", max_filas: int = 300) -> str:
    """Devuelve TSV de una hoja o de todo el libro."""
    if not _OPENPYXL_DISPONIBLE:
        return _sin_openpyxl()
    ruta_obj, error = _resolver_lectura(ruta, (".xlsx", ".xlsm"))
    if error:
        return error
    if ruta_obj.suffix.lower() not in (".xlsx", ".xlsm"):
        return (
            f"ERROR: '{ruta_obj.name}' no es un libro moderno de Excel. "
            "Solo puedo leer .xlsx y .xlsm; ábrelo y guárdalo con ese formato."
        )
    limite = max(1, _entero(max_filas, 300))
    try:
        libro = load_workbook(str(ruta_obj), data_only=False)
        libro_calculado = None
        try:
            libro_calculado = load_workbook(str(ruta_obj), data_only=True)
        except Exception:  # noqa: BLE001 - sin caché de valores calculados
            log.debug("No se pudo cargar el libro con valores calculados", exc_info=True)
        secciones: list[tuple[str, bool]]
        if str(hoja or "").strip():
            nombre = _buscar_hoja(libro, hoja)
            if nombre is None:
                return (
                    f"ERROR: la hoja '{hoja}' no existe en '{ruta_obj.name}'. "
                    f"Hojas disponibles: {', '.join(libro.sheetnames)}"
                )
            secciones = [(nombre, True)]
        else:
            secciones = [(nombre, False) for nombre in libro.sheetnames]
        bloques: list[str] = []
        for nombre, es_hoja_pedida in secciones:
            ws = libro[nombre]
            ws_calculado = libro_calculado[nombre] if libro_calculado is not None else None
            try:
                tsv, _truncado = _tsv_hoja(ws, ws_calculado, limite)
            except Exception as exc:  # noqa: BLE001
                log.exception("No se pudo leer la hoja %s", nombre)
                tsv = f"(no se pudo leer la hoja: {type(exc).__name__}: {exc})"
            if not tsv:
                tsv = "(hoja vacía)"
            if es_hoja_pedida:
                bloques.append(tsv)
            else:
                bloques.append(f"Hoja: {nombre}\n{tsv}")
        if not bloques:
            return f"El libro '{ruta_obj.name}' no tiene hojas."
        return "\n\n".join(bloques)
    except Exception as exc:  # noqa: BLE001
        log.exception("No se pudo abrir el libro de Excel %s", ruta_obj)
        return (
            f"ERROR: no se pudo abrir el libro de Excel '{ruta_obj.name}': "
            f"{type(exc).__name__}: {exc}"
        )


@herramienta(
    nombre="excel_escribir",
    descripcion=(
        "Escribe filas en una hoja de un libro de Excel existente (o la crea si "
        "no existe), sin destruir el resto del libro. Las celdas que empiezan "
        "con '=' se guardan como fórmulas. Devuelve la ruta y el rango escrito."
    ),
    parametros=params(
        {
            "ruta": {"type": "string", "description": "Ruta del libro .xlsx."},
            "hoja": {
                "type": "string",
                "description": "Nombre de la hoja donde escribir (se crea si no existe).",
            },
            "datos": {
                "type": "array",
                "description": "Filas a escribir: lista de listas de valores.",
                "items": {"type": "array", "items": {}},
            },
            "fila_inicio": {
                "type": "integer",
                "description": "Fila donde empieza la escritura (1 = primera fila).",
                "minimum": 1,
            },
            "columna_inicio": {
                "type": "integer",
                "description": "Columna donde empieza la escritura (1 = columna A).",
                "minimum": 1,
            },
        },
        requeridos=["ruta", "hoja", "datos"],
    ),
)
def excel_escribir(
    ruta: str,
    hoja: str,
    datos: Any,
    fila_inicio: int = 1,
    columna_inicio: int = 1,
) -> str:
    """Escribe filas en una hoja existente o nueva sin tocar el resto."""
    if not _OPENPYXL_DISPONIBLE:
        return _sin_openpyxl()
    filas = _filas_normalizadas(datos)
    if not filas:
        return "ERROR: no hay datos para escribir (la lista 'datos' está vacía)."
    texto = _texto_limpio(ruta)
    if not texto:
        return "ERROR: falta la ruta del libro de Excel."
    ruta_obj = _ruta_absoluta(texto)
    if not ruta_obj.suffix:
        ruta_obj = ruta_obj.with_name(ruta_obj.name + ".xlsx")
    elif ruta_obj.suffix.lower() not in (".xlsx", ".xlsm"):
        return (
            f"ERROR: '{ruta_obj.name}' no es un libro moderno de Excel. "
            "Solo puedo escribir en .xlsx y .xlsm."
        )
    fila = max(1, _entero(fila_inicio, 1))
    columna = max(1, _entero(columna_inicio, 1))
    try:
        if ruta_obj.exists():
            libro = load_workbook(str(ruta_obj))
        else:
            libro = Workbook()
        nombre_hoja = _buscar_hoja(libro, hoja)
        if nombre_hoja is None:
            nombre_hoja = _titulo_hoja(hoja or libro.active.title)
            if ruta_obj.exists():
                librito = libro.create_sheet(nombre_hoja)
            else:
                librito = libro.active
                librito.title = nombre_hoja
        else:
            librito = libro[nombre_hoja]
        max_col = 0
        for offset, valores in enumerate(filas):
            for desplazamiento, valor in enumerate(valores):
                librito.cell(
                    row=fila + offset,
                    column=columna + desplazamiento,
                    value=valor,
                )
            max_col = max(max_col, len(valores))
        ruta_obj.parent.mkdir(parents=True, exist_ok=True)
        libro.save(str(ruta_obj))
    except Exception as exc:  # noqa: BLE001
        log.exception("No se pudo escribir en el libro %s", ruta_obj)
        return (
            f"ERROR: no se pudo escribir en el libro de Excel '{ruta_obj.name}': "
            f"{type(exc).__name__}: {exc}"
        )
    if max_col == 0:
        max_col = 1
    inicio = f"{get_column_letter(columna)}{fila}"
    fin = f"{get_column_letter(columna + max_col - 1)}{fila + len(filas) - 1}"
    log.info("Datos escritos en %s (%s)", ruta_obj, inicio)
    return (
        f"Listo. {len(filas)} filas escritas en la hoja '{librito.title}' de "
        f"{ruta_obj} (rango {inicio}:{fin})."
    )


# ---------------------------------------------------------------------------
# Herramientas: PowerPoint
# ---------------------------------------------------------------------------


@herramienta(
    nombre="ppt_crear",
    descripcion=(
        "Crea una presentación de PowerPoint (.pptx) en 16:9 con una portada y "
        "una diapositiva por elemento de 'diapositivas'. Cada diapositiva lleva "
        "título, viñetas y notas opcionales del orador. Devuelve la ruta creada."
    ),
    parametros=params(
        {
            "ruta": {
                "type": "string",
                "description": (
                    "Ruta del archivo .pptx. Si se deja vacía o se pasa una carpeta, "
                    "se crea en Documentos."
                ),
            },
            "titulo": {"type": "string", "description": "Título de la portada."},
            "diapositivas": {
                "type": "array",
                "description": (
                    "Lista de diapositivas; cada una es un objeto con 'titulo', "
                    "'vinetas' (lista de textos) y 'notas' (texto opcional)."
                ),
                "items": {
                    "type": "object",
                    "properties": {
                        "titulo": {"type": "string"},
                        "vinetas": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "notas": {"type": "string"},
                    },
                    "required": ["titulo"],
                    "additionalProperties": False,
                },
            },
        },
        requeridos=["ruta", "titulo", "diapositivas"],
    ),
)
def ppt_crear(ruta: str, titulo: str, diapositivas: Any) -> str:
    """Crea una presentación 16:9 con portada y diapositivas de título + viñetas."""
    if not _PPTX_DISPONIBLE:
        return _sin_pptx()
    titulo = str(titulo or "").strip() or "Presentación"
    if diapositivas is None:
        diapositivas = []
    if not isinstance(diapositivas, (list, tuple)):
        return (
            "ERROR: 'diapositivas' debe ser una lista de objetos "
            "{'titulo': ..., 'vinetas': [...], 'notas': ...}."
        )
    destino = _destino(ruta, titulo, ".pptx", "Presentación")
    try:
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
        _diapositiva_portada(prs, titulo)
        for numero, item in enumerate(diapositivas, 1):
            if not isinstance(item, dict):
                item = {"titulo": str(item), "vinetas": []}
            _diapositiva_contenido(prs, numero, item)
        prs.save(str(destino))
    except Exception as exc:  # noqa: BLE001
        log.exception("No se pudo crear la presentación %s", destino)
        return (
            f"ERROR: no se pudo crear la presentación '{destino.name}': "
            f"{type(exc).__name__}: {exc}"
        )
    log.info("Presentación creada: %s", destino)
    return (
        f"Listo. Presentación creada: {destino} "
        f"({1 + len(diapositivas)} diapositivas: portada + {len(diapositivas)})."
    )


@herramienta(
    nombre="ppt_leer",
    descripcion=(
        "Lee una presentación de PowerPoint (.pptx) y devuelve su esquema: número, "
        "título, viñetas y notas de cada diapositiva."
    ),
    parametros=params(
        {
            "ruta": {
                "type": "string",
                "description": "Ruta de la presentación (.pptx).",
            },
        },
        requeridos=["ruta"],
    ),
)
def ppt_leer(ruta: str) -> str:
    """Devuelve el esquema (título, viñetas, notas) de una presentación."""
    if not _PPTX_DISPONIBLE:
        return _sin_pptx()
    ruta_obj, error = _resolver_lectura(ruta, (".pptx", ".pptm", ".ppsx"))
    if error:
        return error
    if ruta_obj.suffix.lower() not in (".pptx", ".pptm", ".ppsx"):
        return (
            f"ERROR: '{ruta_obj.name}' no es una presentación moderna de PowerPoint. "
            "Solo puedo leer .pptx/.pptm/.ppsx."
        )
    try:
        prs = Presentation(str(ruta_obj))
        ancho = prs.slide_width / 914400 if prs.slide_width else 0
        alto = prs.slide_height / 914400 if prs.slide_height else 0
        if ancho and alto and abs(ancho / alto - 16 / 9) < 0.02:
            tamano = "16:9"
        elif ancho and alto:
            tamano = f"{ancho:.2f}x{alto:.2f} pulgadas"
        else:
            tamano = "desconocido"
        lineas = [
            f"Presentación: {ruta_obj}",
            f"Diapositivas: {len(prs.slides)} (tamaño {tamano})",
        ]
        for numero, slide in enumerate(prs.slides, 1):
            titulo = ""
            vinetas: list[tuple[int, str]] = []
            for forma in slide.shapes:
                try:
                    if not forma.has_text_frame:
                        continue
                    textos = [
                        (int(parrafo.level or 0), parrafo.text)
                        for parrafo in forma.text_frame.paragraphs
                        if parrafo.text.strip()
                    ]
                except Exception:  # noqa: BLE001
                    continue
                if not textos:
                    continue
                es_titulo = False
                try:
                    if forma.is_placeholder and forma.placeholder_format.type in (
                        PP_PLACEHOLDER.TITLE,
                        PP_PLACEHOLDER.CENTER_TITLE,
                    ):
                        es_titulo = True
                except Exception:  # noqa: BLE001
                    es_titulo = False
                if es_titulo and not titulo:
                    titulo = " ".join(texto.strip() for _, texto in textos)
                else:
                    vinetas.extend(textos)
            lineas.append("")
            lineas.append(f"Diapositiva {numero}: {titulo or '(sin título)'}")
            for nivel, texto in vinetas:
                limpio = _quitar_marcador_vineta(texto)
                if limpio:
                    lineas.append("  " * (nivel + 1) + "• " + limpio)
            try:
                if slide.has_notes_slide:
                    notas = slide.notes_slide.notes_text_frame.text.strip()
                    if notas:
                        lineas.append(f"  Notas: {notas}")
            except Exception:  # noqa: BLE001
                log.debug("No se pudieron leer las notas de la diapositiva %s", numero)
        return "\n".join(lineas)
    except Exception as exc:  # noqa: BLE001
        log.exception("No se pudo leer la presentación %s", ruta_obj)
        return (
            f"ERROR: no se pudo leer la presentación '{ruta_obj.name}': "
            f"{type(exc).__name__}: {exc}"
        )


# ---------------------------------------------------------------------------
# Herramientas: PDF (COM)
# ---------------------------------------------------------------------------

_EXT_WORD = {".docx", ".docm", ".doc", ".dotx"}
_EXT_EXCEL = {".xlsx", ".xlsm", ".xls"}
_EXT_PPT = {".pptx", ".pptm", ".ppsx", ".ppt"}


def _ruta_pdf_salida(ruta_pdf: Any, origen: Path) -> Path:
    texto = _texto_limpio(ruta_pdf)
    if not texto:
        base = origen.with_suffix(".pdf")
    else:
        ruta_obj = _ruta_absoluta(texto)
        if ruta_obj.is_dir():
            base = ruta_obj / (origen.stem + ".pdf")
        elif ruta_obj.suffix.lower() == ".pdf":
            base = ruta_obj
        elif ruta_obj.suffix:
            base = ruta_obj.with_suffix(".pdf")
        else:
            base = ruta_obj.with_name(ruta_obj.name + ".pdf")
    base.parent.mkdir(parents=True, exist_ok=True)
    return _ruta_libre(base)


def _propiedad_com(objeto: Any, nombre: str, valor: Any) -> None:
    """Asigna una propiedad COM sin que un fallo cosmético tumbe la conversión."""
    try:
        setattr(objeto, nombre, valor)
    except Exception:  # noqa: BLE001 - algunas apps no permiten ocultarse
        log.debug("No se pudo asignar %s=%r en COM", nombre, valor, exc_info=True)


@herramienta(
    nombre="pdf_convertir",
    descripcion=(
        "Convierte un documento de Word, libro de Excel o presentación de "
        "PowerPoint a PDF usando Microsoft Office (COM). Devuelve la ruta del PDF "
        "generado. No modifica el archivo original."
    ),
    parametros=params(
        {
            "ruta": {
                "type": "string",
                "description": (
                    "Ruta del archivo a convertir: .docx/.doc, .xlsx/.xlsm/.xls "
                    "o .pptx/.ppt/.ppsx."
                ),
            },
            "ruta_pdf": {
                "type": "string",
                "description": (
                    "Ruta del PDF de salida. Vacío = junto al archivo original "
                    "con el mismo nombre."
                ),
            },
        },
        requeridos=["ruta"],
    ),
)
def pdf_convertir(ruta: str, ruta_pdf: str = "") -> str:
    """Convierte a PDF con COM (Word/Excel/PowerPoint), liberando COM siempre."""
    try:
        import pythoncom  # noqa: F401 - solo existe si pywin32 está instalado
        import win32com.client
    except Exception as exc:  # noqa: BLE001
        log.warning("Herramienta de PDF sin pywin32: %s", exc)
        return (
            "ERROR: falta la librería pywin32 (necesaria para convertir a PDF con "
            f"Microsoft Office). Instálala con: pip install pywin32. Detalle: {exc}"
        )
    origen, error = _resolver_lectura(ruta, tuple(_EXT_WORD | _EXT_EXCEL | _EXT_PPT))
    if error:
        return error
    extension = origen.suffix.lower()
    if extension not in _EXT_WORD | _EXT_EXCEL | _EXT_PPT:
        return (
            f"ERROR: formato no compatible para convertir a PDF: '{origen.suffix}'. "
            "Formatos admitidos: Word (.docx/.doc), Excel (.xlsx/.xlsm/.xls) y "
            "PowerPoint (.pptx/.ppt/.ppsx)."
        )
    etiqueta = (
        "Word"
        if extension in _EXT_WORD
        else "Excel"
        if extension in _EXT_EXCEL
        else "PowerPoint"
    )
    destino = _ruta_pdf_salida(ruta_pdf, origen)
    aplicacion = None
    documento = None
    com_inicializado = False
    try:
        try:
            pythoncom.CoInitialize()
            com_inicializado = True
        except Exception:  # noqa: BLE001 - ya inicializado o no hace falta
            log.debug("CoInitialize no disponible", exc_info=True)
        if extension in _EXT_WORD:
            aplicacion = win32com.client.DispatchEx("Word.Application")
            _propiedad_com(aplicacion, "Visible", False)
            _propiedad_com(aplicacion, "DisplayAlerts", 0)
            documento = aplicacion.Documents.Open(str(origen), False, True, False)
            documento.ExportAsFixedFormat(str(destino), 17)
            documento.Close(False)
            documento = None
            aplicacion.Quit()
            aplicacion = None
        elif extension in _EXT_EXCEL:
            aplicacion = win32com.client.DispatchEx("Excel.Application")
            _propiedad_com(aplicacion, "Visible", False)
            _propiedad_com(aplicacion, "DisplayAlerts", False)
            documento = aplicacion.Workbooks.Open(str(origen), 0, True)
            documento.ExportAsFixedFormat(0, str(destino))
            documento.Close(False)
            documento = None
            aplicacion.Quit()
            aplicacion = None
        else:
            aplicacion = win32com.client.DispatchEx("PowerPoint.Application")
            _propiedad_com(aplicacion, "Visible", False)
            documento = aplicacion.Presentations.Open(str(origen), True, False, False)
            documento.SaveAs(str(destino), 32)
            documento.Close()
            documento = None
            aplicacion.Quit()
            aplicacion = None
    except Exception as exc:  # noqa: BLE001 - el error vuelve al modelo con causa
        log.exception("Fallo la conversión a PDF de %s", origen)
        return (
            f"ERROR: no se pudo convertir '{origen.name}' a PDF con Microsoft "
            f"{etiqueta}. Causa: {type(exc).__name__}: {exc}"
        )
    finally:
        if documento is not None:
            try:
                documento.Close(False)
            except Exception:  # noqa: BLE001
                log.debug("No se pudo cerrar el documento COM", exc_info=True)
        if aplicacion is not None:
            try:
                aplicacion.Quit()
            except Exception:  # noqa: BLE001
                log.debug("No se pudo cerrar la aplicación COM", exc_info=True)
        if com_inicializado:
            try:
                pythoncom.CoUninitialize()
            except Exception:  # noqa: BLE001
                log.debug("No se pudo hacer CoUninitialize", exc_info=True)
    if not destino.exists():
        return (
            "ERROR: la conversión a PDF terminó pero no se creó el archivo esperado: "
            f"{destino}"
        )
    tamano_kb = max(1, destino.stat().st_size // 1024)
    log.info("PDF creado: %s", destino)
    return (
        f"Listo. PDF creado: {destino} ({tamano_kb} KB) desde {origen.name}."
    )
