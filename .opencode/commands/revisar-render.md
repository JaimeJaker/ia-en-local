---
description: Revisa un borrador MP4 con vídeo y audio locales
argument-hint: "ruta/borrador.mp4 [guion.json o historia.json]"
---

Revisa el render indicado en estos argumentos: $ARGUMENTS.

Carga las skills `video-perception` (MCP `video-vision`) y `estudio-local-qa`
(orquestador y QA) antes de empezar.

Flujo obligatorio:
1. Toma la primera ruta `.mp4` o vídeo local explícita. Si falta, pregunta al usuario; no busques vídeos recursivamente.
2. Si se proporciona un guion, historia o timeline, usa ese texto solo para comparar contenido esperado y marcas temporales.
3. Invoca `video_info` y confirma duración, resolución, FPS y pista de audio.
4. Invoca `video_analyze` con `include_audio=true`, audio local y muestreo conservador. Verifica:
   - texto y tarjetas dentro del encuadre;
   - ausencia de pantallas negras inesperadas;
   - ausencia de congelamientos largos;
   - concordancia temporal entre Whisper y los paneles/bloques esperados.
5. Revisa los cortes y intervalos de transición devueltos por `video_analyze`. Usa `video_detail` en intervalos clave, máximo 5 minutos por llamada, para confirmar bordes, títulos y movimientos rápidos.
6. Devuelve una lista breve en español con: aprobado / aprobado con observaciones / rechazado; hallazgos por intervalo; y acciones concretas antes del render final 1080p.

No uses internet ni otros servicios externos. No envíes rutas, imágenes o audio fuera del equipo. Usa solo el MCP local `video-vision`. No presentes una muestra visual como representación continua de eventos que ocurrieron entre fotogramas.
