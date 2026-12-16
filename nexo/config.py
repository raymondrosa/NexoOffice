"""Configuración persistente del asistente (config.json junto al proyecto)."""

from __future__ import annotations

import datetime
import json
import logging
import os
import shutil
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

RAIZ = Path(__file__).resolve().parent.parent
RUTA_CONFIG = RAIZ / "config.json"

VALORES_POR_DEFECTO: dict[str, Any] = {
    "nombre_asistente": "Nexo",
    "nombre_usuario": "",
    "perfil": "misterbot",
    "proveedor": "deepseek",
    "base_url": "https://api.deepseek.com",
    "modelo": "deepseek-chat",
    "api_key": "",
    "temperatura": 0.3,
    "max_pasos": 20,
    "max_tokens_respuesta": 3000,
    # Oficina de agentes
    "agente_oficina": "auto",
    "colaboradores": [],
    "nombres_agentes": {},
    # Memoria persistente
    "memoria_automatica": True,
    # Visión / interfaz
    "modelo_vision": "",
    "fondo_chat": "",
    "fuente_chat": "Segoe UI",
    "tamano_fuente": 11,
    # Voz
    "voz_activa": True,
    "voz_leer_respuestas": True,
    "voz_nombre": "",
    "voz_ingles": "",
    "mic_nombre": "",
    "idioma_voz": "auto",
    "avisos_sonoros": True,
    "reunion_fuente": "microfono",
    "voz_velocidad": 175,
    "voz_volumen": 1.0,
    "stt_habilitado": True,
    # Seguridad / entorno
    "confirmar_acciones": True,
    "carpeta_trabajo": "",
    "idioma": "es",
    "max_historial": 40,
    # Búsqueda web (opcional: mejora mucho con una API gratuita)
    "motor_busqueda": "auto",
    "clave_busqueda": "",
    # Claves guardadas por proveedor: cambiar de proveedor no borra las demás
    "claves": {},
    # Modo manos libres e intérprete
    "manos_libres_silencios": 3,
    "interprete_a": "es",
    "interprete_b": "en",
}

PROVEEDORES = {
    "deepseek": {
        "base_url": "https://api.deepseek.com",
        "modelo": "deepseek-chat",
        "etiqueta": "DeepSeek",
        "clave_url": "https://platform.deepseek.com/api_keys",
    },
    "openai": {
        "base_url": "https://api.openai.com/v1",
        "modelo": "gpt-4o-mini",
        "etiqueta": "OpenAI",
        "clave_url": "https://platform.openai.com/api-keys",
    },
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "modelo": "llama-3.3-70b-versatile",
        "etiqueta": "Groq (plan gratis)",
        "clave_url": "https://console.groq.com/keys",
    },
    "mistral": {
        "base_url": "https://api.mistral.ai/v1",
        "modelo": "mistral-small-latest",
        "etiqueta": "Mistral",
        "clave_url": "https://console.mistral.ai/api-keys",
    },
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        # `openrouter/free` enruta solo a modelos de coste cero con herramientas.
        "modelo": "openrouter/free",
        "etiqueta": "OpenRouter (gratis o barato)",
        "clave_url": "https://openrouter.ai/keys",
    },
    "personalizado": {
        "base_url": "",
        "modelo": "",
        "etiqueta": "Personalizado (compatible OpenAI)",
        "clave_url": "",
    },
}


