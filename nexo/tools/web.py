"""Herramientas web: búsqueda, lectura de páginas, enlaces y descargas.

Estrategia de búsqueda:
  1. Si el usuario configura una clave de búsqueda (Tavily o Brave), se usa esa API.
  2. Si no, se usa la librería ``ddgs`` (DuckDuckGo y respaldos), que es estable y
     gratuita; después Bing y, como último recurso, la API de Wikipedia.
La lectura de una URL concreta prueba primero la descarga directa y, si la página
bloquea o depende de JavaScript, usa el lector público r.jina.ai como respaldo.
"""

from __future__ import annotations

import base64
import html
import logging
import re
import time
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urljoin, urlparse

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
CABECERAS_ALT = {
    "User-Agent": "NexoOffice/1.0 (asistente personal de escritorio)",
    "Accept-Language": "es-ES,es;q=0.9,en;q=0.7",
}
TIMEOUT = 20
TIMEOUT_BUSQUEDA = 12
PRESUPUESTO_BUSQUEDA = 40.0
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
    # Los resultados de Bing son redirecciones /ck/a?...&u=a1<base64url>.
    if "bing.com/ck/a" in href:
        try:
            parametros = parse_qs(urlparse(href).query)
            destino = (parametros.get("u") or [""])[0]
            if destino.startswith("a1"):
                codificado = destino[2:]
                codificado += "=" * (-len(codificado) % 4)
                return base64.urlsafe_b64decode(codificado).decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            pass
    return href


def _sopa(respuesta, tipo: str = "html.parser"):
    """BeautifulSoup desde bytes: respeta el charset real de la página."""
    from bs4 import BeautifulSoup

    return BeautifulSoup(respuesta.content, tipo)


