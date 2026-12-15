"""OCR y lectura de imágenes con el motor nativo de Windows.

Usa ``winsdk`` (Windows Runtime) para el texto de imágenes y ``pymupdf`` para
convertir las páginas de un PDF escaneado en imágenes antes del OCR.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)

try:
    from winsdk.windows.globalization import Language
    from winsdk.windows.graphics.imaging import BitmapDecoder
    from winsdk.windows.media.ocr import OcrEngine
    from winsdk.windows.storage.streams import DataWriter, InMemoryRandomAccessStream

    _HAY_WINSDK = True
except Exception:  # noqa: BLE001 - sin Windows Runtime no hay OCR
    _HAY_WINSDK = False
    log.debug("winsdk no está disponible; el OCR quedará desactivado.")

try:
    import pymupdf as fitz  # pymupdf moderno (fitz está obsoleto)
    _HAY_PYMUPDF = True
except Exception:  # noqa: BLE001
    try:
        import fitz  # type: ignore[no-redef]

        _HAY_PYMUPDF = True
    except Exception:  # noqa: BLE001
        fitz = None  # type: ignore[assignment]
        _HAY_PYMUPDF = False

try:
    from PIL import Image

    _HAY_PIL = True
except Exception:  # noqa: BLE001
    Image = None  # type: ignore[assignment]
    _HAY_PIL = False

_MAX_LADO = 2600  # exagerar el tamaño no mejora el OCR y lo hace lento


def hay_ocr() -> bool:
    return _HAY_WINSDK


def idiomas_ocr() -> list[str]:
    """Idiomas instalados para OCR (p. ej. ['en-US', 'es-MX'])."""
    if not _HAY_WINSDK:
        return []
    try:
        return [str(lang.language_tag) for lang in OcrEngine.available_recognizer_languages]
    except Exception:  # noqa: BLE001
        return []


def _motor_ocr():
    """Motor de OCR preferentemente en español."""
    if not _HAY_WINSDK:
        return None
    disponibles = idiomas_ocr()
    for preferido in ("es", "en"):
        for etiqueta in disponibles:
            if etiqueta.lower().startswith(preferido):
                try:
                    return OcrEngine.try_create_from_language(Language(etiqueta))
                except Exception:  # noqa: BLE001
                    continue
    try:
        return OcrEngine.try_create_from_user_profile_languages()
    except Exception:  # noqa: BLE001
        return None


def _preparar_imagen(datos: bytes) -> bytes:
    """Normaliza la imagen a RGB y limita el tamaño (mejora y acelera el OCR)."""
    if not _HAY_PIL:
        return datos
    try:
        from io import BytesIO

        with Image.open(BytesIO(datos)) as imagen:
            imagen = imagen.convert("RGB")
            ancho, alto = imagen.size
            if max(ancho, alto) > _MAX_LADO:
                factor = _MAX_LADO / max(ancho, alto)
                imagen = imagen.resize((max(1, int(ancho * factor)), max(1, int(alto * factor))))
            salida = BytesIO()
            imagen.save(salida, format="PNG")
            return salida.getvalue()
    except Exception:  # noqa: BLE001
        log.debug("No se pudo preparar la imagen; se usa tal cual", exc_info=True)
        return datos


async def _ocr_async(datos: bytes) -> str:
    motor = _motor_ocr()
    if motor is None:
        return ""
    stream = InMemoryRandomAccessStream()
    escritor = DataWriter(stream.get_output_stream_at(0))
    escritor.write_bytes(datos)
    await escritor.store_async()
    await escritor.flush_async()
    decodificador = await BitmapDecoder.create_async(stream)
    mapa = await decodificador.get_software_bitmap_async()
    resultado = await motor.recognize_async(mapa)
    return "\n".join(str(linea.text) for linea in resultado.lines)


_PALABRAS_COMUNES = {
    "de", "la", "el", "que", "y", "en", "un", "una", "los", "las", "por",
    "para", "con", "del", "al", "es", "son", "como", "más", "pero", "sus",
    "the", "and", "of", "to", "in", "is", "are", "that", "with", "for",
}


def _puntuar_texto(texto: str) -> int:
    """Puntúa una lectura OCR: premia palabras y texto normal en minúsculas.

    Sirve para comparar orientaciones: el texto girado se lee como letras
    sueltas o mayúsculas raras, y así se elige la orientación buena.
    """
    if not texto or not texto.strip():
        return 0
    palabras = [
        palabra.strip(".,;:¡!¿?\"'()[]«»-–—") for palabra in str(texto).split()
    ]
    palabras = [palabra for palabra in palabras if palabra]
    if not palabras:
        return 0

    letras = [c for c in texto if c.isalpha()]
    proporcion_minusculas = (
        sum(1 for c in letras if c.islower()) / len(letras) if letras else 0.0
    )
    puntuacion = 3 if proporcion_minusculas >= 0.7 else (1 if proporcion_minusculas >= 0.5 else -2)
    puntuacion += min(4, sum(1 for c in texto if c in "áéíóúñüÁÉÍÓÚÑÜ¿¡"))

    for palabra in palabras:
        bajo = palabra.lower()
        valida = (
            len(palabra) >= 3
            and any(c.isalpha() for c in palabra)
            and not any(c.isdigit() for c in palabra)
        )
        if valida:
            puntuacion += 1
        if bajo in _PALABRAS_COMUNES:
            puntuacion += 2
        if len(palabra) <= 4 and palabra.isalpha() and palabra.isupper():
            puntuacion -= 1
    return puntuacion


def _rotar_imagen(datos: bytes, grados: int) -> bytes:
    """Rota la imagen (grados en sentido horario) y devuelve PNG en bytes."""
    from io import BytesIO

    with Image.open(BytesIO(datos)) as imagen:
        rotada = imagen.convert("RGB").rotate(-grados, expand=True)
        salida = BytesIO()
        rotada.save(salida, format="PNG")
        return salida.getvalue()


def _ocr_preparada(datos: bytes) -> str:
    try:
        return asyncio.run(_ocr_async(datos)).strip()
    except Exception:  # noqa: BLE001
        log.warning("El OCR de la imagen falló", exc_info=True)
        return ""


def ocr_bytes(datos: bytes) -> str:
    """Texto reconocido en una imagen (bytes), probando orientaciones.

    Algunos PDFs traen la página girada 90°; el OCR de Windows no la endereza.
    Se prueban 0°, 90°, 180° y 270° y se queda con la lectura con más palabras.
    """
    if not _HAY_WINSDK or not datos:
        return ""
    preparada = _preparar_imagen(datos)
    mejor = _ocr_preparada(preparada)
    puntuacion = _puntuar_texto(mejor)
    if puntuacion >= 6 or not _HAY_PIL:
        return mejor
    for grados in (90, 270, 180):
        try:
            rotada = _rotar_imagen(preparada, grados)
        except Exception:  # noqa: BLE001
            continue
        texto = _ocr_preparada(rotada)
        puntos = _puntuar_texto(texto)
        if puntos > puntuacion:
            mejor, puntuacion = texto, puntos
        if puntuacion >= 12:
            break
    return mejor


def ocr_imagen(ruta: str | Path) -> str:
    """Texto reconocido en un archivo de imagen."""
    try:
        datos = Path(ruta).read_bytes()
    except OSError as exc:
        log.warning("No se pudo leer la imagen para OCR: %s", exc)
        return ""
    return ocr_bytes(datos)


def ocr_pdf(
    ruta: str | Path,
    max_paginas: int = 6,
    limite: int = 20000,
    paginas: Optional[list[int]] = None,
) -> str:
    """OCR de un PDF escaneado; si se indica, solo las páginas de ``paginas``."""
    if not (_HAY_WINSDK and _HAY_PYMUPDF and _HAY_PIL):
        return ""
    try:
        documento = fitz.open(str(ruta))
    except Exception as exc:  # noqa: BLE001
        log.warning("No se pudo abrir el PDF para OCR: %s", exc)
        return ""

    bloques: list[str] = []
    acumulado = 0
    try:
        if paginas:
            numeros = [int(numero) - 1 for numero in paginas if 1 <= int(numero) <= len(documento)]
        else:
            numeros = list(range(min(len(documento), max(1, int(max_paginas)))))
        for numero in numeros:
            pagina = documento.load_page(numero)
            pix = pagina.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
            texto = ocr_bytes(pix.tobytes("png"))
            if not texto:
                continue
            bloque = f"--- Página {numero + 1} (OCR) ---\n{texto}"
            bloques.append(bloque)
            acumulado += len(bloque)
            if acumulado >= limite:
                break
    except Exception as exc:  # noqa: BLE001
        log.warning("Falló el OCR del PDF: %s", exc)
    finally:
        documento.close()

    return "\n\n".join(bloques)[:limite].strip()
