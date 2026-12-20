---
name: estudio-local-qa
description: Usar cuando el usuario pida diagnosticar el entorno local, validar o consultar un manifiesto de proyecto, ejecutar QA de un vídeo/render, revisar tramos sospechosos o comprobar puertos, procesos y guardas con estudio_local.py.
---

# Orquestador local, QA y estado del entorno

Herramienta: `F:\IA en local\estudio_local.py` (Python del sistema, sin cargar
modelos). Referencias: `README.md` (sección «Orquestador local») y
`FLUJO_USUARIO.md`. Para revisar contenido visual usa además la skill
`video-perception` y el MCP `video-vision`.

## Comandos principales

```powershell
python "F:\IA en local\estudio_local.py" diagnose
python "F:\IA en local\estudio_local.py" status-runtime
python "F:\IA en local\estudio_local.py" guard qwen|tts|whisper   # 0 seguro, 2 bloqueado
python "F:\IA en local\estudio_local.py" validate "<manifiesto.json>"
python "F:\IA en local\estudio_local.py" status "<manifiesto.json>"
python "F:\IA en local\estudio_local.py" init --type manga|video|voice|analysis --source "<origen>" --output "<destino>"
python "F:\IA en local\estudio_local.py" stage "<manifiesto>" <etapa> <estado> --details "<json>"
python "F:\IA en local\estudio_local.py" artifact-add "<manifiesto>" <nombre> "<ruta>" --kind video --hash
python "F:\IA en local\estudio_local.py" qa "<video.mp4>" --width <w> --height <h> --fps <fps> [--deep] [--revision-visual] [--sin-mcp] [--no-audio]
python "F:\IA en local\estudio_local.py" revision-visual "<video.mp4>" [--salida "<revision.json>"] [--sin-mcp] [--sin-cortes] [--max-tramos N]
python "F:\IA en local\estudio_local.py" qa-project "<manifiesto o carpeta>" [--width <w> --height <h> --fps <fps>]
python "F:\IA en local\estudio_local.py" ocr "<imagen>" --language spa
python "F:\IA en local\estudio_local.py" run "<manifiesto o carpeta>" --type manga --source "<origen>" [--dry-run] [--plan plan.json] [--force] [--keep-going] [--json]
```

## Cómo interpretar

- `diagnose`: FFmpeg/FFprobe, GPU, procesos, disco y Tesseract. Un proceso
  `unknown` no equivale a modelo detenido. `VIDEO_FFMPEG`/`VIDEO_FFPROBE`
  permiten override; si la ruta override no existe, lo informa.
- `status-runtime`: puertos locales 8080/8082/7860/7861, procesos, lease de
  GPU y recomendación. Úsalo antes de proponer arrancar Qwen o Chatterbox.
- `qa`: compara resolución, FPS, duración y pista de audio con los valores
  esperados. Pasa `--width/--height/--fps` reales del proyecto; si no se
  conocen, pregúntalos y no los inventes. Usa `--no-audio` **solo** si el vídeo
  es mudo; si hay narración, música o SFX la pista de audio es obligatoria.
- `--deep`: añade `blackdetect`, `freezedetect`, `silencedetect` y `ebur128`
  (umbrales por defecto: negros 0,5 s, congelamientos 3 s, silencios 2 s;
  ajustables con `--black-min`, `--freeze-min`, `--silence-min`). Pantallas
  negras y congelamientos son hallazgos; silencios parciales y volumen fuera de
  rango se informan como avisos.
- `--revision-visual`: revisa automáticamente solo los tramos sospechosos (no
  el vídeo completo) con `video_detail` del MCP o FFmpeg si se pasa `--sin-mcp`.
  Como máximo 5 minutos por consulta; los tramos se fusionan, recortan y
  dividen. Guarda informe JSON y hojas de contacto; un fallo de revisión se
  avisa sin ocultar los hallazgos del QA.
- `qa-project`: valida artefactos registrados sin ejecutar pipelines.
- `run`: pipeline reanudable por etapas; omite pasos `done` con artefactos
  vigentes. **Puede renderizar o invocar audio**: confirma con el usuario antes
  de lanzarlo, empieza con `--dry-run` si hay dudas y nunca lo uses para
  arrancar Chatterbox con Qwen activo.
- `ocr`: Tesseract local opcional; el idioma debe estar instalado (`spa`,
  `spa+eng`...). Puede contener errores; no sustituye a mirar la imagen.

## MCP `estudio-local`

Si la configuración lo tiene activado, usa directamente estas tools MCP de
solo lectura sin pasar por `shell`:

- `estudio-local_diagnose`: `diagnose` (FFmpeg/FFprobe, GPU, procesos, disco y
  Tesseract). No admite argumentos.
- `estudio-local_validate`: `{"path": "<manifiesto o carpeta>"}`. Valida
  `proyecto.local.json` y devuelve el manifiesto.
- `estudio-local_status`: `{"path": "<manifiesto o carpeta>"}`. Devuelve `ok`,
  etapas y vigencia de artefactos. Un artefacto ausente/cambiado o una etapa
  fallida no es error de la tool: `ok: false`.
- `estudio-local_qa`: `{"path": "<video.mp4>"}` y opcionalmente `width`,
  `height`, `fps`, `no_audio`, `deep`, `black_min`, `freeze_min`,
  `silence_min`, `revision_visual`, `sin_mcp`. Un QA con hallazgos devuelve
  `passed: false`, no `isError`. Con `revision_visual=true` guarda informe y
  hojas de contacto como `--revision-visual`.
- `estudio-local_ocr`: `{"path": "<imagen>"}` y `language` opcional (`spa`).
  Admite PNG/JPG/JPEG/BMP/TIF/TIFF/WEBP; no vídeos (para vídeo usa el MCP
  `video-vision`).

No existen tools MCP para `run`, `init`, `stage`, `artifact-add` ni
`qa-project` completos: esas operaciones escriben o renderizan y siguen por CLI
con confirmación. El bloque de configuración y el lanzador están en
`estudio-local-mcp/README.md`.

## Reglas

- No uses servicios externos ni envíes medios fuera del equipo.
- No analices vídeos completos «de ejemplo»: solo puntos concretos y, como
  máximo, los primeros 5 minutos cuando aplique.
- No borres ni sobrescribas informes, manifiestos ni artefactos del usuario.
- `diagnose`, `status-runtime`, `validate`, `status` y `guard` son de solo
  lectura: no inician ni detienen modelos.
- Al informar, separa claramente errores (fallo de QA) de avisos y cita el
  archivo de informe generado.
