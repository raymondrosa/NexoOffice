"""Pruebas de la integración con OpenRouter y de las claves por proveedor.

Ejecutar:  python -m pruebas.test_openrouter
"""

from __future__ import annotations

import json
import sys
import tempfile
import traceback
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import nexo.config as config_mod  # noqa: E402
from nexo.config import PROVEEDORES, Config  # noqa: E402
from nexo.llm import cabeceras_extra  # noqa: E402
from nexo.openrouter import es_gratis, filtrar_modelos  # noqa: E402

BASE = Path(tempfile.gettempdir()) / "nexo_pruebas" / "openrouter"
BASE.mkdir(parents=True, exist_ok=True)

_resultados: list[tuple[str, bool, str]] = []
_omitidas: list[str] = []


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


def prueba_red(nombre: str):
    """Variante que se marca OMITIDA si no hay Internet."""

    def decorador(fn):
        try:
            detalle = fn() or ""
            _resultados.append((nombre, True, str(detalle)))
            print(f"OK     {nombre}" + (f"  ({detalle})" if detalle else ""))
        except (OSError, TimeoutError) as exc:
            _omitidas.append(nombre)
            print(f"OMITIDO {nombre}: sin conexión ({type(exc).__name__})")
        except Exception as exc:  # noqa: BLE001
            _resultados.append((nombre, False, str(exc)))
            print(f"FALLO  {nombre}: {type(exc).__name__}: {exc}")
            traceback.print_exc()
        return fn

    return decorador


def _modelo(ident, prompt, completion, tools=True, ctx=100000, nombre=None):
    return {
        "id": ident,
        "name": nombre or ident,
        "context_length": ctx,
        "pricing": {"prompt": str(prompt), "completion": str(completion)},
        "supported_parameters": ["tools", "temperature"] if tools else ["temperature"],
    }


CATALOGO = [
    _modelo("aaa/gratis-con-tools:free", 0, 0, tools=True, ctx=200000),
    _modelo("bbb/gratis-sin-tools:free", 0, 0, tools=False),
    _modelo("ccc/barato", 0.0000005, 0.000001, tools=True),  # 0.5 + 1.0 = 1.5 /M
    _modelo("ddd/caro", 0.00001, 0.00003, tools=True),  # 10 + 30 = 40 /M
    _modelo("openrouter/auto", -1, -1, tools=True),  # enrutador, precio centinela
    _modelo("eee/gratis-sin-precio:free", 0, 0, tools=True),
]


# ----------------------------------------------------------------------
@prueba("es_gratis reconoce el sufijo :free")
def _es_gratis():
    assert es_gratis("meta/llama-3:free") is True
    assert es_gratis("openai/gpt-4o-mini") is False
    assert es_gratis("") is False
    return "ok"


@prueba("Filtro: solo gratuitos y con herramientas")
def _solo_gratis():
    resultado = filtrar_modelos(CATALOGO, solo_gratis=True)
    ids = [m["id"] for m in resultado]
    assert "aaa/gratis-con-tools:free" in ids, ids
    assert "bbb/gratis-sin-tools:free" not in ids, "coló un modelo sin herramientas"
    assert "ccc/barato" not in ids, "coló un modelo de pago"
    assert "openrouter/auto" not in ids, "coló un enrutador sin precio real"
    assert all(m["gratis"] and m["tools"] for m in resultado)
    return f"{len(ids)} gratuitos"


@prueba("Filtro: económicos con tope de precio")
def _economicos():
    resultado = filtrar_modelos(
        CATALOGO, solo_gratis=False, solo_con_tools=True, precio_maximo_por_millon=2.0
    )
    ids = [m["id"] for m in resultado]
    assert "ccc/barato" in ids, ids
    assert "ddd/caro" not in ids, "no respetó el tope de precio"
    assert "bbb/gratis-sin-tools:free" not in ids
    # Los gratuitos deben ir primero
    assert resultado[0]["gratis"] is True, ids
    return ", ".join(ids)


@prueba("Filtro: catálogo vacío o basura no rompe")
def _basura():
    assert filtrar_modelos([]) == []
    raro = [{"id": None}, {}, {"id": "x/y", "pricing": {"prompt": "no-numero"}}]
    assert filtrar_modelos(raro) == []
    return "ok"


@prueba("Proveedor openrouter registrado con URL y modelo por defecto")
def _proveedor():
    datos = PROVEEDORES.get("openrouter")
    assert datos, "falta el proveedor openrouter"
    assert datos["base_url"] == "https://openrouter.ai/api/v1", datos["base_url"]
    assert datos["modelo"] == "openrouter/free", datos["modelo"]
    assert datos["clave_url"].startswith("https://openrouter.ai"), datos["clave_url"]
    return f"{datos['etiqueta']} -> {datos['modelo']}"


