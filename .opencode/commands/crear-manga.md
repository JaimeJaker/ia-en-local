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
4. Fusiona el guion con `herramientas/fusionar_guion.py`, genera audio local con `herramientas/audio.py --modo chatterbox` y construye el timeline.
5. Genera activos con `pipeline/assets.py` (recorta márgenes y encuadra en `contain`: imagen completa con fondo desenfocado) y ejecuta `herramientas/audio.py` para regenerar timeline y narración sin silencios extremos.
6. Añade a `proyecto.json` música de fondo y SFX locales antes de renderizar: ejecuta `herramientas/audio_ambiente.py --proyecto <ruta> --escribir` (o edítalos a mano según la skill `estudio-manga`); no renderices solo con voz si faltan. Después ejecuta `pipeline/render.py --escala 0.5` para el borrador.
7. Tras el render del borrador, ejecuta `estudio_local.py qa "<borrador>" --deep` y revisa los tramos sospechosos; si `proyecto.json` incluye `musica`, verifica que exista y suene en todo el vídeo (sin silencios > 1 s entre escenas). Solo entonces lanza el render final 1080p y su QA.
8. Resume archivos generados y próximos errores sin iniciar servicios externos ni APIs de pago.

Mantén los comandos locales, con `shell=False` desde Python cuando sea posible. No uses Edge TTS ni servicios de internet para producción.
