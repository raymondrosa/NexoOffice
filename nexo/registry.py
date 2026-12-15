"""Registro central de herramientas del asistente.

Contrato que usan todos los módulos de herramientas:

    from nexo.registry import herramienta, params

    @herramienta(
        nombre="mi_herramienta",
        descripcion="Qué hace, en español, para que el modelo decida cuándo usarla.",
        parametros=params(
            {"ruta": {"type": "string", "description": "Ruta del archivo"}},
            requeridos=["ruta"],
        ),
        confirmar=False,
    )
    def mi_herramienta(ruta: str) -> str:
        ...
        return "texto de observación para el modelo"

Reglas:
  * La función SIEMPRE devuelve un `str` (observación legible por el modelo).
  * Si algo falla, lanza la excepción: `ejecutar()` la convierte en "ERROR: ...".
  * `confirmar=True` pide permiso al usuario antes de ejecutar.
  * `descripcion` y las descripciones de parámetros se escriben en español.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any, Callable, Optional

log = logging.getLogger(__name__)


@dataclass
class Herramienta:
    nombre: str
    descripcion: str
    parametros: dict
    fn: Callable[..., Any]
    confirmar: bool = False
    descripcion_confirmacion: str = ""
    silenciosa: bool = False  # no mostrar "usando herramienta" en la interfaz


_REGISTRO: dict[str, Herramienta] = {}
_confirmador: Optional[Callable[[str, str], bool]] = None


def set_confirmador(fn: Optional[Callable[[str, str], bool]]) -> None:
    """Instala la función que pide permiso al usuario.

    La función recibe (nombre_herramienta, resumen_legible) y devuelve True/False.
    La interfaz la define; en consola se usa input().
    """
    global _confirmador
    _confirmador = fn


def params(propiedades: dict, requeridos: Optional[list[str]] = None) -> dict:
    """Construye un JSON Schema de tipo objeto para los parámetros."""
    return {
        "type": "object",
        "properties": propiedades,
        "required": list(requeridos or []),
        "additionalProperties": False,
    }


def herramienta(
    nombre: str,
    descripcion: str,
    parametros: Optional[dict] = None,
    confirmar: bool = False,
    descripcion_confirmacion: str = "",
    silenciosa: bool = False,
) -> Callable:
    """Decorador que registra una función como herramienta del asistente."""

    def decorador(fn: Callable[..., Any]) -> Callable[..., Any]:
        if nombre in _REGISTRO:
            raise RuntimeError(f"Herramienta duplicada: {nombre}")
        _REGISTRO[nombre] = Herramienta(
            nombre=nombre,
            descripcion=descripcion,
            parametros=parametros or params({}),
            fn=fn,
            confirmar=confirmar,
            descripcion_confirmacion=descripcion_confirmacion,
            silenciosa=silenciosa,
        )
        return fn

    return decorador


def obtener(nombre: str) -> Optional[Herramienta]:
    return _REGISTRO.get(nombre)


def todas() -> list[Herramienta]:
    return list(_REGISTRO.values())


def nombres() -> list[str]:
    return list(_REGISTRO.keys())


def _comprimir(texto: Any, limite: int) -> str:
    """Acorta una descripción sin perder el sentido (ahorra latencia y dinero).

    El modelo necesita saber *para qué* sirve una herramienta, no su ensayo completo;
    el prompt se envía en cada llamada, así que cada carácter cuenta.
    """
    limpio = " ".join(str(texto or "").split())
    if len(limpio) <= limite:
        return limpio
    recorte = limpio[:limite]
    for separador in ("; ", ". ", ", "):
        posicion = recorte.rfind(separador)
        if posicion > limite * 0.55:
            return recorte[:posicion].rstrip() + "…"
    return recorte.rstrip() + "…"


def _comprimir_parametros(parametros: dict, limite: int = 80) -> dict:
    """Copia el esquema de parámetros con las descripciones acortadas."""
    copia = dict(parametros or {})
    propiedades = {}
    for nombre, definicion in (copia.get("properties") or {}).items():
        if isinstance(definicion, dict):
            definicion = dict(definicion)
            if "description" in definicion:
                definicion["description"] = _comprimir(definicion["description"], limite)
        propiedades[nombre] = definicion
    if propiedades:
        copia["properties"] = propiedades
    return copia


def esquemas(
    descripcion_max: int = 160,
    parametro_max: int = 80,
    excluir: Optional[set[str]] = None,
) -> list[dict]:
    """Esquemas en el formato `tools` de la API de OpenAI/DeepSeek.

    Las descripciones se comprimen: menos tokens en cada llamada = respuestas más
    rápidas (el esquema completo viaja en el prompt de todos los turnos).
    `excluir` permite no ofrecer al modelo herramientas cuyo resultado ya está en
    el contexto (por ejemplo, consultar la memoria que se inyecta siempre).
    """
    ocultas = excluir or set()
    return [
        {
            "type": "function",
            "function": {
                "name": h.nombre,
                "description": _comprimir(h.descripcion, descripcion_max),
                "parameters": _comprimir_parametros(h.parametros, parametro_max),
            },
        }
        for h in _REGISTRO.values()
        if h.nombre not in ocultas
    ]


def _resumen_confirmacion(h: Herramienta, argumentos: dict) -> str:
    if h.descripcion_confirmacion:
        try:
            return h.descripcion_confirmacion.format(**argumentos)
        except (KeyError, IndexError, ValueError):
            pass
    partes = [f"{k}: {v}" for k, v in argumentos.items()]
    detalle = "\n".join(partes) if partes else "(sin parámetros)"
    return f"{h.descripcion}\n\n{detalle}"


def ejecutar(nombre: str, argumentos: Optional[dict] = None) -> str:
    """Ejecuta una herramienta y devuelve su observación como texto.

    Nunca lanza excepciones: los errores vuelven al modelo como "ERROR: ...".
    """
    argumentos = dict(argumentos or {})
    h = _REGISTRO.get(nombre)
    if h is None:
        disponibles = ", ".join(sorted(_REGISTRO)) or "ninguna"
        return f"ERROR: la herramienta '{nombre}' no existe. Disponibles: {disponibles}"

    if h.confirmar and _confirmador is not None:
        resumen = _resumen_confirmacion(h, argumentos)
        try:
            permitido = _confirmador(h.nombre, resumen)
        except Exception as exc:  # noqa: BLE001 - una interfaz rota no debe colgar
            log.exception("Fallo el confirmador")
            return f"ERROR: no se pudo pedir confirmación al usuario ({exc}). No se ejecutó la acción."
        if not permitido:
            return "El usuario DENEGÓ el permiso. No se ejecutó la acción. Pídele una alternativa."

    try:
        resultado = h.fn(**argumentos)
    except TypeError as exc:
        return f"ERROR: parámetros inválidos para '{nombre}': {exc}"
    except Exception as exc:  # noqa: BLE001 - el error es información para el modelo
        log.exception("Error en herramienta %s", nombre)
        return f"ERROR en '{nombre}': {type(exc).__name__}: {exc}"

    if resultado is None:
        return "Listo (sin más detalles)."
    texto = resultado if isinstance(resultado, str) else json.dumps(resultado, ensure_ascii=False)
    # Evita observaciones gigantes que revienten el contexto.
    limite = 12000
    if len(texto) > limite:
        texto = texto[:limite] + f"\n... [recortado, {len(texto)} caracteres en total]"
    return texto
