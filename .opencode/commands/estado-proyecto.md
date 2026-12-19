---
description: Diagnóstico local y estado de un proyecto multimedia
argument-hint: "[ruta del proyecto o manifiesto]"
---

Informa del estado local y del proyecto indicado: $ARGUMENTS.

Carga la skill `estudio-local-qa`. Usa solo comandos locales de lectura y no
inicies ni detengas modelos.

Pasos:
1. Ejecuta `python "F:\IA en local\estudio_local.py" diagnose` y
   `status-runtime`. Si el usuario pasó una ruta de proyecto o manifiesto,
   comprueba que existe y ejecuta `validate` y `status` (y `qa-project` si
   conoces resolución/FPS esperados; si no, indícalo y pregúntalos).
2. Resume en español, en una lista breve:
   - FFmpeg/FFprobe, Tesseract, GPU/VRAM y disco;
   - puertos 8080/8082/7860/7861, procesos activos y recomendación de
     `status-runtime`;
   - etapas y artefactos del proyecto ausentes o desactualizados (si lo hay);
   - siguiente paso sugerido, respetando que Qwen y Chatterbox no se ejecutan
     a la vez.
3. No modifiques archivos, no borres artefactos, no lances renders ni arranques
   modelos. Si detectas un bloqueo de la guarda, explica el motivo y espera
   instrucciones del usuario.
