# AGENTS.md · Proyecto local (F:\IA en local)

Guía para agentes (OpenCode + Qwen4 local). Todo es local: no uses servicios
externos, Remotion Lambda, Edge TTS ni descargas automáticas de modelos.

## Contexto del repositorio

- Raíz de trabajo: `F:\IA en local`
- Documentación principal: `README.md`
- `estudio-remotion\`: proyecto Remotion instalado y funcional.
- `estudio-video\`: generador de historias/bloques y plantilla de proyectos.
- `estudio-manga\`: timeline de manga y audio.
- `voz-tts\`: Chatterbox local (interfaz Gradio y `batch_tts.py`).
- `qwen4-lab\`: proxy local de Qwen (`127.0.0.1:8082`) y `llama-server`
  (`127.0.0.1:8080`).
- Comandos de OpenCode en `.opencode\commands\`: `/watch-video`,
  `/setup-video-vision`, `/revisar-render`, `/crear-manga`, `/crear-voz`,
  `/estado-proyecto`, `/crear-video-remotion`, `/mi-video-remotion`,
  `/animacion-2d-remotion`, `/sfx-remotion`.
- Skills de proyecto en `.opencode\skills\`: `video-perception`,
  `voz-tts-local`, `estudio-manga`, `estudio-local-qa` y `audio-local`; skills
  oficiales de Remotion en `estudio-remotion\.agents\skills\`.
- Subagente de solo lectura `qa-local` en `.opencode\agent\qa-local.md` para
  tests, lint y QA de renders; no edita archivos ni arranca modelos.
- MCP local `estudio-local` en `estudio-local-mcp\` (tools `diagnose`,
  `validate`, `status`, `qa` y `ocr` de solo lectura; no arranca modelos ni
  renderiza). Su bloque en `opencode.jsonc`/`opencode.v2.jsonc` lo añade el
  usuario a mano.
- Plan de mejoras del agente (fases 1–3): `.opencode\PLAN_MEJORAS.md`.

## Code mode / ejecución de herramientas

- El runtime de code mode (`execute`) está aislado: **no es Node.js** y no
  expone `fs`, `child_process`, `path`, etc. No intentes `import fs` ni
  `require('fs')` ahí.
- Para archivos usa las herramientas `read`/`write`/`edit`/`glob`/`grep`; para
  comandos y procesos usa `shell` o un script de Python.
- Para Remotion lanza `cmd /c "npm run lint"` o `cmd /c npx remotion render ...`
  desde `shell` (o `npx.cmd` con `shell=False` desde Python).

## Remotion (instalado en este equipo)

- Ruta del proyecto: **`F:\IA en local\estudio-remotion`**
- Versión: Remotion 4.0.550, React 19, TypeScript estricto, Chrome Headless
  Shell local en `node_modules\.remotion`.
- Antes de tocar Remotion, lee `estudio-remotion\README.md` y
  `estudio-remotion\package.json`; mira `src\Root.tsx` para las composiciones
  existentes (`Prueba`, `Historia`, `Timeline`).
- Comandos útiles desde `F:\IA en local\estudio-remotion`:
  - Lint/tipos: `cmd /c "npm run lint"`
  - Studio: `cmd /c "npm run dev"`
  - Render: `cmd /c npx remotion render <Composicion> <salida.mp4> --scale=0.5`
    (borrador 540p) o sin `--scale` para 1080p.
- **PowerShell bloquea `npm.ps1`/`npx.ps1`**: usa `cmd /c` o, desde Python,
  `shutil.which("npx.cmd")` con `shell=False`.
- QA de un render:
  `python "F:\IA en local\estudio_local.py" qa "<mp4>" --width <w> --height <h> --fps <fps>`
  (añade `--no-audio` solo si el vídeo es mudo).
- Flujos guiados recomendados:
  - `/crear-video-remotion` (puente directo)
  - `/mi-video-remotion` (vídeo desde `historia.json` o timeline de manga)
  - `/animacion-2d-remotion` (animación 2D a medida desde un brief)
- No modifiques `Prueba`, `Historia`, `Timeline` ni `puente.py` salvo petición
  expresa (ya soportan `sfx` y `musica` opcionales; tests en `test_puente.py`).
  No instales paquetes npm nuevos sin permiso.
- No sobrescribas ni borres archivos del usuario; el puente copia audio/fotos
  originales a `estudio-remotion\public\jobs\<job>\` sin tocarlos.

## SFX y música de fondo locales

- SFX: `F:\IA en local\sfx-locales\` (69 WAV en `wav\`, `catalogo.json` y `README.md`).
  - 11 sintéticos CC0 (`generar_sfx.py`, determinista), 50 de packs Kenney CC0
    vía `soundcn` (interfaz, impactos, objetos, pasos, ciencia ficción, jingles)
    y 8 demos de `remotion.media` (procedencia documentada; licencia no explícita).
  - `catalogo.json` incluye `archivo`, `duracion_s`, `uso`, `volumen_sugerido`,
    `categoria`, `origen`, `licencia` y `fuente`.
  - Volúmenes recomendados: 0,20–0,35; baja a 0,12–0,18 si coincide con voz.
- Música de fondo: `F:\IA en local\musica-fondo\` (32 MP3 CC0 1.0 en `pistas\`,
  `catalogo.json` por situación con `volumen_con_voz` y `volumen_sin_voz`, README).
  Se elige por `archivo` o por `situacion` (primera pista del catálogo con esa etiqueta).
- En `historia.json` y `timeline.json`: claves opcionales `sfx` (lista con `en`
  en segundos o `frame`, `archivo`, `volumen` opcional) y `musica` (objeto con
  `archivo`/`situacion`, `volumen`, `entrada`, `salida`, `bucle`).
  El puente `estudio-remotion\puente.py` resuelve nombres de las bibliotecas,
  copia los recursos a `public\jobs\<job>\` y los monta en `Historia`/`Timeline`.
  Si falta `volumen`, usa el sugerido del catálogo. `--sin-audio` solo quita la
  narración; el QA exige pista de audio si hay narración, música o SFX.
- Para animaciones 2D o proyectos Remotion propios: copia los archivos a
  `public\sfx\` / `public\videos\<slug>\musica\` y monta con `<Sequence>` +
  `<Audio>` o con `SfxTrack.tsx` / `MusicaFondo.tsx` (en
  `sfx-locales\integracion\` y `musica-fondo\integracion\`).
- No descargues SFX ni música durante un proyecto ni uses URLs externas de
  audio; añade solo archivos locales con licencia clara. Comandos OpenCode:
  `/sfx-remotion`, `/animacion-2d-remotion`. Detalles en `sfx-locales\README.md`
  y `musica-fondo\README.md`.

## Navegación permitida de Qwen (lista blanca)

- `F:\IA en local\enlaces-permitidos.txt` es la lista editable de URLs/patrones
  que Qwen puede abrir con `webfetch` (por defecto `https://www.remotion.dev/*`
  y `https://remotion.dev/*`). Una URL o patrón por línea; `*` = cualquier texto.
