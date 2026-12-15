"""Catálogo de voces neuronales de NexoOffice (español e inglés).

Todas son voces neuronales de locución (edge-tts), pensadas para sonar
profesionales. Se agrupan por idioma y género para que el usuario elija.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Voz:
    id: str
    etiqueta: str
    idioma: str
    genero: str  # "M" masculino, "F" femenino
    pais: str


def _voz(vid: str, nombre: str, idioma: str, genero: str, pais: str) -> Voz:
    marca = "M" if genero == "M" else "F"
    return Voz(
        id=vid,
        etiqueta=f"{nombre} ({marca} · {pais})",
        idioma=idioma,
        genero=genero,
        pais=pais,
    )


CATALOGO: tuple[Voz, ...] = (
    # --- Español masculino (locución profesional) ---
    _voz("es-ES-AlvaroNeural", "Álvaro", "es", "M", "España"),
    _voz("es-MX-JorgeNeural", "Jorge", "es", "M", "México"),
    _voz("es-CO-GonzaloNeural", "Gonzalo", "es", "M", "Colombia"),
    _voz("es-AR-TomasNeural", "Tomás", "es", "M", "Argentina"),
    _voz("es-PE-AlexNeural", "Alex", "es", "M", "Perú"),
    _voz("es-US-AlonsoNeural", "Alonso", "es", "M", "EE. UU."),
    _voz("es-CL-LorenzoNeural", "Lorenzo", "es", "M", "Chile"),
    _voz("es-VE-SebastianNeural", "Sebastián", "es", "M", "Venezuela"),
    _voz("es-UY-MateoNeural", "Mateo", "es", "M", "Uruguay"),
    _voz("es-EC-LuisNeural", "Luis", "es", "M", "Ecuador"),
    _voz("es-CR-JuanNeural", "Juan", "es", "M", "Costa Rica"),
    _voz("es-PA-RobertoNeural", "Roberto", "es", "M", "Panamá"),
    _voz("es-PR-VictorNeural", "Víctor", "es", "M", "Puerto Rico"),
    _voz("es-GT-AndresNeural", "Andrés", "es", "M", "Guatemala"),
    _voz("es-BO-MarceloNeural", "Marcelo", "es", "M", "Bolivia"),
    # --- Español femenino ---
    _voz("es-MX-DaliaNeural", "Dalia", "es", "F", "México"),
    _voz("es-ES-ElviraNeural", "Elvira", "es", "F", "España"),
    _voz("es-PE-CamilaNeural", "Camila", "es", "F", "Perú"),
    _voz("es-CO-SalomeNeural", "Salomé", "es", "F", "Colombia"),
    _voz("es-US-PalomaNeural", "Paloma", "es", "F", "EE. UU."),
    _voz("es-AR-ElenaNeural", "Elena", "es", "F", "Argentina"),
    _voz("es-PR-KarinaNeural", "Karina", "es", "F", "Puerto Rico"),
    # --- Inglés masculino ---
    _voz("en-US-GuyNeural", "Guy", "en", "M", "EE. UU."),
    _voz("en-US-AndrewNeural", "Andrew", "en", "M", "EE. UU."),
    _voz("en-US-BrianNeural", "Brian", "en", "M", "EE. UU."),
    _voz("en-GB-RyanNeural", "Ryan", "en", "M", "Reino Unido"),
    _voz("en-CA-LiamNeural", "Liam", "en", "M", "Canadá"),
    _voz("en-AU-WilliamMultilingualNeural", "William", "en", "M", "Australia"),
    # --- Inglés femenino ---
    _voz("en-US-AriaNeural", "Aria", "en", "F", "EE. UU."),
    _voz("en-US-JennyNeural", "Jenny", "en", "F", "EE. UU."),
    _voz("en-US-EmmaNeural", "Emma", "en", "F", "EE. UU."),
    _voz("en-GB-SoniaNeural", "Sonia", "en", "F", "Reino Unido"),
)

VOZ_ES_DEFECTO = "es-MX-DaliaNeural"
VOZ_EN_FEMENINO = "en-US-AriaNeural"
VOZ_EN_MASCULINO = "en-US-GuyNeural"

_POR_ID = {voz.id: voz for voz in CATALOGO}


def listar(idioma: Optional[str] = None) -> list[Voz]:
    """Voces del idioma pedido («es» o «en»); todas si es None."""
    if not idioma:
        return list(CATALOGO)
    clave = str(idioma).strip().lower()[:2]
    return [voz for voz in CATALOGO if voz.idioma == clave]


def por_id(identificador: Optional[str]) -> Optional[Voz]:
    return _POR_ID.get(str(identificador or "").strip())


def etiquetas(idioma: Optional[str] = None) -> list[str]:
    return [voz.etiqueta for voz in listar(idioma)]


def etiqueta_de(identificador: Optional[str], idioma: Optional[str] = None) -> str:
    """Etiqueta legible de una voz; si no está en el catálogo, devuelve su id."""
    voz = por_id(identificador)
    if voz is not None:
        return voz.etiqueta
    if identificador:
        return str(identificador)
    voces = listar(idioma)
    return voces[0].etiqueta if voces else ""


def id_desde_etiqueta(etiqueta: str, idioma: Optional[str] = None) -> str:
    """Convierte la etiqueta que ve el usuario en el id de la voz."""
    buscada = str(etiqueta or "").strip()
    for voz in listar(idioma):
        if voz.etiqueta == buscada or voz.id == buscada:
            return voz.id
    return ""


def genero_de(identificador: Optional[str]) -> str:
    """«M» o «F» según la voz; "" si no se conoce."""
    voz = por_id(identificador)
    if voz is not None:
        return voz.genero
    return ""


def voz_ingles_para(voz_espanol: Optional[str], preferida: Optional[str] = None) -> str:
    """Voz inglesa: la elegida o, si no, una del mismo género que la española."""
    elegida = str(preferida or "").strip()
    if elegida and por_id(elegida) is not None:
        return elegida
    return VOZ_EN_MASCULINO if genero_de(voz_espanol) == "M" else VOZ_EN_FEMENINO