class Config:
    """Diccionario con acceso por atributo y guardado en disco."""

    def __init__(self, datos: dict[str, Any] | None = None):
        self._datos: dict[str, Any] = dict(VALORES_POR_DEFECTO)
        if datos:
            self._datos.update({k: v for k, v in datos.items() if v is not None})

    # --- acceso -------------------------------------------------------
    def __getattr__(self, nombre: str) -> Any:
        try:
            return self._datos[nombre]
        except KeyError as exc:
            raise AttributeError(nombre) from exc

    def __setattr__(self, nombre: str, valor: Any) -> None:
        if nombre.startswith("_"):
            object.__setattr__(self, nombre, valor)
        else:
            self._datos[nombre] = valor

    def get(self, nombre: str, defecto: Any = None) -> Any:
        return self._datos.get(nombre, defecto)

    def como_dict(self) -> dict[str, Any]:
        return dict(self._datos)

    # --- persistencia -------------------------------------------------
    @classmethod
    def cargar(cls) -> "Config":
        datos: dict[str, Any] = {}
        if RUTA_CONFIG.exists():
            try:
                texto = RUTA_CONFIG.read_text(encoding="utf-8-sig")
                if texto.strip():
                    cargado = json.loads(texto)
                    if isinstance(cargado, dict):
                        datos = cargado
            except (OSError, json.JSONDecodeError):
                datos = {}
        config = cls(datos)
        config._migrar_claves()
        return config

    def _copia_de_seguridad(self) -> None:
        """Guarda una copia con fecha antes de sobrescribir (nunca perder claves)."""
        try:
            if not RUTA_CONFIG.exists():
                return
            carpeta = RUTA_CONFIG.parent / "logs" / "config_backup"
            carpeta.mkdir(parents=True, exist_ok=True)
            marca = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            destino = carpeta / f"config_{marca}.json"
            if not destino.exists():
                shutil.copy2(RUTA_CONFIG, destino)
            copias = sorted(carpeta.glob("config_*.json"))
            for vieja in copias[:-10]:
                try:
                    vieja.unlink()
                except OSError:
                    pass
        except OSError:
            log.debug("No se pudo crear la copia de seguridad de la configuración")

    def _rescatar_claves(self) -> None:
        """Red de seguridad: no borrar todas las claves si la nueva config no trae ninguna.

        Protege de accidentes (pruebas, configuraciones de ejemplo): si se intenta
        guardar algo sin ninguna clave y el archivo anterior sí tenía, se conservan.
        """
        try:
            if not RUTA_CONFIG.exists():
                return
            texto = RUTA_CONFIG.read_text(encoding="utf-8-sig")
            previo = json.loads(texto) if texto.strip() else {}
        except (OSError, json.JSONDecodeError):
            return
        if not isinstance(previo, dict):
            return

        nuevas = dict(self._datos.get("claves") or {})
        actual = str(self._datos.get("api_key") or "").strip()
        if actual or any(str(v or "").strip() for v in nuevas.values()):
            return  # la configuración nueva sí trae claves: se respeta

        previas = previo.get("claves") or {}
        rescatadas = 0
        if isinstance(previas, dict):
            for proveedor, clave in previas.items():
                if str(clave or "").strip() and not str(nuevas.get(proveedor) or "").strip():
                    nuevas[proveedor] = clave
                    rescatadas += 1
        if rescatadas:
            self._datos["claves"] = nuevas
            log.warning("Se conservaron %d clave(s) del archivo anterior.", rescatadas)

        if not actual:
            clave_previa = str(previo.get("api_key") or "").strip()
            if clave_previa:
                self._datos["api_key"] = clave_previa
                log.warning("Se conservó la clave API activa del archivo anterior.")

    def guardar(self) -> None:
        RUTA_CONFIG.parent.mkdir(parents=True, exist_ok=True)
        self._rescatar_claves()
        self._copia_de_seguridad()
        temporal = RUTA_CONFIG.with_suffix(".json.tmp")
        temporal.write_text(
            json.dumps(self._datos, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(temporal, RUTA_CONFIG)
        try:  # en Windows, restringir la clave a tu usuario
            pass
        except Exception:  # noqa: BLE001
            pass

    # --- ayudas -------------------------------------------------------
    @property
    def carpeta_trabajo(self) -> Path:
        valor = str(self._datos.get("carpeta_trabajo") or "").strip()
        ruta = Path(os.path.expandvars(valor)) if valor else Path.home() / "Documents"
        try:
            ruta.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        return ruta

    @property
    def tiene_clave(self) -> bool:
        return bool(str(self._datos.get("api_key") or "").strip())

    def clave_de(self, proveedor: str) -> str:
        """Clave guardada para un proveedor concreto (o cadena vacía)."""
        claves = self._datos.get("claves")
        if not isinstance(claves, dict):
            return ""
        return str(claves.get(proveedor) or "").strip()

    def recordar_clave(self, proveedor: str, clave: str) -> None:
        """Guarda o borra la clave de un proveedor sin tocar las de los demás."""
        claves = dict(self._datos.get("claves") or {})
        clave = str(clave or "").strip()
        if clave:
            claves[proveedor] = clave
        else:
            claves.pop(proveedor, None)
        self._datos["claves"] = claves

    def usar_proveedor(self, proveedor: str) -> None:
        """Cambia de proveedor y restaura su clave si ya estaba guardada."""
        self.aplicar_proveedor(proveedor)
        guardada = self.clave_de(proveedor)
        if guardada:
            self._datos["api_key"] = guardada

    def _migrar_claves(self) -> None:
        """Compatibilidad: las versiones anteriores guardaban una sola clave."""
        claves = self._datos.get("claves")
        if not isinstance(claves, dict):
            claves = {}
        actual = str(self._datos.get("api_key") or "").strip()
        proveedor = str(self._datos.get("proveedor") or "deepseek")
        if actual:
            claves[proveedor] = actual
        self._datos["claves"] = claves

    def aplicar_proveedor(self, proveedor: str) -> None:
        datos = PROVEEDORES.get(proveedor)
        if datos:
            self._datos["proveedor"] = proveedor
            if datos["base_url"]:
                self._datos["base_url"] = datos["base_url"]
            if datos["modelo"]:
                self._datos["modelo"] = datos["modelo"]
