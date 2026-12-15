"""Pruebas del catálogo de voces neuronales (masculinas, femeninas e inglés).

Ejecutar:  python -m pruebas.test_voces
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from nexo import voces  # noqa: E402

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


@prueba("Hay varias voces masculinas españolas profesionales")
def _masculinas():
    masculinas = [voz for voz in voces.listar("es") if voz.genero == "M"]
    assert len(masculinas) >= 8, len(masculinas)
    for voz in masculinas:
        assert voz.id.endswith("Neural"), voz
        assert voz.id.startswith("es-"), voz
        assert "(M ·" in voz.etiqueta, voz.etiqueta
    return f"{len(masculinas)} masculinas"


@prueba("El catálogo tiene voces femeninas e inglesas")
def _resto():
    femeninas = [voz for voz in voces.listar("es") if voz.genero == "F"]
    inglesas = voces.listar("en")
    assert len(femeninas) >= 4, len(femeninas)
    assert len(inglesas) >= 6, len(inglesas)
    assert any(voz.genero == "M" for voz in inglesas), "falta una voz inglesa masculina"
    return f"{len(femeninas)} femeninas, {len(inglesas)} inglesas"


@prueba("Ids y etiquetas son únicos y consistentes")
def _unicos():
    ids = [voz.id for voz in voces.CATALOGO]
    etiquetas = [voz.etiqueta for voz in voces.CATALOGO]
    assert len(ids) == len(set(ids)), "ids repetidos"
    assert len(etiquetas) == len(set(etiquetas)), "etiquetas repetidas"
    for voz in voces.CATALOGO:
        assert voces.por_id(voz.id) is voz
        assert voces.etiqueta_de(voz.id) == voz.etiqueta
        assert voces.id_desde_etiqueta(voz.etiqueta) == voz.id
        assert voces.genero_de(voz.id) == voz.genero
    return f"{len(ids)} voces"


@prueba("La voz inglesa automática coincide en género")
def _ingles_auto():
    assert voces.voz_ingles_para("es-ES-AlvaroNeural") == voces.VOZ_EN_MASCULINO
    assert voces.voz_ingles_para("es-MX-JorgeNeural") == voces.VOZ_EN_MASCULINO
    assert voces.voz_ingles_para("es-MX-DaliaNeural") == voces.VOZ_EN_FEMENINO
    # Una elección explícita manda.
    assert voces.voz_ingles_para("es-MX-DaliaNeural", "en-GB-RyanNeural") == "en-GB-RyanNeural"
    return "género emparejado"


@prueba("Las voces por defecto existen en el catálogo")
def _defectos():
    assert voces.por_id(voces.VOZ_ES_DEFECTO) is not None
    assert voces.por_id(voces.VOZ_EN_FEMENINO) is not None
    assert voces.por_id(voces.VOZ_EN_MASCULINO) is not None
    assert voces.genero_de(voces.VOZ_ES_DEFECTO) == "F"
    assert voces.genero_de(voces.VOZ_EN_MASCULINO) == "M"
    return "ok"


@prueba("Están las voces de Puerto Rico (Karina y Víctor)")
def _puerto_rico():
    boricuas = [voz for voz in voces.listar("es") if voz.pais == "Puerto Rico"]
    assert len(boricuas) == 2, boricuas
    assert {voz.id for voz in boricuas} == {
        "es-PR-KarinaNeural",
        "es-PR-VictorNeural",
    }, boricuas
    assert {voz.genero for voz in boricuas} == {"M", "F"}
    return "Karina (F) y Víctor (M)"


def resumen() -> int:
    total = len(_resultados)
    bien = sum(1 for _, ok, _ in _resultados if ok)
    mal = total - bien
    print("\n" + "=" * 60)
    print(f"RESUMEN VOCES: {bien}/{total} correctas" + (f", {mal} fallidas" if mal else ""))
    for nombre, ok, detalle in _resultados:
        if not ok:
            print(f"  · FALLÓ {nombre}: {detalle[:250]}")
    print("=" * 60)
    return 0 if mal == 0 else 1


if __name__ == "__main__":
    sys.exit(resumen())
