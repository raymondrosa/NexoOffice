# NexoOffice — tu oficina de agentes IA

**NexoOffice** es una oficina central en tu PC: un equipo de agentes de IA (como
**MisterBot**) que se reparten el trabajo según lo que pidas, con herramientas reales para
crear documentos de Word, planillas de Excel, presentaciones, leer PDFs e imágenes, buscar en
Internet, descargar archivos y ejecutar tareas del sistema. Puedes escribirles o hablarles.

> **Sobre “tu propio modelo”.** No entrenamos un modelo de lenguaje desde cero: eso
> requiere semanas de cómputo y una GPU potente, y tu laptop (i7-7500U, 12 GB, sin GPU)
> no podría moverlo. Lo que construimos es **tu propia oficina**: agentes con nombre, rol,
> herramientas, memoria, voz e interfaz; el “cerebro” es un modelo de IA de última generación
> al que se conecta por Internet. Es la forma práctica y profesional de tener tu propio
> asistente, y la misma que usan los productos comerciales.

---

## 1. Cómo abrirlo

**Doble clic en el icono `Nexo` del escritorio** (abre NexoOffice).

Alternativas:

- `iniciar.bat` dentro de esta carpeta.
- Consola (útil para diagnosticar): `%LOCALAPPDATA%\NexoApp\venv\Scripts\python.exe run_nexo.py`
- Modo consola interactivo: `... \python.exe -m nexo --cli`

Todo lo que necesitaba instalarse ya está instalado en `%LOCALAPPDATA%\NexoApp\venv`
(fuera de OneDrive, para que la sincronización no lo vuelva lento). Si algún día mueves la
carpeta a otra PC, ejecuta `instalar.bat` una vez en esa PC.

---

## 1.5 La oficina: un equipo de agentes

Debajo de la cabecera hay una **pestaña de agentes** siempre visible: `🎯 Auto`, `🎓 MisterBot`,
`🎯 Asesor`, `📐 Cálculos`, `✍️ Redactor`, `📚 Tutor`, `🗂️ Proyectos`, `📊 Datos`,
`📄 Documentos`, `🌐 Web` y tus colaboradores. Pulsa una para fijarla (se guarda) o deja
**Auto**: NexoOffice lee tu pedido y asigna al agente que mejor encaja. El agente activo se ve
en la cabecera.

La cabecera tiene un botón **«☰ Menú»** desplegable con Limpiar chat, Oficina, Memoria,
Ajustes y los modos de voz (Voz, Manos libres, Intérprete, Reunión), para dejar la ventana
despejada.

**Nombres editables y colaboradores nuevos:** pulsa **«Oficina»** y selecciona un agente:
- **Editar** cambia el **nombre** de cualquier asistente, también los de fábrica (por ejemplo,
  puedes llamar «Profe ABET» al Asesor). El nombre nuevo aparece en la pestaña, la
  cabecera y el mensaje de sistema.
- **＋ Nuevo colaborador** crea uno tuyo con nombre, emoji, descripción, palabras clave e
  instrucciones (su rol). Aparecerá como una pestaña más y la oficina se lo asignará cuando
  menciones sus palabras clave.
- **Eliminar** borra tus colaboradores personalizados (los de fábrica no se borran, se pueden
  renombrar).

| Agente | Para qué |
|---|---|
| 🧭 **Nexo** | Coordinador: agenda, correos, recuerdos y tareas generales |
| 🎓 **MisterBot** | Asistente académico y docente (por defecto) |
| 🎯 **Asesor** | Rúbricas, portafolios, Student Outcomes y acreditación ABET |
| 📐 **Revisor de Cálculos** | Vigas, columnas, cargas, normativa, unidades |
| ✍️ **Redactor Académico** | Informes, resúmenes, artículos, cartas |
| 📚 **Tutor de Estudiantes** | Explicaciones paso a paso y ejercicios |
| 🗂️ **Planificador de Proyectos** | Cronogramas, presupuestos, hitos, riesgos |
| 📊 **Analista de Datos** | Excel, tablas, fórmulas, gráficos, CSV |
| 📄 **Asistente de Documentos** | Word, PowerPoint y PDF con formato |
| 🌐 **Investigador Web** | Búsquedas, fuentes y citas |

Todos comparten tus herramientas, tus claves y la **memoria compartida**; además cada uno
tiene su **memoria propia** y recuerda sus preferencias y proyectos entre sesiones (ver 7.8).

> Se guarda en `config.json` como `agente_oficina` (`auto` o el id del agente), los nombres
> editados en `nombres_agentes` y los colaboradores en `colaboradores`.

---

## 2. Primera vez: conectar el cerebro (2 minutos)

Nexo necesita una **clave API** de un proveedor de IA. La más barata y directa es DeepSeek.

1. Entra a <https://platform.deepseek.com/api_keys> y crea una cuenta.
2. Carga saldo (con 2–5 USD tienes para muchísimo uso; el modelo `deepseek-chat` cuesta
   céntimos por conversación). No se cobra automáticamente.
3. Crea una **API key** y cópiala (empieza con `sk-`).
4. Abre Nexo: la ventana de **Ajustes** aparece sola la primera vez. Pega la clave en
   *Clave API* y pulsa **Probar conexión** → debe decir “Conexión correcta”.
5. Pulsa **Guardar**. Listo.

En *Ajustes* también puedes cambiar:

- **Nombre del asistente** (por defecto `Nexo`) y **tu nombre**.
- **Proveedor**: DeepSeek, **OpenRouter (modelos gratis o baratos)**, OpenAI, Groq (plan
  gratis), Mistral o cualquier servicio compatible con la API de OpenAI (rellena *URL del
  servicio* y *Modelo*). Cada proveedor guarda su propia clave, así puedes alternar.
  Ver sección 7.1.
- **Carpeta de trabajo**: donde se guardan los archivos que crea.
- **Voz**: activar/desactivar, voz y velocidad.
- **Confirmaciones**: pedir permiso antes de acciones peligrosas (recomendado: sí).
- **Búsqueda web**: ver sección 6.

---

## 3. Qué le puedes pedir

