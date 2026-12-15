"""Pruebas de OCR (imágenes y PDFs escaneados).

Ejecutar:  python -m pruebas.test_ocr
"""

from __future__ import annotations

import sys
import tempfile
import traceback
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from nexo import ocr, registry  # noqa: E402
from nexo.tools import cargar_todas  # noqa: E402

BASE = Path(tempfile.gettempdir()) / "nexo_pruebas" / "ocr"
BASE.mkdir(parents=True, exist_ok=True)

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


def _imagen_con_texto(ruta: Path, texto: str) -> Path:
    from PIL import Image, ImageDraw, ImageFont

    imagen = Image.new("RGB", (1000, 240), "white")
    dibujo = ImageDraw.Draw(imagen)
    try:
        fuente = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", 44)
    except Exception:  # noqa: BLE001
        fuente = ImageFont.load_default()
    dibujo.text((30, 80), texto, fill="black", font=fuente)
    imagen.save(ruta)
    return ruta


@prueba("OCR disponible con español")
def _disponible():
    assert ocr.hay_ocr(), "winsdk no disponible"
    idiomas = ocr.idiomas_ocr()
    assert any(i.lower().startswith("es") for i in idiomas), idiomas
    return ", ".join(idiomas)


@prueba("Leer el texto de una imagen (OCR)")
def _imagen():
    ruta = _imagen_con_texto(BASE / "texto.png", "Viga de concreto, turno 15:30")
    respuesta = registry.ejecutar("leer_imagen", {"ruta": str(ruta)})
    assert "Texto reconocido" in respuesta, respuesta[:300]
    assert "concreto" in respuesta.lower(), respuesta[:400]
    return "texto reconocido"


@prueba("Una imagen sin texto avisa (no falla)")
def _sin_texto_imagen():
    from PIL import Image

    ruta = BASE / "blanca.png"
    Image.new("RGB", (400, 200), "white").save(ruta)
    respuesta = registry.ejecutar("leer_imagen", {"ruta": str(ruta)})
    assert "No se reconoció texto" in respuesta, respuesta[:300]
    return "avisa sin error"


@prueba("Leer un PDF escaneado con OCR")
def _pdf_escaneado():
    import pymupdf

    imagen = _imagen_con_texto(BASE / "pagina.png", "Informe de laboratorio de materiales")
    ruta_pdf = BASE / "escaneado.pdf"
    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    pagina.insert_image(pymupdf.Rect(40, 40, 555, 300), filename=str(imagen))
    documento.save(ruta_pdf)
    documento.close()

    respuesta = registry.ejecutar("leer_archivo", {"ruta": str(ruta_pdf)})
    assert "escaneado" in respuesta.lower(), respuesta[:300]
    assert "(OCR)" in respuesta, respuesta[:400]
    assert "laboratorio" in respuesta.lower(), respuesta[:500]
    return "PDF escaneado leído"


@prueba("leer_archivo también lee imágenes")
def _leer_archivo_imagen():
    ruta = _imagen_con_texto(BASE / "otra.png", "Rubrica ABET cuatro niveles")
    respuesta = registry.ejecutar("leer_archivo", {"ruta": str(ruta)})
    assert "Texto reconocido" in respuesta, respuesta[:300]
    assert "cuatro" in respuesta.lower() or "niveles" in respuesta.lower(), respuesta
    return "ok"


@prueba("OCR endereza una imagen girada 90°")
def _girada():
    from PIL import Image

    recta = _imagen_con_texto(BASE / "recta.png", "Informe de estructuras ABET")
    girada = BASE / "girada.png"
    with Image.open(recta) as imagen:
        imagen.rotate(-90, expand=True).save(girada)
    texto = ocr.ocr_imagen(girada)
    assert "estructuras" in texto.lower(), texto[:300]
    return "orientación corregida"


def resumen() -> int:
    total = len(_resultados)
    bien = sum(1 for _, ok, _ in _resultados if ok)
    mal = total - bien
    print("\n" + "=" * 60)
    print(f"RESUMEN OCR: {bien}/{total} correctas" + (f", {mal} fallidas" if mal else ""))
    for nombre, ok, detalle in _resultados:
        if not ok:
            print(f"  · FALLÓ {nombre}: {detalle[:250]}")
    print("=" * 60)
    return 0 if mal == 0 else 1


if __name__ == "__main__":
    sys.exit(resumen())
