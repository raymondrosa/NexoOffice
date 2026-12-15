"""Pruebas funcionales de las herramientas de Word, Excel y PowerPoint.

Ejecutar:  python -m pruebas.test_office
"""

from __future__ import annotations

import sys
import tempfile
import traceback
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from nexo import registry, rutas  # noqa: E402
from nexo.config import Config  # noqa: E402

BASE = Path(tempfile.gettempdir()) / "nexo_pruebas" / "office"
BASE.mkdir(parents=True, exist_ok=True)

cfg = Config({"carpeta_trabajo": str(BASE), "confirmar_acciones": False})
rutas.configurar(cfg)
registry.set_confirmador(None)
registry  # carga perezosa: el agente importa los módulos
from nexo.tools import cargar_todas  # noqa: E402

cargar_todas()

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


@prueba("Word: crear documento con títulos, negritas, viñetas y listas")
def _word_crear():
    ruta = BASE / "informe.docx"
    if ruta.exists():
        ruta.unlink()
    contenido = (
        "# Introducción\n"
        "Este es el **primer** párrafo del informe.\n"
        "- Punto uno\n"
        "- Punto dos\n"
        "1. Primero\n"
        "2. Segundo\n"
        "## Conclusión\n"
        "Texto final del documento."
    )
    respuesta = registry.ejecutar(
        "word_crear",
        {"ruta": str(ruta), "titulo": "Informe de Prueba", "contenido": contenido, "subtitulo": "Área de sistemas"},
    )
    assert "ERROR" not in respuesta, respuesta
    assert ruta.exists(), f"no se creó {ruta}"
    assert ruta.stat().st_size > 5000, "docx demasiado pequeño"
    texto = registry.ejecutar("word_leer", {"ruta": str(ruta)})
    for esperado in ("Informe de Prueba", "Introducción", "primer", "Punto uno", "Conclusión"):
        assert esperado in texto, f"falta «{esperado}» en la lectura:\n{texto[:600]}"
    return f"{ruta.stat().st_size // 1024} KB"


@prueba("Word: editar (reemplazos y texto añadido)")
def _word_editar():
    ruta = BASE / "informe.docx"
    respuesta = registry.ejecutar(
        "word_editar",
        {
            "ruta": str(ruta),
            "texto_adicional": "Párrafo añadido al final.",
            "reemplazos": [["primer", "primero-modificado"]],
        },
    )
    assert "ERROR" not in respuesta, respuesta
    texto = registry.ejecutar("word_leer", {"ruta": str(ruta)})
    assert "Párrafo añadido al final." in texto, texto[:600]
    assert "primero-modificado" in texto, "no se aplicó el reemplazo"
    return "ok"


@prueba("Word: la extensión se agrega sola")
def _word_extension():
    base = BASE / "sin_extension"
    if base.with_suffix(".docx").exists():
        base.with_suffix(".docx").unlink()
    respuesta = registry.ejecutar(
        "word_crear", {"ruta": str(base), "titulo": "Sin Extensión", "contenido": "Hola."}
    )
    assert "ERROR" not in respuesta, respuesta
    assert base.with_suffix(".docx").exists(), f"no apareció el .docx: {respuesta}"
    return base.with_suffix(".docx").name


@prueba("Word: no sobrescribe en silencio")
def _word_no_sobrescribe():
    ruta = BASE / "repetido.docx"
    for candidato in BASE.glob("repetido*.docx"):
        candidato.unlink()
    r1 = registry.ejecutar("word_crear", {"ruta": str(ruta), "titulo": "Uno", "contenido": "A"})
    r2 = registry.ejecutar("word_crear", {"ruta": str(ruta), "titulo": "Dos", "contenido": "B"})
    assert "ERROR" not in r1 and "ERROR" not in r2, (r1, r2)
    creados = sorted(BASE.glob("repetido*.docx"))
    assert len(creados) == 2, f"esperaba 2 archivos, hay {[c.name for c in creados]}"
    return ", ".join(c.name for c in creados)


@prueba("Word: archivo inexistente devuelve ERROR")
def _word_inexistente():
    texto = registry.ejecutar("word_leer", {"ruta": str(BASE / "no_existe.docx")})
    assert texto.startswith("ERROR"), texto
    return texto[:50]


@prueba("Excel: crear hoja con encabezados, datos y fórmula")
def _excel_crear():
    ruta = BASE / "ventas.xlsx"
    if ruta.exists():
        ruta.unlink()
    datos = [
        ["Cuaderno", 3, 12.5, "=B2*C2"],
        ["Lápiz", 10, 1.25, "=B3*C3"],
        ["Mochila", 2, 45.0, "=B4*C4"],
    ]
    respuesta = registry.ejecutar(
        "excel_crear",
        {
            "ruta": str(ruta),
            "hoja": "Ventas",
            "datos": datos,
            "encabezados": ["Producto", "Cantidad", "Precio", "Total"],
        },
    )
    assert "ERROR" not in respuesta, respuesta
    assert ruta.exists(), "no se creó el xlsx"

    texto = registry.ejecutar("excel_leer", {"ruta": str(ruta)})
    for esperado in ("Producto", "Cuaderno", "Mochila"):
        assert esperado in texto, f"falta «{esperado}»:\n{texto[:600]}"
    assert "B2*C2" in texto or "37.5" in texto, f"no aparece la fórmula ni su valor:\n{texto[:600]}"
    return f"{ruta.stat().st_size // 1024} KB"