Escríbele normal, como a una persona. Ejemplos que funcionan:

**Word**

> “Hazme un informe en Word sobre el mantenimiento preventivo de computadoras, con
> introducción, cinco recomendaciones y conclusión.”

> “Agrega al informe un párrafo sobre respaldos y cambia ‘computadoras’ por ‘equipos’.”

**Excel**

> “Crea una planilla de gastos mensuales con categorías, presupuesto y totales automáticos.”

> “En la planilla de ventas, agrega una fila de prueba con cantidad 5 y precio 2.”

**PowerPoint**

> “Prepara una presentación de 6 diapositivas para explicar mi proyecto de tesis.”

**Archivos y sistema**

> “Ordéname la carpeta Descargas por tipo de archivo.”
> “Busca todos los PDF en Documentos y hazme una lista con su tamaño.”
> “¿Cuánto espacio libre me queda en el disco?”
> “Ábreme la calculadora.”

**Internet**

> “Busca las noticias de hoy sobre inteligencia artificial en español y resúmeme las tres
> principales.”
> “Descarga la imagen de la portada de Wikipedia en español.”

**Memoria**

> “Recuerda que mis trabajos de la universidad van en la carpeta Tareas.”
> “¿Qué te pedí que recordaras?”

---

## 4. Voz

- **Hablar** (botón o `Ctrl+M`): graba del micrófono, reconoce lo que dices en español y lo
  envía solo. Deja de grabar cuando haces una pausa.
- **Avisos sonoros**: un pitido agudo indica que Nexo **empieza a escuchar** y otro grave que
  **ya captó tu voz**. Así sabes cuándo hablar sin mirar la pantalla (se desactiva en
  *Ajustes → Avisos sonoros al escuchar*).
- **Habla en español o inglés**: por defecto (*Ajustes → Idioma de voz → «Detectar»*) Nexo
  reconoce **los dos idiomas a la vez** y se queda con la mejor transcripción. Si prefieres
  forzar uno, elige «Español» o «Inglés». La respuesta se lee con **voz del idioma**
  correspondiente (inglés con acento inglés).
- **Voces profesionales (masculinas y femeninas)**: en *Ajustes → Voz* hay 22 voces españolas
  neuronales de locución. Masculinas: **Álvaro** (España), **Jorge** (México), **Gonzalo**
  (Colombia), **Tomás** (Argentina), **Alex** (Perú), **Alonso** (EE. UU.), **Lorenzo**
  (Chile), **Sebastián** (Venezuela), **Mateo** (Uruguay), **Luis** (Ecuador), **Juan**
  (Costa Rica), **Roberto** (Panamá), **Víctor** (Puerto Rico), **Andrés** (Guatemala) y
  **Marcelo** (Bolivia).
  Femeninas: Dalia, Elvira, Camila, Salomé, Paloma, Elena y **Karina (Puerto Rico)**. La
  etiqueta indica género y país (`M`/`F`). Pulsa **Probar voz** para escuchar la elegida.
- **Voz en inglés**: en *Ajustes → Voz en inglés* puedes dejarla **Automática** (usa una voz
  inglesa del mismo género que la principal) o fijar una concreta (Guy, Andrew, Brian, Ryan,
  Liam o William; Aria, Jenny, Emma o Sonia).
- **Voz limpia**: antes de leer, las respuestas se limpian de asteriscos, almohadillas, viñetas
  y tablas, para que no se oiga «asterisco» ni «almohadilla».
- **Pausas naturales**: la voz agrupa varias frases cortas en un solo trozo, así las pausas en
  comas y puntos ya no se sienten largas.
- **Pedir documentos por voz**: en manos libres puedes decir «hazme un Word sobre…»; el
  contenido de la herramienta ya no se corta y el archivo se crea. La pausa que cierra cada
  frase en manos libres es de 1,6 s.
- **Micrófonos flojos** (Bluetooth): Nexo amplifica la grabación y adapta el umbral de voz;
  también conviene subir el volumen de entrada en Windows.
- **Escuchar**: si *Leer en voz alta las respuestas* está activo, Nexo te contesta con voz
  neuronal en español (voz `Dalia`, natural).
- El botón **Voz: sí/no** de la barra superior activa o desactiva todo.
- La primera vez, la voz tarda 1 segundo extra porque descarga el audio; luego es inmediata.

### Modos de voz continuos (sin pulsar botones)

**Manos libres** — diálogo continuo con el asistente. Pulsa «Manos libres» una vez: Nexo
escucha, responde en voz alta y **vuelve a escuchar solo**, así puedes conversar de corrido.
Para salir, di «adiós» / «para» / «detente» o pulsa **Detener**. Si no oye nada tres veces
seguidas, se apaga solo. Detalle en la sección 7.2.

**Intérprete** — traducción en vivo de una conversación entre dos personas, **solo español e
inglés**. No hace falta botón: **pídeselo hablando**, por ejemplo «Nexo, ayúdame de
intérprete» o «traduce lo que diga entre español e inglés», y él lo activa al terminar de
contestar. Detalle en la sección 7.3.

![NexoOffice](docs/captura-principal.png)

### Micrófono (incluido Bluetooth)

Nexo usa el micrófono que elijas en *Ajustes → Micrófono*. Solo hay dos opciones:

- **Predeterminado de Windows** — el micrófono que tenga Windows como entrada.
- **Bluetooth (…)**, por ejemplo `Bluetooth (Headset (XG92))` — tu auricular inalámbrico.
  Se detecta solo cuando el aparato está conectado. Si no aparece, conéctalo primero.

Cambiar de micrófono no requiere reiniciar: se aplica en la siguiente vez que hables.

**Conectar un auricular Bluetooth (Windows 11):**

1. Pon el aparato en **modo de emparejamiento** (mantén pulsado su botón hasta que la luz
   parpadee; consulta su manual).
2. Windows: *Configuración → Bluetooth y dispositivos → Agregar dispositivo → Bluetooth* y
   elige tu aparato. Debe quedar como **Conectado**.
