# NexoOffice — tu oficina de agentes de IA en Windows

**NexoOffice** es una aplicación de escritorio para Windows que convierte tu PC en una
**oficina central de agentes de IA**: un equipo de especialistas (académico, asesoría, cálculos,
redacción, tutoría, proyectos, datos, documentos, web…) se reparte el trabajo según lo que
pidas y usa **herramientas reales** para crear documentos de Word/Excel/PowerPoint, leer PDFs
e imágenes, buscar en Internet o ejecutar tareas del sistema. Puedes **escribirle o hablarle**.

Hecho para quien quiera su propio asistente potente en su PC, con **su propia clave API**
(DeepSeek, OpenRouter, OpenAI, Groq, Mistral o cualquier endpoint compatible con OpenAI).

![NexoOffice](docs/captura-principal.png)

**Menú desplegable** (Limpiar chat, Oficina, Memoria, Ajustes y modos de voz):

![Menú de NexoOffice](docs/captura-menu.png)

**Modo Reunión** — elige micrófono, audio del sistema o ambos:

![Fuente de audio de la reunión](docs/captura-reunion.png)

> Manual completo en español: [LEEME.md](LEEME.md).

## Lo que puede hacer

- **Oficina de agentes** con pestaña de selección siempre visible (Auto o agente fijo),
  **nombres editables** para cualquier asistente y **colaboradores personalizados** que tú
  creas con nombre, emoji, palabras clave e instrucciones.
- **Memoria persistente por asistente**: cada figura recuerda sus preferencias y proyectos
  entre sesiones (notas propias + memoria compartida), con extracción automática opcional y
  visor/borrado desde el menú.
- **Documentos reales**: Word, Excel, PowerPoint y PDF; informes largos por secciones; lectura
  de PDFs (por páginas) y OCR de PDFs escaneados e imágenes, con corrección de páginas giradas.
- **Voz**: dictado (español/inglés), lectura en voz alta con voces neuronales (incluye voces
  de Puerto Rico), **manos libres** con conversación continua, **intérprete** es↔en en vivo y
  **modo Reunión**: toma apuntes de varios hablantes y genera un **acta en Word**. Puede
  escuchar el **micrófono**, el **audio del sistema** (videollamadas, videos) o ambos a la
  vez, aunque tu micrófono esté silenciado; se evitan frases duplicadas.
- **Navegación web real**: búsqueda con DuckDuckGo (`ddgs`), Bing y Wikipedia; lectura de
  páginas y PDFs con respaldo para páginas con JavaScript; herramientas `investigar_web` y
  `enlaces_pagina` para buscar, leer y seguir enlaces citando las fuentes.
- **Visión** opcional para describir imágenes.
- **Interfaz clara** tipo mensajería, con **menú desplegable**, fondo de chat y **fuente/tamaño
  de letra ajustables**.
- **Confirmación** antes de acciones peligrosas (configurable).
- **Pruebas automáticas** (194) para el núcleo, herramientas, memoria, web, voz, GUI y agentes.

## Requisitos

- **Windows 10/11** (la app usa Tkinter, COM de Microsoft Office, OCR nativo de Windows y
  reconocimiento de voz; no está pensada para Linux/macOS).
- **Python 3.11 o 3.12** (64 bits). **No uses Python 3.13/3.15**: algunas dependencias
  (como `pygame`) aún no tienen paquetes precompilados para esas versiones y la instalación
  fallaría. El `instalar.bat` detecta la versión, ignora las incompatibles e instala Python
  3.12 automáticamente si hace falta (con `winget` o desde python.org).
- **Microsoft Office** (Word/Excel/PowerPoint) para las herramientas de Office. Sin Office,
  el resto (chat, PDF, OCR, web) sigue funcionando.
- **Micrófono** y altavoces para los modos de voz (opcionales).
- **Internet** y una **clave API** de un proveedor de IA.
- No necesitas GPU.

## Instalación (3 pasos)

1. Clona o descarga este repositorio (botón verde **Code → Download ZIP** o `git clone`).
2. Haz doble clic en **`instalar.bat`**. Crea el entorno virtual en
   `%LOCALAPPDATA%\NexoApp\venv` e instala las dependencias. Si ya existía un entorno hecho
   con una versión incompatible (por ejemplo Python 3.15), lo recrea con Python 3.12.
3. Haz doble clic en **`iniciar.bat`**. Se abre la ventana de NexoOffice.

Si la instalación falla, revisa `logs\instalacion.log` y la sección **Problemas comunes** de
más abajo. En una PC con Python 3.11/3.12 la instalación usa solo paquetes precompilados
(ruedas) y no necesita compilar nada.

La primera vez, pulsa **Ajustes → Proveedor / clave API**, elige proveedor, pega tu clave y
pulsa **Probar conexión**. La clave se guarda **solo en tu equipo** (`config.json`, que está
excluido de Git).

