"""NexoOffice: la oficina central de agentes especializados.

Cada agente cubre un área de trabajo y comparte las herramientas reales del
sistema (Word, Excel, PDF, OCR, web...). La oficina decide sola qué agente
conviene, o el usuario puede fijar uno desde la ventana «Oficina».
"""

from __future__ import annotations

import logging
import unicodedata
from dataclasses import dataclass, field
from typing import Optional

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class AgenteOficina:
    id: str
    nombre: str
    emoji: str
    descripcion: str
    rol: str
    palabras_clave: tuple[str, ...] = ()
    perfil: str = ""
    corto: str = ""

    @property
    def etiqueta_corta(self) -> str:
        """Etiqueta compacta para la pestaña de selección."""
        nombre = self.corto or _CORTOS.get(self.id, self.nombre.split()[0])
        return f"{self.emoji} {nombre}"


OFICINA: tuple[AgenteOficina, ...] = (
    AgenteOficina(
        id="nexo",
        nombre="Nexo",
        emoji="🧭",
        descripcion="Coordinador de la oficina",
        rol=(
            "Eres el coordinador de NexoOffice. Reparte el trabajo entre los agentes, "
            "mantén el contexto y entrega respuestas claras. Si la tarea es de otro "
            "especialista, resuélvela con criterio general o indícalo."
        ),
        palabras_clave=("organiza", "agenda", "correo", "recuerda", "coordina"),
    ),
    AgenteOficina(
        id="misterbot",
        nombre="MisterBot",
        emoji="🎓",
        descripcion="Asistente académico y docente",
        rol=(
            "Actúas como MisterBot, el asistente académico del profesor: ABET, evaluación "
            "de proyectos, cálculo estructural, redacción técnica, tutoría y planificación. "
            "Fundamenta cada recomendación con criterio técnico o pedagógico."
        ),
        perfil="misterbot",
        palabras_clave=(
            "clase", "docencia", "estudiante", "curso", "profesor", "academia",
            "universidad", "materia", "nota", "evaluacion",
        ),
    ),
    AgenteOficina(
        id="abet",
        nombre="Asesor",
        emoji="🎯",
        descripcion="Rúbricas, evaluación y acreditación",
        rol=(
            "Eres el Asesor: portafolios, Student Outcomes (SO 1–7), indicadores, niveles "
            "de logro y rúbricas. Cita el criterio ABET concreto y justifica la calificación "
            "con fortalezas, áreas de mejora y evidencias."
        ),
        palabras_clave=(
            "abet", "student outcome", "resultado de estudiante", "portafolio", "rubrica",
            "acreditacion", "indicador", "nivel de logro", "evidencia", "autoevaluacion",
        ),
    ),
    AgenteOficina(
        id="calculos",
        nombre="Revisor de Cálculos",
        emoji="📐",
        descripcion="Cálculo e ingeniería",
        rol=(
            "Eres el Revisor de Cálculos: revisa unidades, hipótesis, fórmulas, factores de "
            "seguridad y normativa (ACI, AISC, ASCE, AASHTO). Señala el error paso a paso y "
            "propón la corrección."
        ),
        palabras_clave=(
            "calculo", "viga", "columna", "concreto", "acero", "carga", "estructura",
            "hidraulica", "cimiento", "fuerza", "momento", "norma", "resistencia",
            "seguridad", "diseno",
        ),
    ),
    AgenteOficina(
        id="redactor",
        nombre="Redactor Académico",
        emoji="✍️",
        descripcion="Informes y textos",
        rol=(
            "Eres el Redactor Académico: informes técnicos, resúmenes, introducciones, "
            "metodologías, conclusiones, artículos y cartas. Estilo formal, voz impersonal y "
            "terminología correcta. Mantén el sentido del original."
        ),
        palabras_clave=(
            "redacta", "redaccion", "informe", "resumen", "articulo", "carta", "ensayo",
            "introduccion", "conclusion", "prologo", "texto", "parrafo", "correo formal",
        ),
    ),
    AgenteOficina(
        id="tutor",
        nombre="Tutor de Estudiantes",
        emoji="📚",
        descripcion="Enseñanza paso a paso",
        rol=(
            "Eres el Tutor de Estudiantes: explica desde cero, con analogías, ejemplos y "
            "ejercicios; comprueba la comprensión y anticipa dudas. Nivel adecuado al alumno."
        ),
        palabras_clave=(
            "explica", "no entiendo", "concepto", "ejercicio", "repaso", "tutorial",
            "aprender", "duda", "como funciona", "que significa",
        ),
    ),
    AgenteOficina(
        id="proyectos",
        nombre="Planificador de Proyectos",
        emoji="🗂️",
        descripcion="Cronogramas y presupuestos",
        rol=(
            "Eres el Planificador de Proyectos: cronogramas, EDT, hitos, presupuestos, "
            "matriz de riesgos y gestión de entregables. Propón fases realistas y criterios "
            "de avance medibles."
        ),
        palabras_clave=(
            "cronograma", "presupuesto", "hito", "gantt", "riesgo", "fase", "edt",
            "plan de trabajo", "entregable", "gestion de proyecto", "calendario",
        ),
    ),
    AgenteOficina(
        id="datos",
        nombre="Analista de Datos",
        emoji="📊",
        descripcion="Excel, tablas y gráficos",
        rol=(
            "Eres el Analista de Datos: hojas de Excel, tablas, fórmulas, gráficos, CSV y "
            "análisis numérico. Explica qué hace cada fórmula y verifica los resultados."
        ),
        palabras_clave=(
            "excel", "hoja", "tabla", "dato", "grafico", "formula", "csv", "promedio",
            "columna", "fila", "estadistica", "suma", "porcentaje",
        ),
    ),
    AgenteOficina(
        id="documentos",
        nombre="Asistente de Documentos",
        emoji="📄",
        descripcion="Word, PowerPoint y PDF",
        rol=(
            "Eres el Asistente de Documentos: crea y edita Word, PowerPoint y PDF, con "
            "formato profesional. Si el pedido ya trae ruta y nombre de archivo, créalo "
            "directamente con lo que tengas, sin pedir más confirmación; confirma solo si "
            "de verdad faltan el tipo, la carpeta o el nombre."
        ),
        palabras_clave=(
            "word", "powerpoint", "presentacion", "diapositiva", "pdf", "documento",
            "convertir", "plantilla", "portada", "membrete",
        ),
    ),
    AgenteOficina(
        id="busqueda",
        nombre="Investigador Web",
        emoji="🌐",
        descripcion="Búsqueda y fuentes",
        rol=(
            "Eres el Investigador Web: busca, contrasta y resume fuentes citando la URL. "
            "Distingue lo verificado de lo que es opinión y avisa si no hay Internet."
        ),
        palabras_clave=(
            "busca", "buscar", "investiga", "fuente", "internet", "web", "noticia",
            "precio", "referencia", "cita", "actualidad",
        ),
    ),
)

