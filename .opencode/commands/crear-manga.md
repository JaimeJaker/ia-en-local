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
5. Genera activos y ejecuta `pipeline/render.py` para crear el borrador.
6. Si `proyecto.json` incluye `musica`, verifica que exista y usa el render con ducking; informa si falta.
7. Resume archivos generados y próximos errores sin iniciar servicios externos ni APIs de pago.

Mantén los comandos locales, con `shell=False` desde Python cuando sea posible. No uses Edge TTS ni servicios de internet para producción.
