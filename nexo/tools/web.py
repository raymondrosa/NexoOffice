"""Herramientas web: búsqueda, lectura de páginas y descargas.

Sobre la búsqueda: los buscadores que sirven HTML (Google, Bing, DDG) bloquean a los
bots desde muchas redes y exigen JavaScript, así que no es fiable depender de uno solo.
Estrategia:
  1. Si el usuario configura una clave de búsqueda (Tavily o Brave), se usa esa API.
  2. Si no, se intenta DuckDuckGo y Bing (a veces funcionan) y, como respaldo real,
     la API de Wikipedia, que sí es estable y gratuita.
La lectura de una URL concreta (`leer_pagina`) funciona siempre que la página exista.
"""

from __future__ import annotations

import html
import logging
import re
import time
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

from .. import rutas
from ..registry import herramienta, params

log = logging.getLogger(__name__)

CABECERAS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "es-ES,es;q=0.9,en;q=0.7",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}
TIMEOUT = 20
TIMEOUT_BUSQUEDA = 10
PRESUPUESTO_BUSQUEDA = 30.0
MAX_DESCARGA_MB = 300


def _requests():
    import requests

    return requests


def _limpiar(texto: str) -> str:
    texto = re.sub(r"[ \t\u00a0]+", " ", texto or "")
    texto = re.sub(r"\n{3,}", "\n\n", texto)
    return texto.strip()


def _plano(marcado: str) -> str:
    """Quita etiquetas HTML y decodifica entidades."""
    texto = re.sub(r"<[^>]+>", "", marcado or "")
    return " ".join(html.unescape(texto).split())


# ----------------------------------------------------------------------
#  Motores
# ----------------------------------------------------------------------
def _normalizar_enlace(href: str) -> str:
    href = (href or "").strip()
    if href.startswith("//"):
        return "https:" + href
    if "duckduckgo.com/l/?uddg=" in href:
        try:
            return unquote(href.split("uddg=", 1)[1].split("&", 1)[0])
        except (IndexError, ValueError):
            return href
    return href


def _buscar_ddg(consulta: str, limite: int) -> list[dict]:
    requests = _requests()
    respuesta = requests.get(
        "https://html.duckduckgo.com/html/",
        params={"q": consulta, "kl": "es-es"},
        headers=CABECERAS,
        timeout=TIMEOUT_BUSQUEDA,
    )
    if respuesta.status_code != 200:
        return []
    from bs4 import BeautifulSoup

    sopa = BeautifulSoup(respuesta.text, "html.parser")
    resultados: list[dict] = []
    for bloque in sopa.select("div.result"):
        enlace = bloque.select_one("a.result__a")
        if enlace is None:
            continue
        resumen = bloque.select_one(".result__snippet")
        resultados.append(
            {
                "titulo": " ".join(enlace.get_text(" ", strip=True).split()),
                "url": _normalizar_enlace(enlace.get("href", "")),
                "resumen": " ".join(resumen.get_text(" ", strip=True).split()) if resumen else "",
            }
        )
        if len(resultados) >= limite:
            break
    return resultados


def _buscar_bing(consulta: str, limite: int) -> list[dict]:
    requests = _requests()
    respuesta = requests.get(
        "https://www.bing.com/search",
        params={"q": consulta, "setlang": "es"},
        headers=CABECERAS,
        timeout=TIMEOUT_BUSQUEDA,
    )
    if respuesta.status_code != 200:
        return []
    from bs4 import BeautifulSoup

    sopa = BeautifulSoup(respuesta.text, "html.parser")
    resultados: list[dict] = []
    for bloque in sopa.select("li.b_algo"):
        enlace = bloque.select_one("h2 a")
        if enlace is None:
            continue
        parrafo = bloque.select_one("p")
        resultados.append(
            {
                "titulo": " ".join(enlace.get_text(" ", strip=True).split()),
                "url": enlace.get("href", ""),
                "resumen": " ".join(parrafo.get_text(" ", strip=True).split()) if parrafo else "",
            }
        )
        if len(resultados) >= limite:
            break
    return resultados