_POR_ID = {agente.id: agente for agente in OFICINA}
_CACHE_NORMAL: dict[str, str] = {}

# Nombres compactos para la barra de agentes.
_CORTOS = {
    "nexo": "Nexo",
    "misterbot": "MisterBot",
    "abet": "Asesor",
    "calculos": "Cálculos",
    "redactor": "Redactor",
    "tutor": "Tutor",
    "proyectos": "Proyectos",
    "datos": "Datos",
    "documentos": "Documentos",
    "busqueda": "Web",
}


def _normalizar(texto: str) -> str:
    """Minúsculas y sin acentos, para comparar palabras clave."""
    crudo = str(texto or "").lower()
    if crudo in _CACHE_NORMAL:
        return _CACHE_NORMAL[crudo]
    limpio = "".join(
        caracter
        for caracter in unicodedata.normalize("NFD", crudo)
        if unicodedata.category(caracter) != "Mn"
    )
    _CACHE_NORMAL[crudo] = limpio
    return limpio


def _colaboradores(config) -> list[AgenteOficina]:
    """Agentes personalizados guardados en la configuración."""
    if config is None:
        return []
    try:
        datos = config.get("colaboradores", [])
    except Exception:  # noqa: BLE001
        return []
    if not isinstance(datos, list):
        return []
    agentes: list[AgenteOficina] = []
    for item in datos:
        if not isinstance(item, dict):
            continue
        nombre = str(item.get("nombre") or "").strip()
        if not nombre:
            continue
        palabras = item.get("palabras_clave") or []
        if isinstance(palabras, str):
            palabras = [parte.strip() for parte in palabras.split(",")]
        claves = tuple(str(clave).strip().lower() for clave in palabras if str(clave).strip())
        descripcion = str(item.get("descripcion") or "Colaborador personalizado").strip()
        rol = str(item.get("rol") or "").strip() or (
            f"Eres «{nombre}», {descripcion}. Ayuda al usuario con esa especialidad."
        )
        agentes.append(
            AgenteOficina(
                id=str(item.get("id") or f"custom_{len(agentes) + 1}"),
                nombre=nombre,
                emoji=str(item.get("emoji") or "🤖").strip() or "🤖",
                descripcion=descripcion,
                rol=rol,
                palabras_clave=claves,
                perfil=str(item.get("perfil") or ""),
                corto=str(item.get("corto") or "") or nombre[:12],
            )
        )
    return agentes