- Tras editar la lista ejecuta:
  `python "F:\IA en local\configurar_navegacion_qwen.py"` (y `--verificar` para
  comprobar). El script escribe el bloque `// INICIO reglas_navegacion_qwen` en
  la config global `%USERPROFILE%\.config\opencode\opencode.jsonc`, en
  `F:\IA en local\opencode.jsonc` y en `opencode.v2.jsonc`.
- Reglas generadas (gana la última coincidente): `websearch` siempre `deny`,
  `webfetch` `deny` por defecto y `allow` solo para cada enlace de la lista;
  `edit` `deny` sobre la lista, el script y las tres configs para que Qwen no
  pueda levantar el bloqueo. No pidas a Qwen búsqueda web abierta.
- Para permitir una página concreta añade su URL exacta; para una sección con
  subpáginas usa `https://dominio/ruta/*`. No añadas dominios amplios sin revisar.

## Audio: seguridad Qwen / Chatterbox

- En este equipo **Qwen y Chatterbox no deben ejecutarse a la vez** (la CPU sube
  a ~83 W y 99 °C). El agente **no** debe arrancar `voz-tts`/Chatterbox ni cargar
  otro modelo de voz mientras Qwen esté corriendo.
- El audio lo prepara siempre el usuario (Generador de Voz o grabación propia).
  Flujo en dos sesiones:
  1. Con Qwen activo, si el usuario lo pide («prepara el guion»), el agente deja
     el guion por escenas (`guion_chatterbox.json`/`.txt`) y se detiene.
  2. El usuario cierra Qwen, genera los WAV con Chatterbox y cierra también la
     app de voz.
  3. El usuario vuelve a Qwen y pasa la ruta de los audios; el agente continúa.
- No uses Edge TTS, voces en la nube ni URLs externas de audio.
- Tras generar audio con Chatterbox, comprueba que el proceso de voz esté
  cerrado antes de continuar con Qwen.

## Transcripción de audio

- Qwen4 (llama-server) no tiene entrada de audio (`modalities.audio=false`).
- Para transcribir usa el MCP local `video-vision`:
  - `video_transcribe` acepta vídeos **y audios sueltos** (WAV, MP3, M4A, AAC,
    FLAC, OGG, OPUS, WMA, AIFF) mediante faster-whisper local.
  - `video_analyze` / `video_detail` con `include_audio=true` sincronizan
    transcripción y fotogramas (solo vídeo).
  - Rutas autorizadas: `F:\IA en local`, `%USERPROFILE%\Videos`,
    `F:\test de videos\player_video\build\final`, `F:\videos`.
- Para pedir una transcripción, da la ruta absoluta local; no adjuntes audio al
  chat (el modelo no lo escucha).

## Monitor del modelo local

- `F:\IA en local\Estado Qwen4.bat` abre el monitor en consola (estado, tokens,
  tok/s, GPU/VRAM y parámetros de Qwen). No inicia ni detiene el modelo.
- Script: `qwen4-lab\estado_modelo.py`.