def _buscar_ddgs(consulta: str, limite: int) -> list[dict]:
    """Búsqueda con la librería ddgs (DuckDuckGo y respaldos automáticos)."""
    try:
        from ddgs import DDGS
    except ImportError:
        try:
            from duckduckgo_search import DDGS  # type: ignore[no-redef]
        except ImportError:
            return []
    resultados: list[dict] = []
    try:
        encontrados = DDGS().text(consulta, max_results=limite) or []
    except Exception as exc:  # noqa: BLE001
        log.debug("ddgs falló: %s", exc)
        return []
    for item in encontrados:
        url = str(item.get("href") or item.get("url") or "").strip()
        if not url.startswith(("http://", "https://")):
            continue
        resultados.append(
            {
                "titulo": " ".join(str(item.get("title") or "").split()),
                "url": url,
                "resumen": " ".join(
                    str(item.get("body") or item.get("snippet") or "").split()
                ),
            }
        )
        if len(resultados) >= limite:
            break
    return resultados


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
    sopa = _sopa(respuesta)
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
    sopa = _sopa(respuesta)
    resultados: list[dict] = []
    for bloque in sopa.select("li.b_algo"):
        enlace = bloque.select_one("h2 a")
        if enlace is None:
            continue
        parrafo = bloque.select_one("p")
        resultados.append(
            {
                "titulo": " ".join(enlace.get_text(" ", strip=True).split()),
                "url": _normalizar_enlace(enlace.get("href", "")),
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


def _intentar_busqueda(consulta: str, limite: int) -> tuple[str, list[dict], list[str]]:
    """Prueba los motores en orden y devuelve (fuente, resultados, errores)."""
    clave, motor = _clave_y_motor()
    intentos: list[tuple[str, object]] = []
    if clave and motor in ("auto", "tavily"):
        intentos.append(("Tavily", lambda: _buscar_tavily(consulta, limite, clave)))
    if clave and motor == "brave":
        intentos.append(("Brave", lambda: _buscar_brave(consulta, limite, clave)))
    if motor in ("auto", "gratis"):
        intentos.extend(
            [
                ("DuckDuckGo", lambda: _buscar_ddgs(consulta, limite)),
                ("Bing", lambda: _buscar_bing(consulta, limite)),
                ("DuckDuckGo (HTML)", lambda: _buscar_ddg(consulta, limite)),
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
        return nombre, resultados, errores
    return "", [], errores


def _pista_busqueda(clave: str) -> str:
    if clave:
        return ""
    return (
        "\nSugerencia para el usuario: puede añadir una clave gratuita de búsqueda "
        "(Tavily o Brave) en Ajustes → Búsqueda web."
    )


@herramienta(
    nombre="buscar_web",
    descripcion=(
        "Busca en Internet y devuelve resultados (título, enlace y resumen). Úsalo para "
        "información actual, noticias, precios o datos que no conozcas de memoria. "
        "Después puedes leer una página con leer_pagina o usar investigar_web para que "
        "busque y lea las mejores páginas automáticamente."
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
    nombre, resultados, errores = _intentar_busqueda(consulta, limite)
    if resultados:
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

    clave, _ = _clave_y_motor()
    return (
        "ERROR: no pude obtener resultados de búsqueda ("
        + "; ".join(errores or ["sin respuesta"])
        + "). La red puede estar bloqueando los buscadores; si tienes una URL concreta, "
        "puedo leerla con leer_pagina." + _pista_busqueda(clave)
    )


def _obtener_pagina(direccion: str):
    """Descarga una URL probando primero un navegador y luego un agente propio."""
    requests = _requests()
    ultimo = "sin conexión"
    for cabeceras in (CABECERAS, CABECERAS_ALT):
        try:
            respuesta = requests.get(
                direccion, headers=cabeceras, timeout=TIMEOUT, allow_redirects=True
            )
            if respuesta.status_code in (401, 403, 429, 500, 502, 503, 504):
                ultimo = f"HTTP {respuesta.status_code}"
                continue
            respuesta.raise_for_status()
            return respuesta, ""
        except Exception as exc:  # noqa: BLE001
            ultimo = f"{type(exc).__name__}: {exc}"
    return None, ultimo


def _extraer_html(contenido: bytes, direccion: str) -> tuple[str, str]:
    """Título y texto principal de una página HTML (desde bytes)."""
    from bs4 import BeautifulSoup

    sopa = BeautifulSoup(contenido, "html.parser")
    for etiqueta in sopa(
        ["script", "style", "noscript", "nav", "footer", "header", "aside", "form", "svg"]
    ):
        etiqueta.decompose()
    titulo = sopa.title.get_text(strip=True) if sopa.title else direccion
    contenedor = sopa.find("main") or sopa.find("article") or sopa.body or sopa
    return titulo, _limpiar(contenedor.get_text("\n", strip=True))


def _leer_con_jina(direccion: str, limite: int) -> tuple[str, str] | None:
    """Lector web externo (r.jina.ai): sirve para páginas con JavaScript y PDFs."""
    try:
        requests = _requests()
        respuesta = requests.get(
            "https://r.jina.ai/" + direccion,
            headers={"User-Agent": CABECERAS["User-Agent"], "Accept": "text/plain"},
            timeout=30,
        )
        if respuesta.status_code != 200:
            return None
        crudo = respuesta.text or ""
    except Exception as exc:  # noqa: BLE001
        log.debug("El lector web externo falló: %s", exc)
        return None
    titulo = direccion
    for linea in crudo.splitlines()[:20]:
        if linea.startswith("Title:"):
            titulo = linea.split(":", 1)[1].strip() or titulo
            break
    marca = "Markdown Content:"
    if marca in crudo:
        cuerpo = crudo.split(marca, 1)[1]
    else:
        cuerpo = "\n".join(
            linea
            for linea in crudo.splitlines()
            if not linea.startswith(
                ("Title:", "URL Source:", "Published Time:", "Warning:", "Number of Pages:")
            )
        )
    cuerpo = _limpiar(cuerpo)
    if not cuerpo:
        return None
    return titulo, cuerpo[: max(1, int(limite))]


@herramienta(
    nombre="leer_pagina",
    descripcion=(
        "Lee una página web (o un PDF) por su URL y devuelve el texto principal limpio. "
        "Si la página bloquea o depende de JavaScript, usa un lector web de respaldo. "
        "Úsalo para leer el contenido de un resultado de búsqueda."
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

    respuesta, error = _obtener_pagina(direccion)
    usados_jina = False
    titulo, texto = direccion, ""
    if respuesta is not None:
        tipo = respuesta.headers.get("Content-Type", "")
        es_pdf = "application/pdf" in tipo or urlparse(direccion).path.lower().endswith(".pdf")
        if es_pdf:
            leido = _leer_con_jina(direccion, limite)
            if leido is None:
                return (
                    f"La URL apunta a un PDF ({tipo or 'PDF'}) y no pude extraer su texto. "
                    "Puedes usar descargar_archivo y luego leerlo localmente."
                )
            titulo, texto = leido
            usados_jina = True
        elif "text/plain" in tipo or "application/json" in tipo:
            titulo = direccion
            texto = respuesta.content.decode(respuesta.encoding or "utf-8", "replace")
        elif not tipo or "html" in tipo or "xml" in tipo:
            titulo, texto = _extraer_html(respuesta.content, direccion)
        else:
            return (
                f"El contenido no es una página HTML (tipo: {tipo}). "
                "Usa descargar_archivo si quieres guardarlo."
            )

    # Si no se pudo descargar, vino vacía, parece depender de JavaScript o es una
    # página de bloqueo, se prueba el lector web externo (también lee PDFs).
    bajo = texto.lower()
    bloqueada = any(
        pista in bajo
        for pista in (
            "access denied",
            "you don't have permission",
            "enable javascript",
            "captcha",
            "just a moment",
            "cf-browser-verification",
        )
    )
    necesita_respaldo = (
        respuesta is None
        or not texto.strip()
        or len(texto.strip()) < 120
        or ("javascript" in bajo and len(texto) < 800)
        or (bloqueada and len(texto) < 3000)
    )
    if not usados_jina and necesita_respaldo:
        leido = _leer_con_jina(direccion, max(limite, 4000))
        if leido is not None and (
            respuesta is None or len(leido[1].strip()) > len(texto.strip())
        ):
            titulo, texto = leido[0], leido[1][:limite]
            usados_jina = True

    if not texto.strip():
        if error:
            return f"ERROR al leer la página: {error}"
        return f"La página {direccion} no tiene texto legible (¿requiere JavaScript?)."

    nota = ""
    if len(texto) > limite:
        nota = f"\n\n[... recortado: se muestran {limite} de {len(texto)} caracteres]"
        texto = texto[:limite]
    if usados_jina:
        nota += "\n\n[Contenido obtenido con el lector web externo r.jina.ai]"
    return f"{titulo}\n{direccion}\n\n{texto}{nota}"


@herramienta(
    nombre="investigar_web",
    descripcion=(
        "Busca en Internet y lee automáticamente las mejores páginas: devuelve los "
        "resultados y un extracto del contenido de cada una, con sus URLs. Úsala cuando "
        "necesites información actual, comparar fuentes, resolver una duda de la web o "
        "cuando el usuario pida buscar o navegar. Luego responde citando las URLs."
    ),
    parametros=params(
        {
            "consulta": {"type": "string", "description": "Qué investigar, en lenguaje natural."},
            "max_paginas": {
                "type": "integer",
                "description": "Cuántas páginas leer (1-4, por defecto 2).",
            },
            "max_caracteres": {
                "type": "integer",
                "description": "Máximo de caracteres por página (800-6000, por defecto 3000).",
            },
        },
        ["consulta"],
    ),
)
def investigar_web(consulta: str, max_paginas: int = 2, max_caracteres: int = 3000) -> str:
    consulta = " ".join(str(consulta or "").split())
    if not consulta:
        return "ERROR: la consulta está vacía."
    paginas = max(1, min(int(max_paginas or 2), 4))
    limite = max(800, min(int(max_caracteres or 3000), 6000))
    nombre, resultados, errores = _intentar_busqueda(consulta, 5)
    if not resultados:
        clave, _ = _clave_y_motor()
        return (
            "ERROR: no pude buscar en Internet ("
            + "; ".join(errores or ["sin respuesta"])
            + ")." + _pista_busqueda(clave)
        )

    lineas = [f"Investigación para «{consulta}» (fuente: {nombre}):", "", "Resultados:"]
    for indice, resultado in enumerate(resultados, 1):
        lineas.append(f"{indice}. {resultado.get('titulo', '')}")
        if resultado.get("url"):
            lineas.append(f"   {resultado['url']}")
        if resultado.get("resumen"):
            lineas.append(f"   {resultado['resumen'][:300]}")

    leidas = 0
    for resultado in resultados:
        if leidas >= paginas:
            break
        direccion = str(resultado.get("url") or "").strip()
        if not direccion:
            continue
        contenido = leer_pagina(direccion, limite)
        if contenido.startswith("ERROR"):
            continue
        leidas += 1
        lineas.append(
            f"\n--- Página {leidas}: {resultado.get('titulo') or direccion} ---"
        )
        lineas.append(f"URL: {direccion}")
        lineas.append(contenido[:limite])

    if leidas == 0:
        lineas.append("\n(No pude leer el contenido de las páginas; revisa los resultados de arriba.)")
    else:
        lineas.append(
            f"\n[Se leyeron {leidas} página(s). Cita las URLs en tu respuesta y distingue "
            "lo que dice cada fuente.]"
        )
    return "\n".join(lineas)[:20000]


@herramienta(
    nombre="enlaces_pagina",
    descripcion=(
        "Lista los enlaces (texto y URL) de una página para seguir navegando. Úsala "
        "cuando necesites abrir una sección, un artículo relacionado o una fuente "
        "enlazada desde la página que estás leyendo."
    ),
    parametros=params(
        {
            "url": {"type": "string", "description": "Dirección de la página."},
            "max_enlaces": {
                "type": "integer",
                "description": "Cuántos enlaces devolver (1-50, por defecto 25).",
            },
        },
        ["url"],
    ),
)
def enlaces_pagina(url: str, max_enlaces: int = 25) -> str:
    direccion = str(url or "").strip()
    if not direccion:
        return "ERROR: falta la URL."
    if not direccion.lower().startswith(("http://", "https://")):
        direccion = "https://" + direccion
    respuesta, error = _obtener_pagina(direccion)
    if respuesta is None:
        return f"ERROR al leer la página: {error}"
    from bs4 import BeautifulSoup

    try:
        sopa = BeautifulSoup(respuesta.content, "html.parser")
    except Exception as exc:  # noqa: BLE001
        return f"ERROR al analizar la página: {type(exc).__name__}: {exc}"
    tope = max(1, min(int(max_enlaces or 25), 50))
    vistos: set[str] = set()
    lineas: list[str] = []
    for enlace in sopa.find_all("a", href=True):
        href = str(enlace.get("href") or "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        absoluto = urljoin(direccion, href)
        if not absoluto.startswith(("http://", "https://")):
            continue
        limpio = absoluto.split("#", 1)[0]
        if limpio in vistos:
            continue
        vistos.add(limpio)
        texto = " ".join(enlace.get_text(" ", strip=True).split())[:110] or limpio
        lineas.append(f"- {texto}\n  {limpio}")
        if len(lineas) >= tope:
            break
    titulo = sopa.title.get_text(strip=True) if sopa.title else direccion
    if not lineas:
        return f"La página «{titulo}» no tiene enlaces utilizables."
    return f"Enlaces de «{titulo}» ({direccion}):\n\n" + "\n".join(lineas)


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