3. Abre Nexo → **Ajustes → Micrófono → Bluetooth (…) → Guardar**.
4. Habla a unos 20–30 cm del micrófono. La primera vez calibra el silencio solo.

**Cuánto puede durar un mensaje**

- Botón **Hablar**: hasta **30 segundos** por mensaje y corta tras **2 s de silencio**. Si te
  quedas a mitad de una frase, dile «continúa» y sigue escuchando sin cortes.
- **Manos libres**: hasta **20 s** por turno, pausa de **1,3 s** para cerrar la frase.
- **Intérprete**: hasta **8 s** por frase y **0,8 s** de pausa (turnos cortos a propósito).

**Consejos**

- Si Windows solo muestra `Headphones (…)` y no `Headset (…)`, está usando el perfil de
  **solo audio**: desconecta y vuelve a conectar el aparato, o elige «Headset» en
  *Configuración → Sistema → Sonido*.
- Los micrófonos Bluetooth usan el perfil manos libres y suenan comprimidos (8–16 kHz):
  sirven para dictar, pero un micro USB o el de la laptop se oye mejor.
- Si te corta a mitad de mensaje, sube el volumen de entrada en *Sonido → Propiedades del
  micrófono* y habla más cerca; Nexo amplifica grabaciones flojas y adapta el umbral.
- También puedes cambiar el micrófono predeterminado en Windows (*Sonido → Entrada*), y Nexo
  lo usará con la opción «Predeterminado».

> Tu Windows solo trae voces en inglés, por eso Nexo usa voces neuronales en línea. Si te
> quedas sin Internet, cae automáticamente a la voz local (sonará con acento inglés).

---

## 5. Seguridad: cuándo te pide permiso

Antes de estas acciones Nexo **muestra una ventana de confirmación** y no hace nada si dices
No:

- ejecutar comandos de PowerShell,
- escribir/sobrescribir archivos,
- mover o borrar archivos (los borra a la **Papelera de reciclaje**, no los destruye),
- descargar archivos de Internet.

Puedes desactivar las confirmaciones en *Ajustes*, pero no es recomendable.

---

## 6. Búsqueda y navegación web

Nexo usa una estrategia por capas para buscar y leer Internet:

1. Si configuras una clave de búsqueda (Tavily o Brave), usa esa API.
2. Si no, usa **DuckDuckGo** mediante la librería `ddgs` (estable y gratuita), luego Bing
   (con sus enlaces ya resueltos) y, como respaldo, Wikipedia en español e inglés.
3. Para **leer una página** usa primero la descarga directa; si la página bloquea el acceso,
   pide JavaScript o es un PDF, recurre al lector web externo **r.jina.ai**.

Herramientas disponibles para el asistente:

- `investigar_web`: busca y **lee automáticamente** las mejores páginas; devuelve extractos y
  URLs. Es la forma recomendada de pedirle «busca en Internet…».
- `buscar_web`: solo resultados (título, enlace, resumen).
- `leer_pagina`: texto limpio de una página o PDF por URL.
- `enlaces_pagina`: lista de enlaces para seguir navegando.
- En un turno hay un tope de consultas web (5) para que no se quede buscando sin responder.

Ejemplos: «busca en Internet los mejores sensores de temperatura para laboratorio y dame tres
opciones con enlaces» o «lee esta página y resume lo importante: https://…».

Para búsqueda general de calidad (noticias, precios, sitios) conviene una clave gratuita:

- **Tavily** — <https://tavily.com> · 1.000 búsquedas/mes gratis, pensada para asistentes
  de IA. Recomendada.
- **Brave Search API** — <https://brave.com/search/api/> · plan gratis.

Pega la clave en *Ajustes → Búsqueda web* y elige el motor. Sin clave, Nexo igual puede
**leer una página concreta** si le das la URL, y resumirla. Cuando una página se lee con el
lector externo `r.jina.ai`, el resultado lo indica; es un servicio de terceros.

---

## 7. Dónde queda todo

