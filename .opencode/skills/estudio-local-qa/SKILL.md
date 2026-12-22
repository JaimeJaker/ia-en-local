---
name: estudio-local-qa
description: Usar cuando el usuario pida diagnosticar el entorno local, validar o consultar un manifiesto de proyecto, ejecutar QA de un vídeo/render, revisar tramos sospechosos o comprobar puertos, procesos y guardas con estudio_local.py.
---

# Orquestador local, QA y estado del entorno

Herramienta: `F:\IA en local\estudio_local.py` (Python del sistema, sin cargar
modelos). Referencias: `README.md` (sección «Orquestador local») y
`FLUJO_USUARIO.md`. Para revisar contenido visual usa además la skill
`video-perception` y el MCP `video-vision`.

## Reglas R1–R16 del proyecto (resumen aplicable al QA)

Texto completo en `AGENTS.md` y `F:\IA en local\Planes\plan.md`.

- **R1 · Ámbito de escritura.** Solo se escribe en la carpeta del proyecto activo
  que indique el usuario; el resto de `F:\IA en local` es solo lectura.
- **R2 · Prohibido «Parte N»** en títulos, subtítulos, narración y nombres de
  archivo (`<serie>_cap01.mp4`): se usa «Capítulo N» / «Capítulo N+1».
- **R4 · `plan.md` en la raíz del proyecto** (creado antes de cualquier otro
  archivo y actualizado).
- **R5 · Ejemplos solo lectura.** No ejecutar `qa --revision-visual` ni
  `revision-visual` sobre vídeos de ejemplo: escriben informes y hojas de
  contacto junto al vídeo revisado. El QA solo se ejecuta sobre el proyecto
  activo.
- **R12 · Música por escenas y SFX anclados** (revisar que no hay silencios
  > 1 s y que la música cubre todo el vídeo).
- **R14 · Todo local.**
- **R15 · Puertas de calidad.** Borrador 540p → QA profundo (`--deep
  --revision-visual`) aprobado → final 1080p → QA final → resumen.
- **R16 · No borrar originales.**
- **Regla 2.1 · Editar un vídeo existente del usuario.** El proyecto activo es
  la carpeta que indique el usuario; solo se edita ahí (con
  `editar_proyecto.py`/`aplicar_edicion.py`, nunca a mano) y se re-ejecuta el QA
  sobre el vídeo resultante (borrador 540p → QA → final 1080p → QA final). Los
  demás vídeos siguen siendo solo lectura. Si se pide editar un ejemplo, pedir
  antes permiso explícito.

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
- Antes del final comprueba también el nombre del MP4 y los campos
  `serie`, `titulo`, `subtitulo`, `siguiente` y nombre de salida: no deben
  contener «Parte N», «parte1» ni variantes. Usa
  `python estudio-manga\herramientas\verificar_mp4.py --proyecto "<P>" "<mp4>"`.
- Revisa criterios R9/R12: 1 panel por línea como norma, máximo 3 solo en
  acción/reacción simultánea, cero collages de más de 3, cero paneles de solo texto,
  música por escenas sin huecos, SFX separados ≥10 s y audibles sin tapar voz.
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