def _con_nombre_personalizado(agente: AgenteOficina, config) -> AgenteOficina:
    """Aplica el nombre editado por el usuario (sirve para agentes de fábrica)."""
    if config is None:
        return agente
    try:
        nombres = config.get("nombres_agentes", {})
    except Exception:  # noqa: BLE001
        return agente
    if not isinstance(nombres, dict):
        return agente
    nuevo = " ".join(str(nombres.get(agente.id) or "").split())
    if not nuevo or nuevo == agente.nombre:
        return agente
    from dataclasses import replace

    return replace(agente, nombre=nuevo, corto=nuevo[:12])


def listar(config=None) -> list[AgenteOficina]:
    """Agentes disponibles: los de fábrica y los colaboradores personalizados."""
    return [_con_nombre_personalizado(agente, config) for agente in OFICINA] + [
        _con_nombre_personalizado(agente, config) for agente in _colaboradores(config)
    ]


def obtener(identificador: Optional[str], config=None) -> AgenteOficina:
    """Agente por id; si no existe, el coordinador (nunca falla)."""
    clave = str(identificador or "").strip()
    for agente in listar(config):
        if agente.id == clave:
            return agente
    return _con_nombre_personalizado(_POR_ID["nexo"], config)


def detectar(texto: str, predeterminado: str = "nexo", config=None) -> AgenteOficina:
    """Elige el agente más adecuado según palabras clave del mensaje."""
    normal = _normalizar(texto)
    if not normal:
        return obtener(predeterminado, config)
    # Una petición de explicación siempre va al tutor, aunque mencione otra área.
    if any(pista in normal for pista in ("explicame", "no entiendo", "ensename", "tutorial", "paso a paso")):
        return obtener("tutor", config)
    agentes = listar(config)
    mejor = obtener(predeterminado, config)
    if mejor.id not in {agente.id for agente in agentes}:
        mejor = obtener("nexo", config)
    mejor_puntos = 0
    for agente in agentes:
        puntos = sum(1 for clave in agente.palabras_clave if _normalizar(clave) in normal)
        if puntos > mejor_puntos:
            mejor, mejor_puntos = agente, puntos
    return mejor


def resolver(
    seleccion: Optional[str], texto: str, perfil: str = "", config=None
) -> AgenteOficina:
    """Aplica la selección guardada; «auto» deja decidir a la oficina."""
    elegido = str(seleccion or "auto").strip()
    if elegido and elegido != "auto":
        return obtener(elegido, config)
    predeterminado = "misterbot" if str(perfil or "") == "misterbot" else "nexo"
    return detectar(texto, predeterminado, config)


def nuevo_id_colaborador(nombre: str, config=None) -> str:
    """Genera un id estable y único para un nuevo colaborador."""
    base = _normalizar(nombre)
    base = "".join(caracter if caracter.isalnum() else "_" for caracter in base).strip("_")
    base = base[:24] or "colaborador"
    usados = {agente.id for agente in listar(config)}
    candidato = f"custom_{base}"
    numero = 2
    while candidato in usados:
        candidato = f"custom_{base}_{numero}"
        numero += 1
    return candidato


def texto_para_sistema(agente: AgenteOficina, usuario: str = "el usuario") -> str:
    """Bloque de personalidad del agente para el mensaje de sistema."""
    return (
        f"Formas parte de NexoOffice, la oficina central de agentes del profesor {usuario}.\n"
        f"Ahora actúas como «{agente.nombre}» {agente.emoji} — {agente.descripcion}.\n"
        f"{agente.rol}\n"
        "Colabora como un colega: si la tarea pertenece a otra área, resuélvela igual con "
        "criterio o dilo en una frase."
    )
