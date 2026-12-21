---
description: Orquesta el flujo local de guion y render de estudio-manga
argument-hint: "ruta/proyecto [opcional: desde-hasta]"
---

Orquesta el proyecto de manga indicado: $ARGUMENTS.

Carga primero la skill `estudio-manga` y sigue su pipeline. Si el proyecto
incluye `sfx` o `musica`, consulta también la skill `audio-local`; para la voz,
la skill `voz-tts-local` (el audio lo genera el usuario con Qwen cerrado).

Flujo:
1. Identifica una carpeta de proyecto explícita que contenga `proyecto.json`. No elijas carpetas por exploración recursiva.
2. Confirma que existen `paneles.json`, `hojas/` y `build/paneles_meta.json` cuando corresponda.
3. Ejecuta primero `herramientas/guion_lotes.py`; el modelo debe devolver IDs existentes y JSON válido.
4. Fusiona el guion con `herramientas/fusionar_guion.py` y deja listos los WAV de `voz/` (el usuario los genera con Chatterbox y Qwen cerrado).
5. Ejecuta `herramientas/audio.py` para construir/regenerar `narracion.wav`, `timeline.json` y subtítulos: recorta silencios y aplica de-esser por defecto (`limpiar_voz`, `filtro_voz`); si quitas la intro pon `"titulo_dur": 0` antes de regenerar y ajusta los `en` de `sfx` a los nuevos `inicio`.
6. Genera activos con `pipeline/assets.py`: recorta márgenes, encuadra en `contain` (imagen completa con fondo desenfocado), ignora paneles de solo texto/blanco sustituyéndolos por el vecino útil y parte los paneles altos en subtrozos para que no se vean diminutos.
7. Añade a `proyecto.json` música de fondo y SFX locales antes de renderizar: ejecuta `herramientas/audio_ambiente.py --proyecto <ruta> --escribir` (o edítalos a mano según la skill `estudio-manga`); no renderices solo con voz si faltan. Después ejecuta `pipeline/render.py --escala 0.5` para el borrador y `pipeline/render.py --hasta 60` si quieres una vista previa de los primeros 60 s (1080p, sin tocar `build/timeline.json`; sale `<slug>_60s.mp4`).
8. Los paneles con 2–4 imágenes se montan como collage simultáneo con tarjetas y entrada escalonada; los movimientos de cámara son variados y deterministas. Tras el render del borrador o la vista previa, ejecuta `estudio_local.py qa "<vídeo>" --width <w> --height <h> --fps <fps> --deep --revision-visual` y revisa fotogramas clave de paneles partidos/collages y los tramos sospechosos; si `proyecto.json` incluye `musica`, verifica que exista y suene en todo el vídeo (sin silencios > 1 s entre escenas). Solo entonces lanza el render final 1080p y su QA.
9. Resume archivos generados (ruta, duración, QA, SFX/música y paneles filtrados/partidos) sin iniciar servicios externos ni APIs de pago.

Mantén los comandos locales, con `shell=False` desde Python cuando sea posible. No uses Edge TTS ni servicios de internet para producción.