def _buscar_wikipedia(consulta: str, limite: int, idioma: str = "es") -> list[dict]:
    requests = _requests()
    respuesta = requests.get(
        f"https://{idioma}.wikipedia.org/w/api.php",
        params={
            "action": "query",
            "list": "search",
            "srsearch": consulta,
            "format": "json",
            "srlimit": max(1, min(limite, 10)),
            "utf8": 1,
        },
        headers={"User-Agent": "Nexo/1.0 (asistente personal de escritorio)"},
        timeout=TIMEOUT_BUSQUEDA,
    )
    respuesta.raise_for_status()
    datos = respuesta.json()
    resultados: list[dict] = []
    for item in datos.get("query", {}).get("search", []):
        titulo = item.get("title", "")
        resultados.append(
            {
                "titulo": titulo,
                "url": f"https://{idioma}.wikipedia.org/wiki/{quote(titulo.replace(' ', '_'))}",
                "resumen": _plano(item.get("snippet", "")),
            }
        )
    return resultados


def _buscar_tavily(consulta: str, limite: int, clave: str) -> list[dict]:
    requests = _requests()
    respuesta = requests.post(
        "https://api.tavily.com/search",
        json={
            "api_key": clave,
            "query": consulta,
            "max_results": max(1, min(limite, 10)),
            "search_depth": "basic",
            "include_answer": True,
        },
        headers={"Content-Type": "application/json"},
        timeout=30,
    )
    respuesta.raise_for_status()
    datos = respuesta.json()
    resultados: list[dict] = []
    respuesta_ia = (datos.get("answer") or "").strip()
    if respuesta_ia:
        resultados.append(
            {"titulo": "(respuesta sintetizada por Tavily)", "url": "", "resumen": respuesta_ia}
        )
    for item in datos.get("results", [])[:limite]:
        resultados.append(
            {
                "titulo": item.get("title", ""),
                "url": item.get("url", ""),
                "resumen": (item.get("content") or "")[:400],
            }
        )
    return resultados


def _buscar_brave(consulta: str, limite: int, clave: str) -> list[dict]:
    requests = _requests()
    respuesta = requests.get(
        "https://api.search.brave.com/res/v1/web/search",
        params={"q": consulta, "count": max(1, min(limite, 10)), "country": "es"},
        headers={
            "Accept": "application/json",
            "X-Subscription-Token": clave,
        },
        timeout=30,
    )
    respuesta.raise_for_status()
    datos = respuesta.json()
    resultados: list[dict] = []
    for item in (datos.get("web", {}) or {}).get("results", [])[:limite]:
        resultados.append(
            {
                "titulo": item.get("title", ""),
                "url": item.get("url", ""),
                "resumen": _plano(item.get("description", "")),
            }
        )
    return resultados


def _clave_y_motor() -> tuple[str, str]:
    cfg = rutas.config_actual()
    if cfg is None:
        return "", "auto"
    clave = str(getattr(cfg, "clave_busqueda", "") or "").strip()
    motor = str(getattr(cfg, "motor_busqueda", "auto") or "auto").strip().lower()
    return clave, motor