@prueba("Cabeceras de atribución solo para OpenRouter")
def _cabeceras():
    cabeceras = cabeceras_extra("https://openrouter.ai/api/v1")
    assert "default_headers" in cabeceras, cabeceras
    assert cabeceras["default_headers"]["X-Title"] == "Nexo Desktop"
    assert cabeceras_extra("https://api.deepseek.com") == {}
    assert cabeceras_extra("") == {}
    assert cabeceras_extra(None) == {}
    return "X-Title: Nexo Desktop"


@prueba("Cambiar de proveedor conserva la clave de cada uno")
def _claves_por_proveedor():
    original = config_mod.RUTA_CONFIG
    temporal = BASE / "config_claves.json"
    try:
        config_mod.RUTA_CONFIG = temporal
        if temporal.exists():
            temporal.unlink()

        cfg = Config()
        cfg.usar_proveedor("deepseek")
        cfg.api_key = "clave-deepseek"
        cfg.recordar_clave("deepseek", cfg.api_key)
        cfg.guardar()

        cfg.usar_proveedor("openrouter")
        assert cfg.base_url == "https://openrouter.ai/api/v1"
        assert cfg.modelo == "openrouter/free"
        assert cfg.api_key == "clave-deepseek", "perdió la clave al cambiar de proveedor"

        cfg.api_key = "clave-openrouter"
        cfg.recordar_clave("openrouter", cfg.api_key)
        cfg.guardar()

        otra = Config.cargar()
        assert otra.clave_de("deepseek") == "clave-deepseek", otra.clave_de("deepseek")
        assert otra.clave_de("openrouter") == "clave-openrouter", otra.clave_de("openrouter")

        otra.usar_proveedor("deepseek")
        assert otra.api_key == "clave-deepseek", otra.api_key
        otra.usar_proveedor("openrouter")
        assert otra.api_key == "clave-openrouter", otra.api_key
        return "deepseek y openrouter independientes"
    finally:
        config_mod.RUTA_CONFIG = original


@prueba("Migración: una sola clave antigua pasa al diccionario por proveedor")
def _migracion():
    original = config_mod.RUTA_CONFIG
    temporal = BASE / "config_migracion.json"
    try:
        config_mod.RUTA_CONFIG = temporal
        temporal.write_text(
            json.dumps(
                {
                    "proveedor": "deepseek",
                    "api_key": "sk-antigua",
                    "base_url": "https://api.deepseek.com",
                    "modelo": "deepseek-chat",
                }
            ),
            encoding="utf-8",
        )
        cfg = Config.cargar()
        assert cfg.clave_de("deepseek") == "sk-antigua", cfg.clave_de("deepseek")
        assert cfg.api_key == "sk-antigua"
        assert isinstance(cfg.get("claves"), dict)
        return "ok"
    finally:
        config_mod.RUTA_CONFIG = original


@prueba("Borrar la clave de un proveedor no afecta a los demás")
def _borrar_clave():
    cfg = Config()
    cfg.recordar_clave("deepseek", "sk-a")
    cfg.recordar_clave("openrouter", "sk-b")
    cfg.recordar_clave("openrouter", "")
    assert cfg.clave_de("openrouter") == ""
    assert cfg.clave_de("deepseek") == "sk-a"
    return "ok"


@prueba_red("Catálogo real: hay modelos gratuitos con herramientas")
def _catalogo_real():
    from nexo import openrouter

    modelos = openrouter.modelos_gratuitos()
    assert modelos, "OpenRouter no devolvió modelos gratuitos"
    assert all(m["gratis"] for m in modelos), "se colaron modelos de pago"
    assert all(m["tools"] for m in modelos), "se colaron modelos sin herramientas"
    primero = modelos[0]
    assert primero["id"], primero
    return f"{len(modelos)} gratuitos, ej. {primero['id']}"


@prueba_red("Catálogo real: hay modelos de pago baratos")
def _economicos_real():
    from nexo import openrouter

    modelos = openrouter.modelos_economicos(limite=5, precio_maximo_por_millon=2.0)
    assert modelos, "no se encontraron modelos baratos"
    assert all(not m["gratis"] for m in modelos), "los gratuitos no van en esta lista"
    assert all((m["entrada_millon"] + m["salida_millon"]) <= 2.0 for m in modelos)
    return f"{modelos[0]['id']} a ${modelos[0]['entrada_millon']:.3f}/M"


def resumen() -> int:
    total = len(_resultados)
    bien = sum(1 for _, ok, _ in _resultados if ok)
    mal = total - bien
    print("\n" + "=" * 60)
    print(f"RESUMEN OPENROUTER: {bien}/{total} correctas" + (f", {mal} fallidas" if mal else ""))
    if _omitidas:
        print(f"Omitidas por falta de red: {len(_omitidas)}")
    for nombre, ok, detalle in _resultados:
        if not ok:
            print(f"  · FALLÓ {nombre}: {detalle[:250]}")
    print("=" * 60)
    return 0 if mal == 0 else 1


if __name__ == "__main__":
    sys.exit(resumen())