### Proveedores incluidos

| Proveedor | Notas |
|---|---|
| DeepSeek (por defecto) | Barato y directo; `deepseek-chat` |
| OpenRouter | Catálogo amplio, opción `openrouter/free` de coste cero |
| OpenAI | `gpt-4o-mini` y otros compatibles |
| Groq | Plan gratuito; modelos Llama |
| Mistral | `mistral-small-latest` |
| Personalizado | Cualquier endpoint compatible con OpenAI |

El proveedor, modelo, URL base, clave, voz, micrófono, carpeta de trabajo, **fondo del chat**,
**fuente y tamaño de letra** se configuran desde **Ajustes** (al que llegas desde el menú
**☰ Menú**). Para el **modelo de visión** (describir fotos/diagramas) puedes indicar, por
ejemplo, `google/gemini-2.5-flash` si usas OpenRouter.

## Primeros pasos

Escríbele como a una persona, por ejemplo:

- «Crea un documento Word en mi carpeta de trabajo con una guía de estudio sobre vigas de
  concreto armado.»
- «Léeme este PDF y hazme un resumen en Word; está en `C:\MisDocumentos\plan.pdf`.»
- «Toma apuntes de la reunión de hoy y al final hazme un acta en Word.» (botón **Reunión**)
- «Ayúdame de intérprete, español e inglés.»
- «Busca comparativas de sensores de temperatura para un laboratorio de mecánica.»

En la **pestaña de agentes** elige uno fijo (por ejemplo `🎓 MisterBot`) o deja **`🎯 Auto`**
para que la oficina decida. En **Oficina → ＋ Nuevo colaborador** puedes añadir tu propio
especialista; aparecerá como una pestaña más.

### Modos de voz

- **Voz**: dictado con `Hablar`; las respuestas se pueden leer en voz alta.
- **Manos libres**: conversación continua; di «adiós» o pulsa **Detener** para salir.
- **Intérprete**: traducción en vivo español ↔ inglés.
- **Reunión**: escucha sin interrumpir (micrófono, audio del sistema o ambos), guarda cada
  intervención con su hora y al terminar redacta el acta. Termina diciendo «terminar reunión»
  o con **Detener**; si escuchas solo el audio del sistema, usa **Detener**. No distingue quién
  habla; el acta solo nombra a quien se mencione.

Los micrófonos Bluetooth se pueden elegir en **Ajustes → Micrófono**.

## Privacidad y seguridad

- **Tus claves y datos no se suben al repositorio**: `config.json`, `logs/`, `memoria.md`,
  `MisterBot-Ejemplo.py`, `ejemplos/` y `capturas/` están en `.gitignore`. No publiques tu
  `config.json` ni pegues claves en issues.
- Las conversaciones se envían al **proveedor de IA que elijas** para generar respuestas; la
  app no tiene servidor propio ni telemetría.
- La **voz** usa `edge-tts` (servicio de Microsoft) para leer en voz alta y reconocimiento de
  Windows para dictar; el OCR es local (Windows).
- La **memoria** se guarda en tu PC (`memoria.md`, `memorias/`), excluida de Git. Si una
  página no se puede leer directamente, se usa el lector web externo `r.jina.ai` (servicio de
  terceros); el resultado lo indica.
- En el **modo Reunión**, el audio del sistema se captura localmente (WASAPI loopback) solo
  para transcribirlo: no se guarda ni se envía como audio; el texto se transcribe con el
  servicio de reconocimiento y la transcripción se envía al proveedor de IA para el acta.
- Las acciones sensibles (escribir/borrar archivos, PowerShell, abrir programas) piden
  **confirmación** si dejas *Confirmar acciones* activado. Revisa lo que apruebas.
- El asistente puede ejecutar comandos en tu PC: úsalo con criterio y no le des tareas
  destructivas que no quieras.

## Estructura del proyecto

```
NexoOffice/
├── iniciar.bat / instalar.bat   ← abrir e instalar
├── run_nexo.py                  ← lanzador
├── config.ejemplo.json          ← plantilla; tu config.json no se publica
├── LEEME.md                     ← manual completo
├── nexo/                        ← código (GUI, agente, voz, oficina, reunión, memoria, OCR…)
├── perfiles/                    ← personalidades (misterbot.md y las tuyas)
├── assets/                      ← icono y fondo por defecto
├── docs/                        ← capturas
├── pruebas/                     ← pruebas automáticas (powershell/python)
└── requirements.txt

# En tu PC (no se publican): config.json, memoria.md, memorias/, logs/, ejemplos/
```

Los detalles de cada módulo y herramienta están en [LEEME.md](LEEME.md), sección 9.

## Personalizar