@herramienta(
    nombre="buscar_web",
    descripcion=(
        "Busca en Internet y devuelve resultados (título, enlace y resumen). Úsalo para "
        "información actual, noticias, precios o datos que no conozcas de memoria. "
        "Después puedes leer una página completa con leer_pagina."
    ),
    parametros=params(
        {
            "consulta": {"type": "string", "description": "Qué buscar, en lenguaje natural."},
            "max_resultados": {
                "type": "integer",
                "description": "Cantidad de resultados (1-10, por defecto 6).",
            },
        },
        ["consulta"],
    ),
)
def buscar_web(consulta: str, max_resultados: int = 6) -> str:
    consulta = " ".join(str(consulta or "").split())
    if not consulta:
        return "ERROR: la consulta está vacía."
    limite = max(1, min(int(max_resultados or 6), 10))
    clave, motor = _clave_y_motor()

    intentos: list[tuple[str, object]] = []
    if clave and motor in ("auto", "tavily"):
        intentos.append(("Tavily", lambda: _buscar_tavily(consulta, limite, clave)))
    if clave and motor == "brave":
        intentos.append(("Brave", lambda: _buscar_brave(consulta, limite, clave)))
    if motor in ("auto", "gratis"):
        intentos.extend(
            [
                ("DuckDuckGo", lambda: _buscar_ddg(consulta, limite)),
                ("Bing", lambda: _buscar_bing(consulta, limite)),
            ]
        )
    intentos.extend(
        [
            ("Wikipedia (es)", lambda: _buscar_wikipedia(consulta, limite, "es")),
            ("Wikipedia (en)", lambda: _buscar_wikipedia(consulta, limite, "en")),
        ]
    )

    errores: list[str] = []
    inicio = time.monotonic()
    for nombre, funcion in intentos:
        if time.monotonic() - inicio > PRESUPUESTO_BUSQUEDA:
            errores.append("se agotó el tiempo de búsqueda")
            break
        try:
            resultados = funcion()  # type: ignore[operator]
        except Exception as exc:  # noqa: BLE001
            errores.append(f"{nombre}: {type(exc).__name__}")
            continue
        if not resultados:
            errores.append(f"{nombre}: sin resultados")
            continue

        lineas = [f"Resultados para «{consulta}» (fuente: {nombre}):"]
        for i, r in enumerate(resultados, 1):
            lineas.append(f"\n{i}. {r['titulo']}")
            if r.get("url"):
                lineas.append(f"   {r['url']}")
            if r.get("resumen"):
                lineas.append(f"   {r['resumen'][:350]}")
        if nombre.startswith("Wikipedia"):
            lineas.append(
                "\n(Nota: resultados enciclopédicos; si necesitas algo más específico, "
                "pide o abre una URL concreta con leer_pagina.)"
            )
        return "\n".join(lineas)

    pista = (
        ""
        if clave
        else (
            "\nSugerencia para el usuario: puede añadir una clave gratuita de búsqueda "
            "(Tavily o Brave) en Ajustes → Búsqueda web."
        )
    )
    return (
        "ERROR: no pude obtener resultados de búsqueda ("
        + "; ".join(errores)
        + "). La red puede estar bloqueando los buscadores; si tienes una URL concreta, "
        "puedo leerla con leer_pagina." + pista
    )


@herramienta(
    nombre="leer_pagina",
    descripcion=(
        "Descarga una página web y devuelve su texto principal limpio (sin menús ni "
        "publicidad). Úsalo para leer el contenido completo de un resultado."
    ),
    parametros=params(
        {
            "url": {"type": "string", "description": "Dirección de la página a leer."},
            "max_caracteres": {
                "type": "integer",
                "description": "Máximo de caracteres a devolver (por defecto 8000).",
            },
        },
        ["url"],
    ),
)
def leer_pagina(url: str, max_caracteres: int = 8000) -> str:
    direccion = str(url or "").strip()
    if not direccion:
        return "ERROR: falta la URL."
    if not direccion.lower().startswith(("http://", "https://")):
        direccion = "https://" + direccion
    limite = max(500, min(int(max_caracteres or 8000), 30000))

    try:
        requests = _requests()
        from bs4 import BeautifulSoup

        respuesta = requests.get(direccion, headers=CABECERAS, timeout=TIMEOUT)
        respuesta.raise_for_status()
        tipo = respuesta.headers.get("Content-Type", "")
        if "application/pdf" in tipo or direccion.lower().endswith(".pdf"):
            return (
                f"La URL apunta a un PDF ({tipo}). Usa descargar_archivo para guardarlo "
                f"y luego ábrelo; no puedo extraer su texto directamente."
            )
        if "text/plain" in tipo:
            titulo = direccion
            texto = respuesta.text
        else:
            if tipo and "html" not in tipo and "xml" not in tipo:
                return (
                    f"El contenido no es una página HTML (tipo: {tipo}). "
                    f"Usa descargar_archivo si quieres guardarlo."
                )
            sopa = BeautifulSoup(respuesta.text, "html.parser")
            for etiqueta in sopa(
                ["script", "style", "noscript", "nav", "footer", "header", "aside", "form", "svg"]
            ):
                etiqueta.decompose()
            titulo = sopa.title.get_text(strip=True) if sopa.title else direccion
            contenedor = sopa.find("main") or sopa.find("article") or sopa.body or sopa
            texto = _limpiar(contenedor.get_text("\n", strip=True))
    except Exception as exc:  # noqa: BLE001
        return f"ERROR al leer la página: {type(exc).__name__}: {exc}"

    if not texto:
        return f"La página {direccion} no tiene texto legible (¿requiere JavaScript?)."

    nota = ""
    if len(texto) > limite:
        nota = f"\n\n[... recortado: se muestran {limite} de {len(texto)} caracteres]"
        texto = texto[:limite]
    return f"{titulo}\n{direccion}\n\n{texto}{nota}"