@prueba("Excel: escribir en una hoja existente sin destruir datos")
def _excel_escribir():
    ruta = BASE / "ventas.xlsx"
    respuesta = registry.ejecutar(
        "excel_escribir",
        {
            "ruta": str(ruta),
            "hoja": "Ventas",
            "datos": [["Regla", 5, 2.0, "=B6*C6"]],
            "fila_inicio": 6,
        },
    )
    assert "ERROR" not in respuesta, respuesta
    texto = registry.ejecutar("excel_leer", {"ruta": str(ruta)})
    assert "Regla" in texto, f"no se escribió la fila nueva:\n{texto[:600]}"
    assert "Cuaderno" in texto, "se perdieron los datos anteriores"
    return "ok"


@prueba("Excel: crear hoja nueva en un libro existente")
def _excel_hoja_nueva():
    ruta = BASE / "ventas.xlsx"
    respuesta = registry.ejecutar(
        "excel_escribir",
        {"ruta": str(ruta), "hoja": "Resumen", "datos": [["Total", "=SUM(Ventas!D2:D6)"]]},
    )
    assert "ERROR" not in respuesta, respuesta
    texto = registry.ejecutar("excel_leer", {"ruta": str(ruta)})
    assert "Resumen" in texto, texto[:400]
    assert "Ventas" in texto
    return "ok"


@prueba("PowerPoint: crear presentación con portada y diapositivas")
def _ppt_crear():
    ruta = BASE / "charla.pptx"
    if ruta.exists():
        ruta.unlink()
    diapositivas = [
        {"titulo": "Problema", "vinetas": ["Falta de tiempo", "Tareas repetitivas"], "notas": "Explicar con un ejemplo"},
        {"titulo": "Solución", "vinetas": ["Automatizar", "Medir resultados"]},
        {"titulo": "Cierre", "vinetas": ["Preguntas"]},
    ]
    respuesta = registry.ejecutar(
        "ppt_crear",
        {"ruta": str(ruta), "titulo": "Automatización con IA", "diapositivas": diapositivas},
    )
    assert "ERROR" not in respuesta, respuesta
    assert ruta.exists(), "no se creó el pptx"
    texto = registry.ejecutar("ppt_leer", {"ruta": str(ruta)})
    for esperado in ("Automatización con IA", "Problema", "Solución", "Falta de tiempo", "Cierre"):
        assert esperado in texto, f"falta «{esperado}»:\n{texto[:700]}"
    return f"{ruta.stat().st_size // 1024} KB"


@prueba("PDF: convertir el Word a PDF con Office")
def _pdf():
    origen = BASE / "informe.docx"
    destino = BASE / "informe.pdf"
    if destino.exists():
        destino.unlink()
    respuesta = registry.ejecutar(
        "pdf_convertir", {"ruta": str(origen), "ruta_pdf": str(destino)}
    )
    if respuesta.startswith("ERROR"):
        raise AssertionError(respuesta[:300])
    assert destino.exists(), f"no se creó el PDF: {respuesta}"
    assert destino.stat().st_size > 3000, "PDF sospechosamente pequeño"
    return f"{destino.stat().st_size // 1024} KB"


@prueba("PDF: leer el texto del PDF generado")
def _pdf_leer():
    destino = BASE / "informe.pdf"
    if not destino.exists():
        raise AssertionError("falta el PDF que genera la prueba anterior")
    texto = registry.ejecutar("leer_archivo", {"ruta": str(destino)})
    assert not texto.startswith("ERROR"), texto[:400]
    for esperado in ("Página 1", "Informe de Prueba", "Introducción"):
        assert esperado in texto, f"falta «{esperado}»:\n{texto[:800]}"
    return f"{len(texto)} caracteres"


@prueba("PDF: un PDF sin texto avisa de que parece escaneado")
def _pdf_sin_texto():
    from pypdf import PdfWriter

    ruta = BASE / "vacio.pdf"
    escritor = PdfWriter()
    escritor.add_blank_page(width=300, height=300)
    with open(ruta, "wb") as salida:
        escritor.write(salida)
    texto = registry.ejecutar("leer_archivo", {"ruta": str(ruta)})
    assert "escaneado" in texto.lower() or "OCR" in texto, texto[:300]
    return "avisa de escaneado"


@prueba("PDF: elegir páginas concretas para PDFs grandes")
def _pdf_paginas():
    from nexo.tools.archivos import _paginas_pedidas

    assert _paginas_pedidas(20, "1-3") == [1, 2, 3]
    assert _paginas_pedidas(20, "7,9") == [7, 9]
    assert _paginas_pedidas(20, "") is None
    assert _paginas_pedidas(5, "4-99") == [4, 5]
    destino = BASE / "informe.pdf"
    if destino.exists():
        error = registry.ejecutar(
            "leer_archivo", {"ruta": str(destino), "paginas": "99"}
        )
        assert error.startswith("ERROR"), error[:200]
    return "rangos 1-3, 7,9 y fuera de rango"


def resumen() -> int:
    total = len(_resultados)
    bien = sum(1 for _, ok, _ in _resultados if ok)
    mal = total - bien
    print("\n" + "=" * 60)
    print(f"RESUMEN OFFICE: {bien}/{total} correctas" + (f", {mal} fallidas" if mal else ""))
    for nombre, ok, detalle in _resultados:
        if not ok:
            print(f"  · FALLÓ {nombre}: {detalle[:250]}")
    print("=" * 60)
    return 0 if mal == 0 else 1


if __name__ == "__main__":
    sys.exit(resumen())