- **Personalidades**: edita `perfiles/misterbot.md` o crea otro `.md` y cámbialo en
  `config.json` (`perfil`). Puedes ocultar herramientas con el comentario
  `<!-- ocultar: ... -->`.
- **Nombres de agentes**: desde la app, *Oficina → Editar* renombra cualquier asistente
  (también los de fábrica); el nombre se guarda en `nombres_agentes`.
- **Agentes de fábrica**: se definen en `nexo/oficina.py` (nombre, emoji, rol y palabras clave).
- **Colaboradores**: desde la app, sin tocar código.
- **Memoria**: cada asistente guarda lo suyo en `memorias/<id>.md`; la memoria común está en
  `memoria.md`. La extracción automática se controla en *Ajustes → Memoria automática*.
- **Herramientas**: cada archivo de `nexo/tools/` registra sus funciones con `@herramienta`.
  Añadir una herramienta nueva la pone a disposición del agente automáticamente.
- **Apariencia**: *Ajustes → Fondo del chat*, *Fuente del chat* y *Tamaño de letra*; el menú
  desplegable está en `nexo/gui.py`.

## Pruebas automáticas

```powershell
$py = "$env:LOCALAPPDATA\NexoApp\venv\Scripts\python.exe"
& $py -m pruebas.test_integracion
& $py -m pruebas.test_office
& $py -m pruebas.test_voz --sin-audio
& $py -m pruebas.test_gui
& $py -m pruebas.test_reunion
# ...lista completa y total (194) en LEEME.md, sección 10
```

Las pruebas usan configuración temporal y claves ficticias: no tocan tu `config.json`.

## Problemas comunes

- **«Failed to build 'pygame'» o «CERTIFICATE_VERIFY_FAILED / certificate has expired»
  durante la instalación**: casi siempre es porque la PC usa **Python 3.13/3.15**. `pygame`
  no tiene paquete precompilado para esas versiones y pip intenta compilarlo. Usa el
  `instalar.bat` actual: detecta la versión, instala Python 3.12 (con `winget` o desde
  python.org) y recrea el entorno si estaba hecho con una versión incompatible. Si el error
  de certificado aparece con Python 3.12, revisa la **fecha y hora de Windows**; luego borra
  `%LOCALAPPDATA%\NexoApp\venv` y vuelve a ejecutar `instalar.bat`. El registro queda en
  `logs/instalacion.log`.
- **No abre la ventana**: ejecuta `iniciar.bat` desde una consola para ver el error; el detalle
  queda en `logs/nexo.log`. Si faltan dependencias, ejecuta `instalar.bat`.
- **La clave API no es válida**: cópiala completa y verifica que corresponda al proveedor
  elegido. Con DeepSeek/OpenRouter necesitas saldo o un modelo gratuito.
- **En una videollamada no toma apuntes con el micrófono silenciado**: en *Ajustes → Reunión:
  escuchar* elige **Audio del sistema** o **Micrófono + audio del sistema**, o al pulsar
  **Menú → Reunión** elige una de esas opciones. Se escucha la salida predeterminada de
  Windows (altavoces/auriculares); no se guarda audio. Si no aparece la opción, ejecuta
  `instalar.bat` (instala `pyaudiowpatch`).

## Contribuir y reportar problemas

- Abre un **issue** con pasos para reproducir, sistema operativo y el error exacto (sin claves
  ni datos personales).
- Los **pull requests** son bienvenidos: mantén el estilo del proyecto, añade pruebas cuando
  aplique y ejecuta la batería antes de enviar.
- Si añades proveedores, herramientas o agentes, documenta el cambio en `LEEME.md`.

## Licencia y créditos

Código publicado bajo licencia **MIT** (ver [LICENSE](LICENSE)). Puedes usarlo, modificarlo y
compartirlo; conserva el aviso de licencia.

NexoOffice nació como un asistente personal para el trabajo docente y de ingeniería, con una
personalidad académica inspirada en **MisterBot**. Gracias a las comunidades de código abierto
de las que se apoya: Python, Tkinter, python-docx, openpyxl, python-pptx, PDF/OCR y las voces
neuronales de Microsoft Edge.

> NexoOffice es un proyecto independiente; no está afiliado a DeepSeek, OpenRouter, OpenAI,
> Microsoft ni a las instituciones mencionadas en ejemplos o perfiles de usuario.

---

### English summary

**NexoOffice** is a Windows desktop AI office: a team of specialized agents with real tools
(Word/Excel/PowerPoint, PDF & image OCR, web search, system tasks), voice input/output,
hands-free and live-interpreter modes, and a **meeting-notes mode** that transcribes several
speakers and writes Word minutes. Bring your own API key (DeepSeek, OpenRouter, OpenAI, Groq,
Mistral or any OpenAI-compatible endpoint). The full manual is in Spanish in [LEEME.md](LEEME.md).
MIT licensed.