@herramienta(
    nombre="descargar_archivo",
    descripcion=(
        "Descarga un archivo de Internet (documento, imagen, instalador, etc.) y lo "
        "guarda en la computadora. Devuelve la ruta del archivo descargado."
    ),
    parametros=params(
        {
            "url": {"type": "string", "description": "Enlace directo al archivo."},
            "destino": {
                "type": "string",
                "description": "Carpeta o ruta donde guardar. Vacío = carpeta de trabajo\\Descargas.",
            },
        },
        ["url"],
    ),
    confirmar=True,
    descripcion_confirmacion="Se descargará un archivo de Internet:\n{url}\n\nDestino: {destino}",
)
def descargar_archivo(url: str, destino: str = "") -> str:
    direccion = str(url or "").strip()
    if not direccion:
        return "ERROR: falta la URL."

    requests = _requests()
    try:
        respuesta = requests.get(direccion, headers=CABECERAS, stream=True, timeout=TIMEOUT)
        respuesta.raise_for_status()
    except Exception as exc:  # noqa: BLE001
        return f"ERROR al descargar: {type(exc).__name__}: {exc}"

    nombre = ""
    disposicion = respuesta.headers.get("Content-Disposition", "")
    coincidencia = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)"?', disposicion, re.I)
    if coincidencia:
        nombre = unquote(coincidencia.group(1)).strip()
    if not nombre:
        nombre = unquote(Path(urlparse(direccion).path).name) or "descarga"
    nombre = re.sub(r'[<>:"/\\|?*]', "_", nombre)[:120]

    if destino.strip():
        base = rutas.resolver(destino)
        if base.suffix and not base.is_dir():
            objetivo = base
        else:
            objetivo = base / nombre
    else:
        objetivo = rutas.carpeta_trabajo() / "Descargas" / nombre
    objetivo.parent.mkdir(parents=True, exist_ok=True)
    objetivo = rutas.sin_sobrescribir(objetivo)

    limite = MAX_DESCARGA_MB * 1024 * 1024
    descargado = 0
    try:
        with objetivo.open("wb") as f:
            for trozo in respuesta.iter_content(chunk_size=65536):
                if not trozo:
                    continue
                descargado += len(trozo)
                if descargado > limite:
                    f.close()
                    objetivo.unlink(missing_ok=True)
                    return f"ERROR: el archivo supera el límite de {MAX_DESCARGA_MB} MB."
                f.write(trozo)
    except Exception as exc:  # noqa: BLE001
        objetivo.unlink(missing_ok=True)
        return f"ERROR al guardar la descarga: {type(exc).__name__}: {exc}"

    return f"Listo. Descargado ({rutas.tamano_legible(descargado)}) en: {objetivo}"
