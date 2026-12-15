"""Herramientas del sistema: comandos, programas, capturas e información del equipo."""

from __future__ import annotations

import datetime
import logging
import os
import platform
import shutil
import subprocess
import webbrowser
from pathlib import Path

from .. import rutas
from ..registry import herramienta, params

log = logging.getLogger(__name__)

MAX_SALIDA = 12000


def _shell() -> str:
    return shutil.which("pwsh") or shutil.which("powershell") or "powershell.exe"


def _decodificar(datos: bytes) -> str:
    for codificacion in ("utf-8", "cp850", "cp1252"):
        try:
            return datos.decode(codificacion)
        except UnicodeDecodeError:
            continue
    return datos.decode("utf-8", errors="replace")


@herramienta(
    nombre="ejecutar_powershell",
    descripcion=(
        "Ejecuta un comando de PowerShell en la computadora y devuelve su salida. "
        "Úsalo para consultar información del sistema, gestionar procesos, servicios, "
        "red, o automatizar algo que no cubran otras herramientas. El usuario confirma "
        "antes de ejecutarlo."
    ),
    parametros=params(
        {
            "comando": {"type": "string", "description": "Comando de PowerShell a ejecutar."},
            "tiempo_maximo": {
                "type": "integer",
                "description": "Segundos máximos de ejecución (por defecto 90).",
            },
            "carpeta": {
                "type": "string",
                "description": "Carpeta donde ejecutarlo. Vacío = carpeta de trabajo.",
            },
        },
        ["comando"],
    ),
    confirmar=True,
    descripcion_confirmacion="Se ejecutará este comando en PowerShell:\n\n{comando}",
)
def ejecutar_powershell(comando: str, tiempo_maximo: int = 90, carpeta: str = "") -> str:
    if not str(comando or "").strip():
        return "ERROR: el comando está vacío."
    limite = max(5, min(int(tiempo_maximo or 90), 600))
    directorio = rutas.resolver(carpeta) if carpeta else rutas.carpeta_trabajo()

    orden = [
        _shell(),
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-Command",
        "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; "
        + " ".join(str(comando).splitlines()),
    ]
    try:
        proceso = subprocess.run(
            orden,
            capture_output=True,
            timeout=limite,
            cwd=str(directorio),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired:
        return f"ERROR: el comando superó el tiempo máximo de {limite} s y se canceló."
    except OSError as exc:
        return f"ERROR al invocar PowerShell: {exc}"

    salida = _decodificar(proceso.stdout).strip()
    errores = _decodificar(proceso.stderr).strip()
    partes = []
    if salida:
        partes.append(salida)
    if errores:
        partes.append(f"[stderr]\n{errores}")
    texto = "\n".join(partes) or "(el comando no devolvió salida)"
    if len(texto) > MAX_SALIDA:
        texto = texto[:MAX_SALIDA] + f"\n... [recortado de {len(texto)} caracteres]"
    return f"Código de salida: {proceso.returncode}\n{texto}"


@herramienta(
    nombre="abrir_programa",
    descripcion=(
        "Abre un programa de Windows. Acepta un nombre conocido ('notepad', 'calc', "
        "'explorer', 'mspaint', 'cmd') o la ruta de un ejecutable."
    ),
    parametros=params(
        {"programa": {"type": "string", "description": "Nombre o ruta del programa."}},
        ["programa"],
    ),
)
def abrir_programa(programa: str) -> str:
    nombre = str(programa or "").strip().strip('"')
    if not nombre:
        return "ERROR: indica qué programa abrir."

    candidato = rutas.resolver(nombre)
    if candidato.exists():
        try:
            os.startfile(str(candidato))  # type: ignore[attr-defined]
            return f"Listo. Abriendo: {candidato}"
        except OSError as exc:
            return f"ERROR al abrir: {exc}"

    ruta_exe = shutil.which(nombre)
    if ruta_exe:
        try:
            subprocess.Popen([ruta_exe], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return f"Listo. Abriendo: {ruta_exe}"
        except OSError as exc:
            return f"ERROR al abrir: {exc}"

    try:
        subprocess.Popen(
            ["cmd", "/c", "start", "", nombre],
            shell=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return f"Listo. Intentando abrir «{nombre}»."
    except OSError as exc:
        return f"ERROR: no encontré ese programa ({exc}). Prueba con la ruta completa del .exe."


@herramienta(
    nombre="abrir_url",
    descripcion="Abre una página web en el navegador predeterminado del usuario.",
    parametros=params(
        {"url": {"type": "string", "description": "Dirección web, ej. https://www.ejemplo.com"}},
        ["url"],
    ),
)
def abrir_url(url: str) -> str:
    direccion = str(url or "").strip()
    if not direccion:
        return "ERROR: falta la URL."
    if not direccion.lower().startswith(("http://", "https://")):
        direccion = "https://" + direccion
    try:
        webbrowser.open(direccion)
    except Exception as exc:  # noqa: BLE001
        return f"ERROR al abrir el navegador: {exc}"
    return f"Listo. Abriendo en el navegador: {direccion}"


@herramienta(
    nombre="capturar_pantalla",
    descripcion=(
        "Toma una captura de pantalla y la guarda como imagen PNG. Devuelve la ruta para "
        "que puedas abrirla o mencionarla."
    ),
    parametros=params(
        {"ruta": {"type": "string", "description": "Ruta del PNG. Vacío = nombre automático."}}
    ),
)
def capturar_pantalla(ruta: str = "") -> str:
    try:
        from PIL import ImageGrab
    except ImportError:
        return "ERROR: falta la librería Pillow para capturar la pantalla."
    if ruta:
        destino = rutas.resolver(ruta, ".png")
    else:
        marca = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        destino = rutas.carpeta_trabajo() / "Capturas" / f"pantalla_{marca}.png"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino = rutas.sin_sobrescribir(destino)
    try:
        imagen = ImageGrab.grab(all_screens=True)
        imagen.save(destino, "PNG")
    except Exception as exc:  # noqa: BLE001
        return f"ERROR al capturar la pantalla: {exc}"
    return f"Listo. Captura guardada en: {destino}"


@herramienta(
    nombre="info_sistema",
    descripcion=(
        "Devuelve información del equipo: sistema operativo, CPU, memoria RAM, espacio "
        "libre en disco, usuario y fecha actual."
    ),
    parametros=params({}),
)
def info_sistema() -> str:
    lineas = [
        f"Sistema: {platform.system()} {platform.release()} (build {platform.version()})",
        f"Equipo: {platform.node()} / {platform.machine()}",
        f"Procesador: {platform.processor() or os.environ.get('PROCESSOR_IDENTIFIER', '?')}",
        f"Usuario: {os.environ.get('USERNAME', '?')}",
        f"Escritorio: {Path.home()}",
        f"Carpeta de trabajo: {rutas.carpeta_trabajo()}",
        f"Fecha y hora: {datetime.datetime.now().strftime('%A %d/%m/%Y %H:%M')}",
    ]
    try:
        uso = shutil.disk_usage(str(Path.home()))
        lineas.append(
            f"Disco del perfil: {rutas.tamano_legible(uso.free)} libres de "
            f"{rutas.tamano_legible(uso.total)}"
        )
    except OSError:
        pass
    try:
        total = os.cpu_count() or 0
        lineas.append(f"Núcleos lógicos: {total}")
    except Exception:  # noqa: BLE001
        pass
    return "\n".join(lineas)