| Qué | Dónde |
|---|---|
| Archivos creados | *Ajustes → Carpeta de trabajo* (por defecto `Documentos`) |
| Descargas | `<carpeta de trabajo>\Descargas` |
| Capturas de pantalla | `<carpeta de trabajo>\Capturas` |
| Configuración y clave | `config.json` en esta carpeta |
| **Copias de seguridad de la configuración** | `logs\config_backup\` (se guardan solas antes de cada cambio; conserva las 10 últimas) |
| Memoria del asistente | `memoria.md` en esta carpeta |
| Registro de errores | `logs\nexo.log` |

---

## 7.1 OpenRouter: modelos gratuitos o de bajo costo

OpenRouter es un intermediario que da acceso a cientos de modelos (Meta, Google, NVIDIA,
DeepSeek, Mistral…) con una sola clave, y varios de ellos **cuestan 0**.

**Cómo activarlo (3 pasos):**

1. Crea una clave gratis en <https://openrouter.ai/keys> (empieza con `sk-or-`).
2. En Nexo: *Ajustes → Proveedor de IA → «OpenRouter (gratis o barato)»*. La URL y el
   modelo se rellenan solos y la **clave de DeepSeek queda guardada**, no se pierde.
3. Pega la clave de OpenRouter y pulsa **Probar conexión** → **Guardar**.

Para elegir otro modelo: botón **«Modelos gratis»** (junto al campo Modelo). Consulta el
catálogo en vivo, muestra **solo los modelos que soportan herramientas** (imprescindible
para que Nexo opere la PC), con su contexto y precio, y aplica el que elijas con doble clic.

**Modelo por defecto: `openrouter/free`** — un alias que enruta automáticamente a un modelo
de coste cero disponible. Así nunca te quedas sin servicio si un modelo gratis se satura.

**Lo que hay que saber de los modelos gratuitos:**

| Aspecto | Realidad |
|---|---|
| Coste | 0 USD |
| Límite | ~20 peticiones/minuto y ~50 peticiones/día si nunca cargaste 10 USD (sube a ~1000/día si cargas 10 USD una vez). Una tarea de Nexo gasta 2–4 peticiones, así que son unas 15–25 tareas diarias. |
| Calidad | Son modelos pequeños: aciertan en tareas normales, pero se equivocan más con herramientas y a veces repiten pasos. |
| Privacidad | **Importante**: OpenRouter indica que los endpoints gratuitos puede que usen tus datos para entrenamiento. No los uses con información confidencial. |
| Disponibilidad | Cambian de un día a otro; el botón «Recargar» del catálogo los actualiza. |
| Velocidad | **Muy lenta**: pueden ser 8–12 veces más lentos que DeepSeek (en esta PC, 22 s por turno frente a 2 s). Ver sección 7.4. |

**Alternativas de pago muy baratas** (precio por 1 millón de tokens, entrada/salida):
`upstage/solar-mini-4-5` (0,010/0,040), `mistralai/mistral-nemo` (0,029/0,030),
`inclusionai/ling-3.0-flash` (0,021/0,063). Comparado con eso, `deepseek-chat` (0,32/0,89)
sigue siendo excelente calidad-precio, y `openrouter/auto` deja que OpenRouter elija.

---

## 7.2 Modo manos libres (diálogo continuo)

Pensado para hablar sin tocar el teclado. El ciclo es:

```
escuchar → pensar → responder en voz alta → pausa breve → escuchar …
```

- **Activar**: botón **«Manos libres»** en la barra superior. Aparece una franja con el
  estado y un botón **Detener**.
- **Hablar normal**: al terminar la frase (1,2 s de silencio) Nexo procesa y contesta.
- **Salir**: di «adiós», «para», «detente», «alto», «hasta luego»… o pulsa Detener; también
  al cerrar la ventana.
- **Se apaga solo** tras 3 escuchas seguidas sin voz (configurable en `config.json`:
  `manos_libres_silencios`).
- Micrófono y voz deben estar activos, y necesitas la clave API.
- La pausa tras hablar evita que el micrófono capture la propia voz de Nexo. Usa auriculares
  si el altavoz está muy alto: mejora mucho la detección.

## 7.3 Modo intérprete (traducción en vivo)

Traduce una conversación entre dos personas, **solo español e inglés**.

**Se lo pides hablando o escribiendo, como cualquier otra cosa:**

> «Nexo, ayúdame de intérprete.»
> «Traduce lo que diga, en español e inglés.»
> «Haz de traductor entre español e inglés.»

Nexo reconoce la petición y **activa el modo él solo** al terminar de responder: no hay que
buscar botones. Si prefieres, el botón **«Intérprete»** sigue existiendo como atajo.

1. Al activarse, Nexo confirma en una frase y empieza a escuchar.
2. Habla una persona: Nexo la transcribe, detecta en qué idioma habló, la traduce y **la dice
   en voz alta con la voz de ese idioma** (inglés con acento inglés real, no con voz española).
3. **No obliga a alternar**: sigue escuchando el idioma que se está hablando, así una misma
   persona puede decir varias frases seguidas. Mientras tanto, el audio se reconoce en
   **los dos idiomas a la vez** y se queda con la mejor transcripción, de modo que el otro
   interlocutor también es entendido al instante.
4. En el chat queda el registro bilingüe: `[Español] …` / `[Inglés] …`.

**Salir**: di «adiós» / «terminar interpretación», pídele «deja de interpretar» (Nexo lo
entiende y lo detiene) o pulsa Detener.

**Solo español e inglés**

Los demás idiomas (portugués, francés, alemán) se retiraron del modo intérprete porque el
reconocimiento y la voz no daban resultados fiables y multiplicaban las opciones. El código
sigue preparado por si se rehabilitan más adelante.

**Voz correcta para cada idioma**

Cada idioma tiene su voz neuronal: Español `es-MX-DaliaNeural`, Inglés `en-US-AriaNeural`.
Antes el inglés se decía con la voz española (sonaba "hispano"); ahora la voz cambia
automáticamente según el idioma de la traducción. Si te quedas sin Internet, el respaldo
local (SAPI) también elige una voz del idioma correspondiente.

**Consejos y límites**

- Habla en frases cortas y con pausas: es cuando mejor reconoce y traduce.
- La traducción usa el mismo proveedor de IA que el resto (cuesta unos pocos tokens por
  frase). Sin clave API no arranca.
- Es interpretación consecutiva, no simultánea perfecta: hay ~1–3 s entre que hablas y suena
  la traducción (reconocimiento + traducción + voz).
- Los nombres propios se conservan; los modismos pueden perder matiz.
- Con auriculares evitas que la traducción se cuele por el micrófono y se traduzca a sí misma.
  (Nexo además descarta ese eco, pero los auriculares son lo ideal.)

**Blindaje de números (importante)**

El modo intérprete **verifica los números** contra el original después de traducir: horas,
precios, teléfonos, fechas, cantidades y medidas. Si el modelo pierde o cambia alguno, pide
una segunda pasada correctiva antes de decirlo en voz alta. Entiende formatos equivalentes
(`3,5` = `3.5`, `1.250` = `1,250`) para no corregir lo que ya está bien. En la prueba real:
`15:30`, `sala 302`, `25,5 kilos`, `1.250 dólares`, `555-1234` y `9:00` se conservaron todos.

**Para que la conversación sea más fluida**

- **Rechazo de eco**: si el micrófono capta la propia traducción de Nexo, se ignora en vez de
  contarla como un turno nuevo (eso era lo que rompía el ciclo).
- **No cambia de idioma por una sola palabra**: solo usa la detección con frases de 2+ palabras.
- **No abandona tan fácil**: tolera 5 silencios seguidos (antes 3) y, si el micrófono falla al
  instante, reintenta hasta 3 veces sin contarlo como silencio.
- **Te dice en qué idioma escucha**: la barra de estado muestra «Escuchando en Inglés…» y
  «Traduciendo en voz alta…», así sabes cuándo hablar.
- **Pausa tras hablar** (0,45 s) para no oírse a sí mismo, manteniendo la alternancia rápida.

**Números: qué hace Nexo exactamente**

1. Traduce con la instrucción explícita de no tocar números, horas, fechas, precios ni medidas.
2. Compara los valores numéricos del original con los de la traducción (normalizando formatos).
3. Si falta alguno, hace una **segunda pasada correctiva** indicando los valores exactos.
4. Solo acepta la corrección si realmente recupera números; si no, conserva la primera versión.

---

## 7.4 Velocidad: por qué a veces tarda y cómo va rápido

La latencia depende casi por completo del **proveedor de IA** que tengas elegido. Medido en
esta misma computadora, el 11/12/2026:

| Prueba | OpenRouter `openrouter/free` | DeepSeek `deepseek-chat` |
|---|---|---|
| Llamada mínima | 3,3 s | 1,1–2,2 s |
| Turno con una herramienta | **22,4 s** | **1,9–2,6 s** |
| Traducción de una frase | 6,1 s | **1,1 s** |
| Primera palabra (con streaming) | — | **0,68 s** |

**Los modelos `:free` de OpenRouter son gratis pero pueden ser 8–12 veces más lentos**:
los comparten miles de usuarios y el enrutador prueba modelos saturados. Úsalos para
experimentar o tareas puntuales, no para trabajar. Nexo te avisa en el pie de la ventana
cuando estás con un modelo gratuito (`modelo gratis: puede ir lento`).

**Lo que Nexo hace ahora para ser rápido** (con cualquier proveedor):

1. **Conexión reutilizada en el intérprete**: antes se abría una conexión HTTPS nueva por
   cada frase (medio segundo o más de más); ahora se reutiliza y además se **precalienta al
   activar el modo**, mientras el usuario empieza a hablar.
2. **Menos tokens en la traducción** (tope de 220) y detección de idioma cacheada: menos
   trabajo por frase.
3. **Escucha más ágil en el intérprete**: cierra la frase a los **0,7 s** de silencio y deja
   solo **0,3 s** antes de volver a escuchar.
4. **Reconocimiento en los dos idiomas en paralelo**: tarda lo mismo que uno solo.
5. **Streaming** en el chat y **habla por frases** en manos libres: el audio empieza antes.
6. **Historial compactado** y **descripciones de herramientas comprimidas**.

**Cómo seguir mejorando la velocidad**

- Elige **DeepSeek** en *Ajustes → Proveedor* para el día a día (tu clave queda guardada:
  cambiar de proveedor ya no borra las demás).
- Usa frases cortas: cada petición es más rápida y la respuesta se habla antes.
- Pulsa **Limpiar chat** cuando cambies de tema: menos historial = respuestas más rápidas.

---

## 7.5 Perfil MisterBot (asistente académico)

Nexo puede adoptar la personalidad y el entrenamiento de **MisterBot**, tu asistente académico
de siempre, ahora con todas las herramientas reales de Nexo.

**Qué cambia:** pasa a comportarse como tu colega académico de Ingeniería: portafolios y
resultados ABET, evaluación de proyectos con rúbricas, revisión de cálculos y normativa
(ACI, AISC, ASCE, AASHTO), redacción técnica, tutoría didáctica para estudiantes, cronogramas
y presupuestos, y apoyo general de la labor docente (clases, material, informes, correos).

**Roles que adopta solo, según lo que le pidas:** Asesor (ABET), Revisor de Cálculos,
Redactor Académico, Tutor de Estudiantes y Planificador de Proyectos.

**Cómo se activa o se cambia:** en la **pestaña de agentes** de la ventana elige
`🎓 MisterBot` (o deja `Auto`). Su personalidad vive en `perfiles\misterbot.md`, que puedes
editar; y para crear un colaborador nuevo usa *Oficina → ＋ Nuevo colaborador*. El **nombre**
de cualquier agente se cambia con *Oficina → Editar*.

**Cómo está hecho:** el entrenamiento vive en `perfiles\misterbot.md`, un archivo de texto que
se añade al mensaje de sistema. Puedes editarlo para ajustar el tono, añadir tus normas o
criterios. Para usar otro archivo de perfil base, cambia `perfil` en `config.json` (o crea un
colaborador con sus propias instrucciones). No hay que tocar código.

**Herramientas del perfil académico:** para que no se ponga a explorar el sistema, el perfil
oculta PowerShell, abrir programas, capturas y exploración de carpetas (quedan 26 de 36
herramientas). Además le pide entregar rúbricas y explicaciones **en el chat** y crear Word/Excel
solo cuando lo pidas explícitamente. Si haces tu propio perfil, puedes ocultar herramientas con
una línea al inicio:
`<!-- ocultar: ejecutar_powershell, abrir_programa -->`.

**Memoria:** cada asistente tiene su propia memoria persistente (`memorias\<id>.md`) y comparte
la memoria común (`memoria.md`). Se rellena sola con datos duraderos y también puedes pedir
«recuerda que…». Detalles en la sección 7.8.

> Robustez añadida: si el modelo insiste en repetir la misma herramienta, Nexo bloquea la
> repetición y cierra el turno con una respuesta; si algún modelo filtra los marcadores de la
> herramienta como texto (`<|tool_call…`), se limpian solos. Así una petición como «hazme una
> rúbrica» no se queda 20 pasos dando vueltas ni muestra basura interna.

---

## 7.6 Documentos, PDF e imágenes (OCR)

Nexo puede leer, crear y editar documentos reales con tu Office instalado:

| Formato | Leer | Crear / editar |
|---|---|---|
| Word `.docx` | sí | sí (`word_crear`, `word_editar`) |
| Excel `.xlsx` | sí | sí (`excel_crear`, `excel_escribir`) |
| PowerPoint `.pptx` | sí | sí (`ppt_crear`) |
| **PDF `.pdf`** | sí (texto o **OCR** si está escaneado) | crear PDF desde Word (`pdf_convertir`) |
| **Imágenes** `.png`, `.jpg`… | sí, con **OCR** | — |

**PDF:** pídele «léeme este PDF» o «resume el PDF de la carpeta X». Si tiene texto, lo extrae
página por página; si es **escaneado** (o tiene el texto como vectores), lo convierte a imagen
y lo pasa por OCR (español e inglés), **enderezando las páginas giradas**. Límites:

- El OCR puede confundir alguna letra o acento: para datos críticos, revisa el texto.
- **PDFs grandes o de muchas páginas**: se leen por rangos. Nexo devuelve páginas completas
  y te dice qué rango pedir después (`paginas='13-18'`); así no corta el texto ni se queda
  leyendo página por página. Con dos o tres rangos suele bastar para un resumen.
- Hay un tope de lecturas por turno: si el modelo intenta leer de más, Nexo lo detiene y lo
  obliga a crear el documento o responder con lo que ya tiene.
- Si el PDF está **protegido con contraseña**, avisa y no lo lee.

**Imágenes:** «léeme el texto de esta imagen» usa OCR nativo de Windows (no necesita Internet).
Y si configuras un modelo con visión en *Ajustes → Modelo de visión* (por ejemplo
`google/gemini-2.5-flash`), puedes pedir «describe esta imagen» para fotos o diagramas.

**Documentos largos:** para guías, informes o rúbricas extensas, Nexo crea el archivo con el
título y la introducción y **añade el resto por secciones** (así el modelo no corta el texto).
Si aun así una llamada llega cortada, Nexo **descarta esa llamada rota y reintenta dividiendo
el trabajo**; no te muestra un error raro. Probado con un documento real de 16 párrafos
(≈37 KB) creado en unos 6 segundos.

**Si pides un archivo con ruta y nombre, se crea:** Nexo verifica que la tarea termine en un
archivo y, si el modelo solo contesta con texto, le recuerda crearlo antes de dar el turno por
cerrado. Probado con un PDF real de 20 páginas: leyó 4 rangos y creó
`Resumen_Assessment_Plan.docx` (35 párrafos, ≈7 000 caracteres) en 17 segundos.

> Requiere `pypdf`, `pymupdf` y `winsdk` (los instala `instalar.bat`). En una instalación
> antigua, ejecuta `instalar.bat` de nuevo.

---

## 7.7 Apariencia: tema claro, fondo y tipografía

La interfaz tiene un **tema claro profesional** parecido a una app de mensajería:

- **Tus mensajes** salen a la derecha en verde claro; **los de Nexo** a la izquierda en blanco,
  con fondo beige claro tipo WhatsApp.
- **Fondo personalizable**: en *Ajustes → Fondo del chat* pulsa **Elegir…** y selecciona una
  imagen (se recorta sola para cubrir la ventana). **Quitar** vuelve al fondo liso.
- **Fuente y tamaño de letra**: en *Ajustes → Fuente del chat* elige entre Segoe UI, Calibri,
  Arial, Verdana, Tahoma, Georgia, Trebuchet MS o Consolas; en *Tamaño de letra* elige de 9 a
  20. Se aplica al instante al chat y a la caja de escritura, y se guarda en `fuente_chat` y
  `tamano_fuente`.
- **Menú desplegable**: la cabecera solo muestra el título, el agente activo y «☰ Menú»; dentro
  están Limpiar chat, Oficina, Memoria, Ajustes y los modos de voz.
- Todo lo demás (ajustes, botones, panel) usa colores claros y legibles.

> La imagen de fondo se guarda dentro de tu configuración (`fondo_chat`); si la borras o
> mueves el archivo, Nexo vuelve al fondo liso sin romperse.

## 7.8 Memoria persistente por asistente

Cada asistente recuerda lo suyo entre sesiones, sin que tengas que repetirlo:

- **Memoria propia**: `memorias\<id>.md` (por ejemplo `memorias\abet.md`, `memorias\misterbot.md`).
- **Memoria compartida**: `memoria.md`, visible para todos.
- **Automática**: al terminar un turno, en segundo plano se extraen datos duraderos (nombre,
  preferencias, proyectos, rutas, decisiones estables) y se guardan con la marca `auto`. No
  guarda saludos ni preguntas. Puedes desactivarla en *Ajustes → Memoria automática*.
- **Manual**: di «recuerda que…» y se usa la herramienta `recordar`; también puedes pedirle que
  olvide una nota («olvida lo de…»).
- **Ver y borrar**: *Menú → Memoria…* muestra las notas del asistente actual y las compartidas,
  y permite borrar solo las del asistente actual.
- **Privacidad**: las notas se guardan en tu PC (`memorias\` y `memoria.md`, ambos excluidos de
  Git). La extracción automática usa tu proveedor de IA, como cualquier otra respuesta.

Ejemplo: en `🎓 MisterBot` dices «recuerda que la rúbrica de Estructuras usa 4 niveles»; en
`🎯 Asesor` dices «recuerda que el informe va en inglés». Cada uno conserva lo suyo.

## 7.9 Modo Reunión (apuntes y acta automática)

Para reuniones donde hablan varias personas, NexoOffice puede **tomar apuntes sin interrumpir**
y al final entregarte un **acta en Word**.

**Cómo activarlo**

- Pulsa **Menú → «Reunión»** (te pregunta qué escuchar), o
- pídeselo hablando o escribiendo: «Nexo, toma apuntes de la reunión» / «hazme un acta de la
  reunión» / «registro de la reunión». La oficina usará la herramienta `iniciar_reunion`
  (distinta del intérprete, que es solo para traducir).
- Si quieres el acta en una ruta concreta: «…y guárdala en `C:\MisDocumentos\Acta_Reunion.docx`».

**Fuentes de audio: micrófono y/o audio del sistema**

![Fuente de audio de la reunión](docs/captura-reunion.png)

- En *Ajustes → Reunión: escuchar* elige **Micrófono**, **Audio del sistema** o
  **Micrófono + audio del sistema**. Al pulsar *Menú → Reunión* puedes cambiarlo en cada
  reunión.
- **Audio del sistema**: captura lo que suena por los altavoces/auriculares predeterminados de
  Windows (videollamadas, videos, presentaciones). Úsalo si tu micrófono está silenciado en la
  conferencia o si quieres incluir a quienes hablan desde otro sitio.
- **Micrófono + audio del sistema**: captura las voces de la sala y las de la videollamada; si
  una misma frase llega por las dos fuentes, se guarda una sola vez.
- **Audio del sistema** se captura localmente con WASAPI loopback y **no se guarda**: solo se
  transcribe. Se escucha la salida predeterminada de Windows; si tienes varias salidas (por
  ejemplo, auriculares y altavoces), cambia la predeterminada en Windows.
- En modo **solo audio del sistema** la frase «terminar reunión» no se oye (esa orden solo se
  reconoce por el micrófono): pulsa **Detener** para terminar.
- Si la opción de audio del sistema aparece deshabilitada, ejecuta `instalar.bat` (instala
  `pyaudiowpatch`) y revisa que Windows tenga una salida de audio activa.

**Durante la reunión**

- Escucha en **español e inglés a la vez**; cada intervención se guarda con su hora y su
  origen (`[10:05] (ES · Sistema) …` o `[10:05] (ES · Micrófono) …`) y aparece en el chat.
- **No responde en voz alta** ni interrumpe. Puedes hablar varios participantes por turnos.
- **Para terminar**: di «terminar reunión», «fin de la reunión», «detener reunión» (si escucha
  el micrófono) o pulsa **Detener**.

**Al terminar**

1. Se redacta un acta con: datos, participantes mencionados, temas tratados, acuerdos, tareas y
   próximos pasos.
2. Se guarda en Word (`Acta_Reunion_AAA-MM-DD_HHMM.docx` en tu carpeta de trabajo, o en la ruta
   que hayas indicado) y el resumen aparece en el chat.

**Límites honestos**

- No distingue quién habla (sin diarización): las líneas son de «los presentes»; cuando hay
  dos fuentes, se marcan como «Micrófono» o «Sistema», pero no quién habla dentro de cada una.
  El acta solo nombra a quien se mencione por nombre.
- El reconocimiento puede confundir alguna palabra; el acta se basa en la transcripción y el
  modelo no debe inventar acuerdos.
- No es grabación de audio ni video: solo texto transcrito; el audio no se guarda.
- Si no se capta ninguna voz, te lo avisa y no crea un acta vacía.

---

## 8. Problemas y soluciones

**La instalación falla con «Failed to build 'pygame'» o «CERTIFICATE_VERIFY_FAILED / certificate has expired».**
La causa habitual es que la PC tenga **Python 3.13 o superior** (por ejemplo 3.15): `pygame`
no tiene paquete precompilado para esa versión, pip intenta compilarlo y falla al descargar
las herramientas de compilación. Usa siempre **Python 3.11 o 3.12**. El `instalar.bat` actual
ya lo detecta, ignora las versiones incompatibles e instala Python 3.12; además recrea el
entorno `%LOCALAPPDATA%\NexoApp\venv` si estaba hecho con una versión no compatible.
Si el mensaje de certificado aparece en una PC con Python 3.12, revisa que la **fecha y hora
de Windows** sean correctas (un reloj atrasado hace caducar los certificados). Después borra
`%LOCALAPPDATA%\NexoApp\venv` y ejecuta `instalar.bat` otra vez. El registro completo queda en
`logs\instalacion.log`.

**No abre la ventana.**
Ejecuta `iniciar.bat` desde una consola: si falla, mostrará el error y `logs\nexo.log`
tendrá el detalle. Si dice que faltan dependencias, corre `instalar.bat`.

**“La clave API no es válida”.**
Cópiala de nuevo completa (sin espacios). Verifica que sea del proveedor elegido en
*Ajustes* (una clave de OpenAI no sirve para DeepSeek).

**“La cuenta no tiene saldo”.**
Recarga en la web del proveedor. DeepSeek cobra por uso; con 2 USD sobra para empezar.

**No me escucha.**
Revisa que el micrófono funcione en Windows (Configuración → Sonido → Entrada), que *Voz*
esté en “sí” y que el testigo no esté en silencio. El reconocimiento necesita Internet.
Prueba en *Ajustes → Probar voz* para confirmar el altavoz.

**En una videollamada no toma apuntes si tengo el micrófono silenciado.**
En *Ajustes → Reunión: escuchar* elige **Audio del sistema** o **Micrófono + audio del
sistema**, o al pulsar *Menú → Reunión* elige una de esas opciones. Se escucha la salida
predeterminada de Windows (los altavoces/auriculares por donde oyes la llamada). Si la opción
no está disponible, ejecuta `instalar.bat` (instala `pyaudiowpatch`) y comprueba que Windows
tenga una salida de audio activa. En modo solo sistema, termina pulsando **Detener**.

**La búsqueda devuelve solo Wikipedia.**
Es lo esperado sin clave de búsqueda. Ver sección 6.

**Word/Excel tardan o dan error al convertir a PDF.**
Nexo usa tu Office instalado para el PDF. Si Office está pidiendo activación, ábrelo una vez
a mano y acepta.

**Perdí la clave API o la configuración se dañó.**
Nexo guarda **copias de seguridad automáticas** antes de cada cambio en
`logs\config_backup\` (las 10 últimas). Copia el archivo más reciente sobre `config.json` y
recuperas proveedor, modelo y claves. Si no hubiera copia, vuelve a pegar la clave en
*Ajustes*: el resto de tu configuración se conserva.

**Quiero empezar de cero.**
Borra `memoria.md` (notas compartidas), la carpeta `memorias\` (notas de cada asistente) y/o
`config.json` (volverá a pedir la clave).

---

## 9. Estructura del proyecto

```
NexoOffice\
├── README.md              ← presentación y guía rápida (para GitHub)
├── LEEME.md               ← este manual completo
├── LICENSE                ← licencia MIT
├── iniciar.bat            ← doble clic para abrir
├── instalar.bat           ← prepara el entorno en una PC nueva
├── run_nexo.py            ← lanzador
├── config.ejemplo.json    ← plantilla de configuración (tu config.json no se publica)
├── memoria.md             ← notas compartidas (no se publica)
├── memorias\              ← memoria propia de cada asistente (no se publica)
├── perfiles\              ← personalidades (misterbot.md, los tuyos)
├── requirements.txt
├── assets\                ← icono y fondo por defecto
├── docs\                  ← capturas para la documentación
├── logs\nexo.log          ← diagnóstico (no se publica)
├── nexo\
│   ├── gui.py             ← ventana de chat
│   ├── agent.py           ← bucle del agente (decide y usa herramientas)
│   ├── llm.py             ← conexión con el proveedor de IA
│   ├── voz.py             ← voz a texto y texto a voz (con voz por idioma)
│   ├── voces.py           ← catálogo de voces neuronales (masculinas/femeninas)
│   ├── conversacion.py    ← bucle de diálogo continuo y habla por frases
│   ├── interprete.py      ← modo intérprete (traducción en vivo)
│   ├── idiomas.py         ← detección de idioma y elección de transcripción
│   ├── modos.py           ← peticiones de modo hechas por el asistente
│   ├── oficina.py         ← NexoOffice: agentes, colaboradores y enrutado
│   ├── reunion.py         ← modo reunión: apuntes de varios hablantes
│   ├── audio_sistema.py   ← audio del sistema (WASAPI loopback) para reuniones
│   ├── perfiles.py        ← carga de personalidades desde perfiles\
│   ├── config.py          ← ajustes (con copias de seguridad automáticas)
│   ├── memoria.py         ← memoria permanente
│   ├── rutas.py           ← resolución de rutas
│   ├── registry.py        ← registro de herramientas (el contrato)
│   ├── chatview.py        ← chat con burbujas y fondo (tema claro)
│   ├── ocr.py             ← OCR nativo de Windows para imágenes y PDF
│   ├── vision.py          ← descripción de imágenes con modelo con visión
│   ├── cli.py             ← modo consola
│   └── tools\
│       ├── archivos.py    ← leer/escribir/mover/buscar/papelera
│       ├── sistema.py     ← PowerShell, programas, capturas, info
│       ├── web.py         ← buscar, investigar, leer páginas/enlaces y descargar
│       ├── modo_voz.py    ← activar/detener el intérprete por diálogo
│       ├── vision.py      ← leer imágenes (OCR) y describirlas
│       └── office.py      ← Word, Excel, PowerPoint, PDF
└── pruebas\               ← pruebas automáticas
```

## 10. Pruebas automáticas (si algo se rompe)

Hay 194 pruebas automáticas en total:

```powershell
$py = "$env:LOCALAPPDATA\NexoApp\venv\Scripts\python.exe"
& $py -m pruebas.test_integracion      # núcleo, herramientas, memoria y web (30)
& $py -m pruebas.test_office           # Word, Excel, PowerPoint y PDF (13)
& $py -m pruebas.test_voz --sin-audio  # voz, micrófonos, selector y umbral (16)
& $py -m pruebas.test_voces            # catálogo de voces (incluye Puerto Rico) (6)
& $py -m pruebas.test_gui              # ventana, menú, fuente, ajustes y modos (15)
& $py -m pruebas.test_ocr              # OCR de imágenes y PDFs escaneados (6)
& $py -m pruebas.test_oficina          # agentes, nombres, pestaña y colaboradores (12)
& $py -m pruebas.test_reunion          # reunión: micrófono, audio del sistema y acta (10)
& $py -m pruebas.test_openrouter       # catálogo OpenRouter y claves por proveedor (11)
& $py -m pruebas.test_conversacion     # bucle continuo, reintentos y voz por turno (12)
& $py -m pruebas.test_interprete       # dirección, voz por idioma, números y eco (26)
& $py -m pruebas.test_streaming        # streaming, argumentos rotos y pausas (15)
& $py -m pruebas.test_idiomas          # detección de idioma y elección de transcripción (8)
& $py -m pruebas.test_modos            # activación natural del intérprete (6)
& $py -m pruebas.test_perfiles         # perfiles de personalidad y MisterBot (8)
```

> Las pruebas **nunca tocan tu `config.json`**: usan configuraciones temporales.

## 11. Verificación real ya hecha

El 10/12/2026 se probó de punta a punta con una clave real de DeepSeek:

- Conexión: correcta en 3,2 s.
- Petición: «Crea un documento de Word con el título … y tres viñetas».
- El asistente eligió la herramienta `word_crear`, creó el archivo (37 KB, 6 párrafos) y
  respondió en 2,9 s indicando la ruta.
- El documento quedó como ejemplo en `ejemplos\Prueba_Nexo.docx`.
- Coste de ese turno: ~10.800 tokens ≈ 0,003 USD con `deepseek-chat`.

El 15/12/2026 se verificó con el modelo real de OpenRouter:

- **Búsqueda web**: «busca en internet los mejores sensores de temperatura…» → usó
  `investigar_web` y `leer_pagina`, respondió con tres opciones y URLs en ~34 s (5 consultas
  web). La búsqueda gratuita pasó a usar `ddgs` (DuckDuckGo) con Bing/Wikipedia de respaldo.
- **Memoria automática**: «recuerda que prefiero los informes en español…» guardó notas en
  `memorias\nexo.md` (manuales y automáticas) sin tocar la memoria de otros agentes.
- **Modo reunión**: acta de 25 párrafos con el modelo real en ~2 s (ver 7.9).

El 16/12/2026 se verificó la captura del **audio del sistema** para reuniones:

- Se reprodujo una voz por los altavoces/auriculares y se capturó con WASAPI loopback
  (`pyaudiowpatch`): 44,1 kHz estéreo convertido a 16 kHz mono; el texto se transcribió en
  español (con pequeños errores propios del reconocimiento, como es normal).
- El modo reunión se probó con **dos fuentes** (micrófono + sistema): guarda las
  intervenciones de ambas, las etiqueta y evita frases duplicadas; también funciona solo con
  audio del sistema (sin micrófono).

## 12. Ideas para ampliarlo

- Agregar herramientas nuevas en `nexo\tools\` con el decorador `@herramienta`: el asistente
  las descubre solo, sin tocar la interfaz.
- Cambiar el nombre, el carácter y las reglas del asistente en
  `nexo\agent.py` → `PLANTILLA_SISTEMA`.
- Añadir un atajo de teclado global o “palabra de activación” para manos libres.
- Empaquetar en un `.exe` con PyInstaller para llevarlo en USB.

