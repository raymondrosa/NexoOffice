"""Catálogo de OpenRouter: modelos gratuitos y económicos que soportan herramientas.

OpenRouter expone un catálogo público (no requiere clave) en /api/v1/models con el
precio y los parámetros que soporta cada modelo. A Nexo solo le sirven los modelos que
admiten *tool calling*, porque de eso depende que pueda operar la computadora.
"""

from __future__ import annotations

import json
import logging
import urllib.request

log = logging.getLogger(__name__)

URL_MODELOS = "https://openrouter.ai/api/v1/models"
CABECERAS = {"User-Agent": "Nexo/1.0 (asistente personal de escritorio)"}
TIMEOUT = 40


def _descargar_catalogo(timeout: int = TIMEOUT) -> list[dict]:
    peticion = urllib.request.Request(URL_MODELOS, headers=CABECERAS)
    with urllib.request.urlopen(peticion, timeout=timeout) as respuesta:
        datos = json.load(respuesta)
    return datos.get("data", []) or []


def _precios(modelo: dict) -> tuple[float, float] | None:
    precios = modelo.get("pricing") or {}
    try:
        return float(precios.get("prompt", -1)), float(precios.get("completion", -1))
    except (TypeError, ValueError):
        return None


def es_gratis(modelo_id: str) -> bool:
    """En OpenRouter los modelos gratuitos llevan el sufijo `:free`."""
    return str(modelo_id or "").strip().endswith(":free")


def filtrar_modelos(
    catalogo: list[dict],
    solo_gratis: bool = True,
    solo_con_tools: bool = True,
    precio_maximo_por_millon: float | None = None,
) -> list[dict]:
    """Normaliza y filtra el catálogo. Función pura: no toca la red."""
    resultado: list[dict] = []
    for modelo in catalogo:
        ident = str(modelo.get("id") or "").strip()
        if not ident:
            continue
        parametros = modelo.get("supported_parameters") or []
        if solo_con_tools and "tools" not in parametros:
            continue

        precios = _precios(modelo) or (-1.0, -1.0)
        entrada, salida = precios
        # Precios negativos o absurdos son enrutadores internos, no modelos reales.
        valido = entrada >= 0 and salida >= 0
        if not valido:
            continue
        gratuito = entrada == 0.0 and salida == 0.0
        if solo_gratis and not gratuito:
            continue
        if precio_maximo_por_millon is not None:
            coste = (entrada + salida) * 1_000_000
            if coste > precio_maximo_por_millon:
                continue

        resultado.append(
            {
                "id": ident,
                "nombre": modelo.get("name") or ident,
                "contexto": modelo.get("context_length") or 0,
                "gratis": gratuito,
                "entrada_millon": entrada * 1_000_000,
                "salida_millon": salida * 1_000_000,
                "tools": "tools" in parametros,
            }
        )

    resultado.sort(key=lambda m: (not m["gratis"], m["entrada_millon"] + m["salida_millon"], -m["contexto"]))
    return resultado


def modelos_gratuitos(timeout: int = TIMEOUT) -> list[dict]:
    """Modelos de coste cero que soportan herramientas (requiere Internet)."""
    return filtrar_modelos(_descargar_catalogo(timeout), solo_gratis=True, solo_con_tools=True)


def modelos_economicos(
    limite: int = 10, precio_maximo_por_millon: float = 2.0, timeout: int = TIMEOUT
) -> list[dict]:
    """Modelos de pago baratos que soportan herramientas (sin los gratuitos)."""
    todos = filtrar_modelos(
        _descargar_catalogo(timeout),
        solo_gratis=False,
        solo_con_tools=True,
        precio_maximo_por_millon=precio_maximo_por_millon,
    )
    de_pago = [m for m in todos if not m["gratis"]]
    return de_pago[: max(1, limite)]
