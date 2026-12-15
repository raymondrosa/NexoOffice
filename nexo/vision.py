"""Descripción de imágenes con un modelo que admita visión (opcional)."""

from __future__ import annotations

import base64
import logging
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

_MIME = {"jpg": "jpeg", "jpeg": "jpeg", "png": "png", "gif": "gif", "webp": "webp"}


def modelo_vision(config: Any) -> str:
    """Modelo configurado para visión ("" si no hay uno específico)."""
    try:
        if hasattr(config, "get"):
            return str(config.get("modelo_vision") or "").strip()
        return str(getattr(config, "modelo_vision", "") or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def describir(config: Any, ruta: str | Path, pregunta: str = "") -> str:
    """Pide al modelo una descripción de la imagen. Devuelve texto o un ERROR."""
    archivo = Path(ruta)
    try:
        datos = archivo.read_bytes()
    except OSError as exc:
        return f"ERROR: no pude leer la imagen: {exc}"

    extension = archivo.suffix.lower().lstrip(".")
    mime = _MIME.get(extension, "png")
    enlace = "data:image/" + mime + ";base64," + base64.b64encode(datos).decode("ascii")
    texto_pregunta = (
        str(pregunta or "").strip()
        or "Describe de forma breve lo que ves en la imagen: objetos, personas, texto y contexto."
    )
    modelo = modelo_vision(config) or str(getattr(config, "modelo", "") or "").strip()

    try:
        from openai import OpenAI

        cliente = OpenAI(
            api_key=config.api_key,
            base_url=config.base_url,
            timeout=90,
        )
        respuesta = cliente.chat.completions.create(
            model=modelo,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": texto_pregunta},
                        {"type": "image_url", "image_url": {"url": enlace}},
                    ],
                }
            ],
            max_tokens=400,
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("No se pudo describir la imagen: %s", exc)
        return (
            "ERROR: no pude analizar la imagen. Comprueba que el modelo elegido admita "
            "imágenes y configura «Modelo de visión» en Ajustes (por ejemplo "
            "google/gemini-2.5-flash). Detalle: " + str(exc)[:160]
        )

    contenido = (respuesta.choices[0].message.content or "").strip()
    return contenido or "No pude describir la imagen."
