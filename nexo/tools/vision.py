"""Herramientas para ver imágenes: OCR nativo y descripción con visión."""

from __future__ import annotations

import logging

from .. import rutas
from ..config import Config
from ..registry import herramienta, params

log = logging.getLogger(__name__)


@herramienta(
    nombre="leer_imagen",
    descripcion=(
        "Lee el texto que aparece en una imagen (captura, foto de una página, "
        "gráfico) usando OCR. Devuelve el texto reconocido."
    ),
    parametros=params(
        {"ruta": {"type": "string", "description": "Ruta de la imagen (.png, .jpg...)."}},
        requeridos=["ruta"],
    ),
)
def leer_imagen(ruta: str) -> str:
    from .archivos import EXTENSIONES_IMAGEN, MAX_LECTURA, _leer_imagen

    archivo = rutas.resolver(ruta)
    if not archivo.exists():
        return f"ERROR: no existe la imagen: {archivo}"
    if archivo.suffix.lower() not in EXTENSIONES_IMAGEN:
        return f"ERROR: «{archivo.name}» no parece una imagen compatible."
    return _leer_imagen(archivo, MAX_LECTURA)


@herramienta(
    nombre="describir_imagen",
    descripcion=(
        "Describe el contenido visual de una imagen (foto, captura, diagrama) con un "
        "modelo con visión. Úsala cuando el usuario pregunte qué hay o qué se ve en "
        "una imagen y el texto no baste."
    ),
    parametros=params(
        {
            "ruta": {"type": "string", "description": "Ruta de la imagen."},
            "pregunta": {
                "type": "string",
                "description": "Qué quiere saber el usuario de la imagen (opcional).",
            },
        },
        requeridos=["ruta"],
    ),
)
def describir_imagen(ruta: str, pregunta: str = "") -> str:
    from .. import vision

    archivo = rutas.resolver(ruta)
    if not archivo.exists():
        return f"ERROR: no existe la imagen: {archivo}"
    try:
        config = Config.cargar()
    except Exception as exc:  # noqa: BLE001
        return f"ERROR: no pude leer la configuración: {exc}"
    if not config.tiene_clave:
        return "ERROR: falta la clave API para analizar imágenes."
    return vision.describir(config, archivo, pregunta)
