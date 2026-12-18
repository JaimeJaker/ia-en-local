# Proyecto local OpenCode + Qwen4

Este proyecto reúne una configuración de OpenCode para usar **Qwen4 en local**, herramientas para probar/medir `llama.cpp` y un servidor MCP que analiza vídeos audiovisualmente con FFmpeg y Whisper. La meta es que la inferencia se ejecute en este equipo y que los archivos multimedia no se envíen a servicios de IA externos.

## Índice

- [Arquitectura](#arquitectura)
- [Estudio de vídeo](#crear-videos-con-manim)
- [Estudio manga](#estudio-manga)
- [Estudio Remotion](#estudio-remotion)
- [Voz TTS](#voz-tts-local)
- [Puertos y entornos locales](#puertos-y-entornos-locales)
- [Verificación global](#verificación-global)

## Guía diaria del usuario

Consulta [FLUJO_USUARIO.md](FLUJO_USUARIO.md) para seguir el flujo recomendado:
planificación con Qwen4, generación de voz, render manga/Manim, revisión
visual y QA final.

## Orquestador local

El script raíz `estudio_local.py` ofrece una entrada común para diagnóstico, manifiestos y control de calidad:

```powershell
python .\estudio_local.py diagnose
python .\estudio_local.py init --type manga --source "F:\proyecto-manga\proyecto.json" --output "F:\proyecto-manga"
python .\estudio_local.py validate "F:\proyecto-manga"
python .\estudio_local.py status "F:\proyecto-manga"
python .\estudio_local.py stage "F:\proyecto-manga" render done --details '{"perfil":"1080p30"}'
python .\estudio_local.py artifact-add "F:\proyecto-manga" final "build\final\video.mp4" --kind video --hash
python .\estudio_local.py qa-project "F:\proyecto-manga" --width 1920 --height 1080 --fps 30
python .\estudio_local.py qa "F:\proyecto-manga\build\final\video.mp4" --width 1920 --height 1080 --fps 30
python .\estudio_local.py ocr "F:\proyecto-manga\hojas\panel_001.png" --language spa

# QA profundo opcional con FFmpeg (pantallas negras, congelamientos, silencios y volumen)
python .\estudio_local.py qa "F:\proyecto-manga\build\final\video.mp4" --width 1920 --height 1080 --fps 30 --deep
python .\estudio_local.py qa-project "F:\proyecto-manga" --width 1920 --height 1080 --fps 30 --deep

# Pipeline reanudable por etapas (crea el manifiesto si no existe)
python .\estudio_local.py run "F:\proyecto-manga" --type manga --source "F:\proyecto-manga" --audio-mode chatterbox --escala 0.5
python .\estudio_local.py run "F:\proyecto-manga" --dry-run
python .\estudio_local.py run "F:\proyecto-manga" --plan "F:\proyecto-manga\plan.local.json" --json

# Estado de puertos/procesos/GPU y guarda de cambio de modelo
python .\estudio_local.py status-runtime
python .\estudio_local.py guard qwen
```

`run` omite los pasos `done` cuyos artefactos siguen vigentes, repite los que
faltan o cambiaron, registra los artefactos declarados en el plan y admite
`--force` (repetir todo) y `--keep-going` (seguir con los pasos independientes
tras un fallo). Sin `--plan` usa los pasos por defecto del tipo de proyecto.
`status-runtime` informa de puertos locales (8080/8082/7860/7861), procesos,
lease de GPU, `nvidia-smi` y una recomendación; `guard qwen|tts|whisper` sale
con código 0 si es seguro arrancar y 2 si otro modelo o reserva lo bloquea.
`guard_model.ps1` es el envoltorio que usan los lanzadores.

Con `--deep` se ejecutan `blackdetect`, `freezedetect`, `silencedetect` y
`ebur128`: las pantallas negras y los congelamientos que superen los umbrales
son hallazgos; los silencios parciales y el volumen fuera de rango se informan
como avisos. Los umbrales se ajustan con `--black-min` (0,5 s por defecto),
`--freeze-min` (3 s) y `--silence-min` (2 s).

Si `init` no recibe `--output`, guarda el manifiesto en la carpeta fuente cuando
`--source` sea un directorio, o en la carpeta padre cuando sea un archivo. El
archivo fuente nunca se usa como destino. Los proyectos pueden guardar
`proyecto.local.json` con esquema `local-media-project/v1`. Los timelines
compartidos usan `local-timeline/v1` y los renders producen
`*_render_report.json` con resolución, FPS, duración, audio y hallazgos.
`status` informa etapas y artefactos ausentes o modificados. `artifact-add`
registra fingerprints de tamaño/fecha y `--hash` calcula SHA-256 cuando se
solicita explícitamente; las rutas relativas se interpretan desde el manifiesto.
`stage` actualiza el estado de una etapa y `qa-project` valida los artefactos
registrados sin ejecutar los pipelines.

`diagnose` presenta procesos como `active`, `inactive` o `unknown`; `unknown`
significa que el proceso no puede identificarse con fiabilidad y no equivale a
un modelo detenido. `VIDEO_FFMPEG` y `VIDEO_FFPROBE` permiten configurar los
ejecutables: si un override existe pero apunta a una ruta inválida, el
diagnóstico lo informa en vez de seleccionar otro binario en silencio.
El OCR busca Tesseract en `PATH` o en la variable `TESSERACT_CMD`; el idioma
solicitado debe estar instalado (por ejemplo, `spa` o `spa+eng`).

Las pruebas aisladas de estas utilidades se ejecutan con:

```powershell
python -B -m unittest -v test_compartido.py
```

## Contenido del proyecto

| Ruta | Función |
|---|---|
| `opencode.jsonc` | Configuración activa de OpenCode V2: modelo predeterminado `local/qwen4` y MCP local `video-vision`. |
| `.opencode/commands/` | Comandos `/watch-video`, `/setup-video-vision`, `/revisar-render`, `/crear-manga`, `/crear-video-remotion`, `/mi-video-remotion`, `/animacion-2d-remotion` y `/sfx-remotion`. |
| `.opencode/skills/video-perception/` | Instrucciones que guían al agente al analizar vídeos. |
| `video-vision/` | Servidor MCP audiovisual, configuración de ejemplo, dependencias de audio y pruebas. |
| `qwen4-lab/` | Arranque de `llama-server`, proxy local, chat/agente de laboratorio, benchmarks y ajuste de rendimiento. |
| `estudio-remotion/` | Proyecto Remotion (React + TypeScript) con Chrome Headless Shell y skills oficiales para crear vídeos desde OpenCode. |
| `sfx-locales/` | Biblioteca local de 69 SFX WAV (CC0 y demos de Remotion) con catálogo y componente para Remotion. |
| `musica-fondo/` | Biblioteca local de 32 pistas MP3 CC0 1.0 curadas por situación, con catálogo y componente. |
| `enlaces-permitidos.txt` | Lista blanca editable de URLs/patrones que Qwen puede abrir con `webfetch`. |
| `configurar_navegacion_qwen.py` | Genera/verifica las reglas de navegación permitida en las tres configuraciones de OpenCode. |
| `opencode.v1.jsonc`, `opencode.v2.jsonc`, `opencode_mode.ps1` | Plantillas y selector entre las configuraciones V1 y V2. |

## Arquitectura

1. **OpenCode V2** usa el modelo `local/qwen4` mediante la configuración del proveedor local.
2. **llama.cpp** sirve Qwen4 localmente. El proxy opcional escucha en `127.0.0.1:8082` y el backend `llama-server` en `127.0.0.1:8080`.
3. **El MCP `video-vision`** recibe rutas locales autorizadas. FFmpeg obtiene metadatos, detecta cortes, extrae y deduplica fotogramas, extrae audio y detecta silencios.
4. **faster-whisper** transcribe voz localmente. OpenCode entrega a Qwen los fotogramas seleccionados y el texto con timestamps en el mismo análisis; Qwen razona sobre esas fuentes, no sobre un MP4 nativo.

El proveedor `local` de OpenCode está definido en la configuración global de usuario y apunta al proxy `http://127.0.0.1:8082/v1`; la configuración de este proyecto selecciona `local/qwen4` y define el MCP. No copies credenciales privadas de la configuración global al README.

El proxy puede iniciar Qwen al recibir la primera petición y apagarlo por inactividad. Que Qwen esté dormido entre usos puede ser normal.

Qwen gestionado por el proxy, Chatterbox en CUDA y Whisper configurado en CUDA
comparten una reserva cooperativa de GPU. El estado se guarda bajo
`%LOCALAPPDATA%\IA-local\resources`; `IA_RESOURCE_STATE_DIR` permite cambiar
esa carpeta cuando los procesos deban compartir otra ubicación. Los backends
Qwen externos, iniciados fuera del proxy, no pueden reservarse ni descargarse
automáticamente. Además, los lanzadores (`Cargar Qwen4.bat`, `run_server.ps1`,
`open_opencode_auto.ps1`, `GeneradorDeVoz.bat`, `iniciar_voz.ps1`) llaman a
`guard_model.ps1` antes de arrancar: si el modelo contrario está `active` o la
reserva GPU pertenece a otro consumidor, bloquean el arranque; un estado
`unknown` solo genera aviso. No se deben ejecutar Qwen y Chatterbox a la vez
(riesgo de consumo alto de CPU y temperatura). Si dos procesos ya lanzados
comparten la reserva, Chatterbox sigue cambiando a CPU y Qwen/Whisper informan
de que la GPU está ocupada.

## Qué puede hacer todo el proyecto

### OpenCode Desktop + Qwen4

Con `local/qwen4` como modelo activo, OpenCode puede:

- Conversar en local y trabajar sobre el proyecto o una carpeta que le indiques.
- Leer, crear o editar archivos; buscar archivos y texto; ejecutar comandos con permisos de OpenCode.
- Usar las herramientas incorporadas de OpenCode, como `glob`, `grep`, shell, búsqueda web, lectura de páginas, subagentes y MCP, siempre sujetas al agente y a los permisos configurados.
- Analizar imágenes cuando el servidor Qwen se inicia con el `mmproj` de visión.
- Usar el MCP `video-vision` para vídeos en las carpetas autorizadas.

La integración OpenCode V2 declara shell como `ask`, así que los comandos que requieran aprobación deben solicitarla. El permiso de `video_configure` también pide confirmación en la configuración activa.

### Herramientas independientes de `qwen4-lab`

Estas utilidades hablan directamente con el endpoint local de `llama-server` (por defecto `127.0.0.1:8080`):

| Programa | Capacidad |
|---|---|
| `chat.py` | Chat de terminal con streaming, historial recortado y parámetros de razonamiento/temperatura; permite adjuntar una imagen con `--image` o `/img` si hay visión activa. No ejecuta herramientas. |
| `agent.py` | Agente experimental con herramientas para listar carpetas, leer/buscar/escribir archivos, ejecutar PowerShell, buscar en web, abrir URLs y consultar el clima. Lectura/búsqueda/web están permitidas por defecto; escritura y shell piden confirmación. |
| `bench.py` | Mide espera inicial, prefill/decode, tokens/s, VRAM y RAM con casos de `prompts.json`; guarda resultados JSON y CSV. |
| `tune.py` | Prueba perfiles y parámetros de caché MoE, reparto CPU, batch/ubatch, hilos y MTP; genera resultados y puede parar/iniciar el servidor durante los ensayos. |
| `toolbench.py` | Prueba el formato y la selección de llamadas a herramientas de Qwen. |
| `vision_test.py` | Prueba visión con una imagen sintética o una imagen local. |
| `preflight.ps1` | Comprueba binarios, archivos GGUF, espacio, GPU/RAM y flags de `llama.cpp`. |

`Llama Chat` es otra interfaz integrada dentro de `llama-server` en `http://127.0.0.1:8080`. Sin `-WebTools` sirve para conversar; con `-WebTools` permite herramientas que ejecutan comandos en este PC y debe usarse con cautela.

**Atención a la privacidad:** `agent.py` y las herramientas web de OpenCode pueden hacer solicitudes externas si se les pide buscar o abrir páginas. Eso es independiente del análisis de vídeo: el MCP procesa los medios localmente y no los sube a esos servicios.

### Vídeos y audio

El servidor MCP ofrece estas herramientas:

- `video_info`: duración, resolución, FPS, códecs, tamaño y presencia de audio.
- `video_analyze`: panorama del vídeo, cortes de escena, fotogramas fechados y, con audio activado, transcripción y silencios sincronizados.
- `video_transcribe`: segmentos de voz con timestamps, idioma detectado y silencios FFmpeg; sirve para vídeos y para audios sueltos (WAV, MP3, M4A, AAC, FLAC, OGG, OPUS, WMA, AIFF).
- `video_detail`: muestreo visual más denso de un intervalo de hasta 5 minutos.
- `video_frame`: fotograma puntual.
- `video_setup`: comprueba FFmpeg, FFprobe, Whisper, modelo local, Pillow y endpoints locales.
- `video_configure`: carpetas autorizadas y opciones de vídeo/audio.

Whisper reconoce voz en español e inglés mediante detección automática. Se ejecuta en CPU/int8 por defecto, procesa audio en bloques de 300 segundos y no comparte GPU simultáneamente con Qwen. En esta máquina está activo `audio_enabled=true` con el modelo local `faster-whisper-base`.

## Crear videos con Manim

Además de analizar vídeo, el proyecto incluye un toolkit para **producir** videos
infográficos animados con Manim, sincronizados con una narración grabada.

| Ruta | Función |
|---|---|
| `estudio-video/plantilla/` | Proyecto base: escena, transcripción, render y permisos |
| `estudio-video/herramientas/` | Crear proyecto, extraer fotogramas, verificar MP4 y alineación |
| `estudio-video/generador/` | `historia.json` → `escena.py` con bloques probados |
| `estudio-video/ejemplos/parte4/` | Video completo de referencia (Parte 4) |
| `~/.config/opencode/skills/video-manim/` | Skill global con el flujo completo |
| `~/.config/opencode/commands/crear-video.md` | Comando `/crear-video` |

Flujo resumido:

1. Se graba la voz (`guion.wav`).
2. `transcribir.py` recorta y transcribe con faster-whisper local.
3. El agente escribe `historia.json` con los tiempos reales.
4. `generar.py` produce `escena.py`; Manim la renderiza con el entorno de
   `..\videos\.pytools`.
5. Se revisa un borrador 480p con fotogramas y se renderiza el final 1080p30.

Requisitos: el mismo equipo y entorno de `videos\` (Python 3.13 + Manim 0.22 +
ffmpeg portable). No descarga modelos ni usa APIs externas. La revisión visual
requiere visión activa en Qwen; los perfiles `work` y `long` la desactivan.

Detalles y solución de problemas: [estudio-video/README.md](estudio-video/README.md)
y `~/.config/opencode/skills/video-manim/references/problemas.md`.

## Estudio manga

[estudio-manga](estudio-manga/) convierte hojas de contacto y guiones en una
versión animada con paneles Ken Burns, narración local y subtítulos. El flujo
principal es:

1. `herramientas/nuevo_proyecto.py`
2. `herramientas/cortar.py`
3. `herramientas/paneles.py`
4. `herramientas/guion_lotes.py`
5. `herramientas/fusionar_guion.py`
6. `herramientas/audio.py --modo chatterbox`
7. `pipeline/assets.py`
8. `pipeline/render.py`

Consulta [estudio-manga/README.md](estudio-manga/README.md).

## Estudio Remotion

[estudio-remotion](estudio-remotion/) es un proyecto [Remotion](https://www.remotion.dev/)
4.0.550 (React 19 + TypeScript) para crear vídeos motion graphics con código
desde Qwen4/OpenCode. Incluye su propio Chrome Headless Shell en
`node_modules/.remotion/` (no requiere Chrome del sistema) y las 14 skills
oficiales de Remotion en `.agents/skills/`. El render es totalmente local:

```powershell
cd "F:\IA en local\estudio-remotion"
cmd /c "npm run dev"                                # Remotion Studio
cmd /c "npx remotion render Prueba out/prueba.mp4"  # render local
```

En este equipo hay que usar `cmd /c` porque PowerShell bloquea `npm.ps1`/`npx.ps1`.
Composiciones registradas: `Prueba`, `Historia` (consume los bloques de
`historia.json` de estudio-video) y `Timeline` (subtítulos + audio de
`local-timeline/v1` de estudio-manga).

El puente `estudio-remotion/puente.py` hace todo el flujo local: normaliza el
JSON a props, copia audio/fotos a `public/jobs/<job>/` sin tocar originales,
renderiza con `npx.cmd` (`shell=False`), pasa el QA de `compartido.qa` y
registra `props`, `video`, `render_report` y las etapas `render`/`qa` en
`proyecto.local.json`:

```powershell
$puente = "F:\IA en local\estudio-remotion\puente.py"

# Borrador 960x540 de una historia de estudio-video (con manifiesto)
python $puente render --historia "F:\proyecto\historia.json" `
    --salida "F:\proyecto\out\borrador.mp4" --escala 0.5 `
    --manifiesto "F:\proyecto\proyecto.local.json"

# Final 1920x1080
python $puente render --historia "F:\proyecto\historia.json" `
    --salida "F:\proyecto\out\final.mp4" `
    --manifiesto "F:\proyecto\proyecto.local.json"

# Timeline de manga (subtítulos + narración)
python $puente render --timeline "F:\manga\build\timeline.json" `
    --salida "F:\manga\out\subtitulos.mp4" --escala 0.5 `
    --manifiesto "F:\manga\proyecto.local.json"
```

El comando `/crear-video-remotion` de OpenCode automatiza este flujo. Los
comandos `/mi-video-remotion` y `/animacion-2d-remotion` **no cargan Chatterbox**
y trabajan en dos sesiones para no tener Qwen y Chatterbox a la vez en CPU/GPU:
1. Con Qwen activo pides «prepara el guion»; deja `guion_chatterbox.json` y
   `.txt` (por escena/bloque) sin programar ni renderizar.
2. Cierras Qwen/OpenCode, generas los audios con Generador de Voz y cierras la
   app de voz.
3. Vuelves a Qwen con la ruta de los WAV; el comando continúa con el resto.
Comprobado con la composición `Prueba`, con una historia corta y con un
timeline (960×540, 30 fps, H.264/AAC): render local, QA y `qa-project`
aprobados. Pruebas unitarias: `python -B -m unittest -v
"F:\IA en local\estudio-remotion\test_puente.py"`. Detalles en
[estudio-remotion/README.md](estudio-remotion/README.md).

### Efectos de sonido local (SFX)

[sfx-locales](sfx-locales/) es una biblioteca local de **69 efectos WAV**
(48 kHz, 16 bits, mono) con `catalogo.json` (duración, uso, `volumen_sugerido`,
categoría, origen y licencia):

- **11 sintéticos CC0** (`click`, `beep`, `pop`, `whoosh`, `whoosh_corto`,
  `riser`, `impacto`, `sub_drop`, `notificacion`, `glitch`, `tecleo`) generados
  con Python estándar por `generar_sfx.py` (determinista; conserva los demás).
- **50 de packs Kenney CC0** (interfaz, impactos, objetos, pasos, ciencia
  ficción y jingles) vía `kapishdima/soundcn`.
- **8 demos de `remotion.media`** (`remotion_*.wav`: whoosh, whip, page-turn,
  switch, mouse-click, shutters, ding), documentados como sin licencia explícita.

Incluye `integracion/SfxTrack.tsx` y un cue sheet de ejemplo. Volúmenes
recomendados: 0,20–0,35; baja a 0,12–0,18 si coincide con voz. Detalles en
[sfx-locales/README.md](sfx-locales/README.md).

### Música de fondo local (CC0)

[musica-fondo](musica-fondo/) reúne **32 pistas MP3 CC0 1.0** curadas por
situación (`estudio`, `explicativo`, `ciencia`, `relajado`, `lluvia`,
`ambiente`, `nostalgia`, `dramatico`, `epico`, `divertido`, `arcade`, `cierre`,
`noche`, `zen`, `intro`, `jingle`) en `pistas/`, con `catalogo.json`
(`situaciones`, `autor`, `licencia`, `duracion_s`, `energia`,
`volumen_con_voz` y `volumen_sin_voz`) e `integracion/MusicaFondo.tsx` (fundido
de entrada/salida y bucle). Fuentes: `btahir/open-lofi`, `OlegTestov/clipwright-music`
(FreePD/Lyria) y `uncle-sheepsky/duru-ai-cc0-bgm`. Volúmenes orientativos:
0,12–0,14 con voz y 0,20–0,22 sin voz. Detalles en
[musica-fondo/README.md](musica-fondo/README.md).

### SFX y música en `Historia`/`Timeline` y animaciones 2D

`historia.json` y `timeline.json` admiten las claves opcionales `sfx` y
`musica`; `estudio-remotion/puente.py` resuelve los nombres contra las dos
bibliotecas locales, copia los archivos a `public/jobs/<job>/` y los monta:

```json
{
  "sfx": [
    { "en": 0.2, "archivo": "whoosh.wav" },
    { "en": 2.4, "archivo": "ui_confirm_001.wav", "volumen": 0.22 }
  ],
  "musica": { "situacion": "explicativo", "entrada": 0.5, "salida": 0.75, "bucle": true }
}
```

- `archivo` en `sfx`: nombre de `sfx-locales/wav/`, ruta relativa al JSON o
  ruta absoluta; `en` en segundos o `frame`.
- `musica`: `archivo` de `musica-fondo/pistas/` o `situacion` (primera pista del
  catálogo con esa etiqueta); si se omite `volumen`, usa el recomendado según
  haya narración o no.
- El QA exige pista de audio si hay narración, `sfx` o `musica`; `--sin-audio`
  solo quita la narración.
- Los comandos `/sfx-remotion`, `/mi-video-remotion`, `/crear-video-remotion` y
  `/animacion-2d-remotion` ya conocen ambas bibliotecas: en animaciones 2D a
  medida se copian los WAV/MP3 a `public/videos/<slug>/sfx|musica/` y se montan
  con `<Sequence>` + `<Audio>` o con `SfxTrack.tsx`/`MusicaFondo.tsx`.

### Navegación permitida de Qwen (lista blanca)

`enlaces-permitidos.txt` es editable: una URL o patrón por línea (`*` =
cualquier texto). Por defecto solo permite `https://www.remotion.dev/*` y
`https://remotion.dev/*`. Tras editarla:

```powershell
python "F:\IA en local\configurar_navegacion_qwen.py"
python "F:\IA en local\configurar_navegacion_qwen.py" --verificar
```

El script escribe el bloque `// INICIO reglas_navegacion_qwen` en la config
global `C:\Users\JaimeJaker\.config\opencode\opencode.jsonc`, en
`F:\IA en local\opencode.jsonc` y en `opencode.v2.jsonc`: `websearch` siempre
`deny`, `webfetch` `deny` por defecto y `allow` solo para cada enlace de la
lista, y `edit` `deny` sobre la lista, el script y las tres configs para que
Qwen no pueda levantar el bloqueo. Para permitir una web concreta añade su URL
exacta o `https://dominio/ruta/*`; evita dominios amplios.

## Voz TTS local

[voz-tts](voz-tts/) ofrece una interfaz Gradio local para síntesis y clonación
con Chatterbox LatAm. También incluye `batch_tts.py` para producir `L01.wav`,
`L02.wav`, y el manifiesto `lote_resultado.json` sin interfaz web.

Ejemplo offline desde manga:

```powershell
C:\llm\envs\voz-tts\Scripts\python.exe -B voz-tts\batch_tts.py `
  --guion ruta\guion.json `
  --salida-dir ruta\voz `
  --perfil Neutral
```

## Puertos y entornos locales

| Servicio | Dirección | Entorno |
|---|---|---|
| `llama-server.exe` | `127.0.0.1:8080` | C++ / binario local |
| Proxy OpenCode | `127.0.0.1:8082` | Python del sistema o entorno configurado |
| Voz Gradio normal | `127.0.0.1:7860` | `C:\llm\envs\voz-tts` (Python 3.11.9) |
| Voz Gradio vista previa | `127.0.0.1:7861` | `C:\llm\envs\voz-tts` (Python 3.11.9) |
| MCP video-vision | servidor local MCP | `C:\Users\JaimeJaker\AppData\Local\opencode-video-vision\venv` (Python 3.13) |
| Manim | ejecución local | `paths.local.json` → `venv_manim` (`...\videos\.pytools\venv`) |

## Qué no hace / limitaciones

### Modelo, herramientas y recursos

- El proyecto **no entrena ni ajusta pesos** de Qwen; sirve un modelo GGUF ya descargado y ofrece scripts de evaluación/configuración.
- Qwen4 usa el quant `IQ2_XS` para caber en el hardware disponible. Ahorrar memoria implica un compromiso de precisión; puede cometer errores, inventar detalles o fallar llamadas de herramientas complejas.
- El modelo local por sí solo no tiene datos web en vivo. Las búsquedas y consultas externas requieren herramientas separadas de OpenCode, `agent.py` o Llama Chat con `-WebTools`; esas funciones sí pueden enviar consultas a internet.
- `agent.py` y `-WebTools` son interfaces experimentales con acceso a herramientas. No uses `--allow all`, `--auto` o “Bypass permissions” sin entender que escrituras/comandos podrían ejecutarse en el equipo.
- `tune.py` arranca y detiene configuraciones de servidor para medirlas y puede ocupar la GPU; no lo ejecutes mientras uses Qwen para trabajo normal.
- OpenCode Desktop V2 y la CLI V1 tienen configuraciones distintas. La configuración activa es V2; alternarlas reemplaza `opencode.jsonc` después de crear una copia de seguridad.

### Vídeo y audio

- **No adjunta ni envía el MP4 directamente a Qwen.** OpenCode no incorpora el contenido de vídeo/audio al modelo como un medio nativo; el MCP entrega imágenes fechadas y texto de transcripción.
- **No examina cada fotograma ni todos los cortes.** El límite actual es 8 imágenes por análisis, 640 px, presupuesto heurístico de 8.000 tokens. Detectar un corte no significa que se envíe una imagen de cada corte ni que el análisis continúe automáticamente en grupos posteriores.
- Los eventos rápidos entre muestras pueden pasar inadvertidos. La detección de escenas y la deduplicación son heurísticas, no seguimiento continuo de movimiento.
- `video_detail` es visual y admite hasta 5 minutos por llamada; con `include_audio=true` recorta con FFmpeg únicamente ese tramo `[start, end]` antes de transcribirlo con faster-whisper.
- La asociación visual es deliberadamente conservadora: una imagen solo se asocia a una frase si su timestamp cae dentro del segmento y fuera de un silencio detectado. Si no hay imagen en ese tramo, se informa; no se inventa una correspondencia.
- Whisper no identifica hablantes (diarización) ni clasifica música, lluvia, explosiones, pasos, animales u otros sonidos. FFmpeg detecta silencios; eso no equivale a detectar ausencia de todo sonido.
- El OCR no es independiente: Qwen puede leer texto que resulte visible en un fotograma, por ejemplo subtítulos incrustados, pero no se garantiza que lea texto pequeño. Si junto al vídeo existe un `.srt`, `.vtt` o `.ass` homónimo, `video-vision` lo lee como fuente textual externa.
- La pista de audio de Qwen/llama.cpp no se usa (`modalities.audio=false`); la voz la transcribe Whisper.
- La transcripción real se probó con un fragmento de 30 segundos y las pruebas automáticas usan Whisper simulado. No se ha medido la calidad de reconocimiento ni el tiempo/memoria de una transcripción completa de 7 minutos.
- Límites actuales de entrada: 30 minutos y 2 GiB por vídeo. Las imágenes aumentan el contexto y la latencia; la estimación de tokens es orientativa, no el conteo real de Qwen.

Para ampliar la cobertura visual, configura `max_frames` y `token_budget`; el servidor admite hasta 48 fotogramas si el presupuesto lo permite. Por ejemplo, 24 imágenes a 640 px requieren aproximadamente 19.200 tokens según la heurística actual. Más imágenes consumen más contexto y tardan más.

## Hardware y ajustes actuales

- Equipo objetivo: **32 GB de RAM y NVIDIA RTX 2060 de 6 GB**.
- Qwen4: `Qwen4-35B-A3B-UD-IQ2_XS`, con archivos GGUF bajo `C:\llm\models\qwen4\UD-IQ2_XS\` y `mmproj` de visión bajo `C:\llm\models\qwen4\mmproj\`.
- `llama-server.exe`: `C:\llm\llama.cpp\b13146\llama-server.exe`. El quant `IQ2_XS` reduce memoria y permite el modelo local en este hardware, pero puede afectar la precisión frente a un quant mayor.
- OpenCode apunta a `local/qwen4`. El MCP está definido en `opencode.jsonc` y utiliza el entorno aislado `C:\Users\JaimeJaker\AppData\Local\opencode-video-vision\venv\Scripts\python.exe` (Python 3.13).
- faster-whisper `base` se encuentra en `C:\Users\JaimeJaker\.cache\opencode-video-vision\models\faster-whisper-base`; usa CPU/int8 y 4 hilos para reservar la GPU para Qwen.
- Dependencias de audio fijadas en `video-vision/requirements-audio.txt`. PyAV 17.1.0 está fijado porque PyAV 19.1.0 es incompatible con el argumento `metadata_errors` que usa faster-whisper 1.2.1.
- FFmpeg/FFprobe se configuran mediante `VIDEO_FFMPEG` y `VIDEO_FFPROBE` en el MCP.
- Carpetas actualmente autorizadas para vídeos: `F:\IA en local`, `C:\Users\JaimeJaker\Videos`, `F:\test de videos\player_video\build\final` y `F:\videos`. La autorización cubre esas carpetas y sus subcarpetas; **no** autoriza toda la unidad `F:`.

La configuración privada del servidor de vídeo está en `%USERPROFILE%\.config\opencode-video-vision\config.json`; los datos de Whisper/caché están en `%USERPROFILE%\.cache\opencode-video-vision\`. El ejemplo portable está en `video-vision/config.example.json`.

## Cómo ejecutar

### Requisitos

- Windows, OpenCode Desktop V2 para la configuración activa actual, Python 3.13 para el MCP, FFmpeg/FFprobe y los archivos locales de Qwen4/llama.cpp.
- El proveedor `local` de OpenCode debe apuntar al proxy local configurado. No copies credenciales privadas a este README.
- El análisis de audio requiere el entorno virtual y el modelo faster-whisper local descritos arriba. No se descargan modelos durante una llamada MCP.

### Inicio recomendado: escritorio y Qwen bajo demanda

Desde PowerShell, en la raíz del proyecto:

```powershell
cd "F:\IA en local"
.\qwen4-lab\open_opencode_auto.ps1
```

El lanzador inicia el proxy local y OpenCode Desktop. La primera petición a `local/qwen4` carga el modelo; después de 300 segundos sin actividad puede apagarse para liberar recursos. El lanzador permanece activo hasta cerrar OpenCode. Si ya hay otro proxy escuchando en el puerto 8082, no abras una segunda instancia.

### Inicio manual de llama.cpp

Para levantar `llama-server` directamente (por defecto 128k de contexto y visión si encuentra el `mmproj`):

```powershell
cd "F:\IA en local"
.\qwen4-lab\preflight.ps1
.\qwen4-lab\run_server.ps1
```

Este comando ocupa la consola mientras corre el backend en `127.0.0.1:8080`; se usa principalmente para pruebas directas y benchmarks. OpenCode Desktop normalmente entra por el proxy `127.0.0.1:8082`; para el uso diario, utiliza el lanzador automático anterior, que crea ese proxy y puede conectarlo a un backend ya iniciado. Para perfiles medidos, `run_server.ps1 -Profile fast|work|long`; `work` y `long` desactivan visión por recursos. No lances dos servidores en el mismo puerto.

### Chat, agente, visión y evaluación desde terminal

Los siguientes scripts se conectan **directamente a `127.0.0.1:8080`**. Necesitan que `llama-server` esté corriendo en ese puerto; no inician el proxy de OpenCode por sí mismos.

```powershell
cd "F:\IA en local"
python .\qwen4-lab\chat.py
python .\qwen4-lab\chat.py --image "C:\ruta\captura.png"
python .\qwen4-lab\agent.py --root "F:\proyectos\miapp"
python .\qwen4-lab\agent.py --root "F:\proyectos\miapp" --task "Resume los archivos principales"
python .\qwen4-lab\vision_test.py --image "C:\ruta\captura.png"
python .\qwen4-lab\toolbench.py
python .\qwen4-lab\bench.py --runs 3 --cases chat_es,codigo
```

- `chat.py` es chat de texto/imagen en streaming, sin function calling.
- `agent.py` da a Qwen herramientas de lectura, búsqueda, escritura, shell y web. Limita la raíz con `--root`; deja escritura y shell con confirmación. Consulta `qwen4-lab/README.md` antes de cambiar permisos.
- `vision_test.py` valida el `mmproj` con una imagen sintética o una imagen local.
- `toolbench.py` comprueba si el modelo produce llamadas de herramientas con nombres y argumentos válidos.
- `bench.py` espera al backend, ejecuta prompts de prueba y registra velocidad/uso de recursos en `qwen4-lab/results/`.
- `tune.py` prueba parámetros del servidor. Primero simula el plan con `python .\qwen4-lab\tune.py --suite cache --dry-run`; una ejecución real puede arrancar/parar el backend y ocupar la GPU.
- Llama Chat está integrado en `http://127.0.0.1:8080`. `run_server.ps1 -WebTools` le da herramientas que ejecutan comandos en el equipo; déjalas desactivadas salvo que necesites esa función y supervises sus permisos.

Los logs del backend/proxy están en `qwen4-lab/logs/`; resultados de benchmark y tuning, en `qwen4-lab/results/`. Sus opciones completas están en [qwen4-lab/README.md](qwen4-lab/README.md).

### Análisis de vídeo en OpenCode

Abre el proyecto `F:\IA en local` con OpenCode Desktop V2 y usa:

```text
/setup-video-vision
/watch-video "F:\videos\mi_video.mp4"
```

O escribe una petición natural con una ruta explícita autorizada, por ejemplo: `Resume cronológicamente este vídeo: F:\videos\mi_video.mp4`.

Para preguntas sobre un intervalo, especifica el tiempo. `video_detail` admite `include_audio=true` para transcribir únicamente ese intervalo `[start, end]` y lee subtítulos homónimos `.srt`/`.vtt`/`.ass` si existen.

### Aumentar fotogramas por análisis

El límite de configuración actual es 8. Para subirlo (hasta 48) y dejar contexto para 24 imágenes a 640 px:

```text
video_configure max_frames=24 token_budget=20000
```

Después solicita `video_analyze` con `max_frames=24`, `token_budget=20000` y la resolución deseada. OpenCode no prosigue automáticamente con el siguiente grupo; para inspección progresiva se hacen llamadas adicionales o intervalos con `video_detail`.

### Cambiar entre OpenCode V1 y V2

La configuración activa es V2. El `opencode` que aparece primero en algunos PATH puede ser CLI V1 y no admite las reglas V2 del `opencode.jsonc`. El selector disponible es:

```powershell
.\opencode_mode.ps1        # consultar modo
.\opencode_mode.ps1 v2     # app Desktop V2
.\opencode_mode.ps1 v1     # CLI V1
```

Solo cambia de modo si realmente vas a usar ese cliente; el script guarda una copia de seguridad antes de reemplazar la configuración. Las plantillas `opencode.v1.jsonc`/`opencode.v2.jsonc` son bases y pueden no incluir las personalizaciones más recientes del MCP audiovisual; después de alternar, comprueba el contenido restaurado de `opencode.jsonc` y vuelve a incorporar la sección `mcp.servers.video-vision` si falta. El MCP de vídeo está configurado para la app V2, no para el CLI V1.

## Verificación y pruebas

Para ejecutar toda la suite offline global:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\check_all.ps1
```

`check_all.ps1` incluye también el lint de Python (`ruff`), las pruebas del
puente de Remotion y `npm run lint`/TypeScript de `estudio-remotion`. Si `ruff`
no está instalado, instálalo con `python -m pip install -r requirements-dev.txt`;
sin él, `check_all.ps1` avisa y omite solo ese paso.

Las rutas configurables viven en `paths.local.json`; `paths.example.json` usa
valores vacíos para no imponer rutas de otra máquina. Copia la plantilla,
configura los binarios y entornos locales, y opcionalmente establece
`IA_LOCAL_ROOT` para localizar el repositorio desde proyectos copiados.
Los lanzadores leen la configuración central; las herramientas Manim también
aceptan `IA_MANIM_VENV` y `IA_MANIM_TOOLS_ROOT`.

```powershell
cd "F:\IA en local"
python -m unittest discover -s video-vision\tests -v
```

Las pruebas unitarias y de integración sintética se ejecutan localmente con
`check_all.ps1` y en Windows CI para las suites portables. Los smoke tests que
requieren GPU, Qwen, Tesseract o modelos pesados se mantienen manuales y están
documentados en cada componente. Las pruebas automatizadas no sustituyen la
revisión visual ni miden la calidad de una transcripción completa.

Para medir Qwen con llama.cpp, primero deja el servidor corriendo y consulta los comandos de `qwen4-lab/README.md` (por ejemplo, `python qwen4-lab/bench.py`).

## Privacidad y seguridad

- Vídeos, audio extraído, transcripción e inferencia permanecen locales; el MCP usa rutas autorizadas y ejecuta procesos sin shell.
- Los paquetes y el modelo Whisper se descargaron una vez para instalarlos localmente; el procesamiento de medios no llama a Hugging Face ni a APIs remotas.
- El proxy y el backend de Qwen están ligados a `127.0.0.1`.
- `video_configure` puede ampliar permisos de ruta; autoriza solo las carpetas concretas que realmente necesites.
- Los clips de prueba temporales se eliminan al terminar la validación. La caché normal del MCP permanece bajo el directorio de caché local hasta su expiración.

## Documentación específica

- [MCP de vídeo](video-vision/README.md)
- [Pruebas del MCP](video-vision/TESTS.md)
- [Laboratorio Qwen4, perfiles y benchmarks](qwen4-lab/README.md)
- [Estudio Remotion](estudio-remotion/README.md)
