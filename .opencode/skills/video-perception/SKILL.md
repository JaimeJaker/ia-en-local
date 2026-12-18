---
name: video-perception
description: Use when the user supplies a local video path, asks to watch, summarize, inspect, search, or compare video moments, or asks about on-screen events in a recording.
---

# Análisis audiovisual local de vídeo

Usa estas instrucciones solo para el proyecto OpenCode configurado con el servidor MCP `video-vision`.

## Herramientas

- `video_info`: metadatos, duración, resolución/FPS, códecs y presencia de audio.
- `video_transcribe`: segmentos de voz con marcas de tiempo y silencios, mediante faster-whisper local; con `export=srt|vtt|both` guarda subtítulos en la caché local.
- `video_analyze`: panorama por escenas y muestras fechadas; con audio activado, sincroniza narración con imágenes estrictamente dentro de su intervalo. Si la respuesta se divide en grupos de fotogramas, repite la llamada con el `continuation` indicado hasta agotar los grupos.
- `video_detail`: vuelve a muestrear un intervalo de hasta cinco minutos; útil para movimiento rápido, escenas específicas y texto en pantalla. También admite grupos y `continuation`.
- `video_frame`: obtiene el fotograma de un instante.
- `video_ocr`: OCR local opcional con Tesseract sobre una imagen o un fotograma; úsalo para texto en pantalla cuando esté configurado y no como sustituto de mirar la imagen.
- `video_setup`: comprueba FFmpeg, FFprobe, Tesseract, el endpoint local y la caché sin arrancar el modelo.
- `video_configure`: configura rutas autorizadas, FPS, resolución, límite de imágenes, duración, caché, OCR local y rutas de los binarios.

## Flujo y elección de herramienta

1. Exige una ruta local inequívoca proporcionada por el usuario o ya presente en su mensaje. No busques vídeos de manera recursiva ni elijas rutas por conjetura.
2. Invoca `video_info` antes de analizar. Si hay un error de acceso, explica que las rutas están limitadas y pide autorización de la carpeta concreta con `video_configure`; nunca autorices `C:\`, `F:\` o una carpeta amplia sin pedirlo.
3. Pregunta general, resumen o cronología → `video_analyze`, con FPS bajo, el tope de imágenes y `include_audio=true` si `video_info` indica pista de audio. Requiere un modelo faster-whisper local; si no está listo, informa explícitamente que falta configuración y ofrece `video_setup`, no presentes el resumen como audiovisual. La llamada devuelve imágenes y transcripción sincronizadas juntas.
4. Rango explícito, búsqueda visual localizada o movimiento veloz → `video_detail` con el rango mínimo que cubre la pregunta. Aumenta FPS de forma localizada, no en todo el vídeo.
5. Instante único → `video_frame`.
6. Si un resumen extenso deja dudas sobre una escena, solicita un detalle progresivo en esa zona. No vuelvas a analizar todo el clip sin necesidad.
7. Examina las imágenes que retornan las herramientas: son el contenido visual presentado a Qwen mediante la entrada de imagen existente. Ordena la respuesta por timestamp, separa observación de inferencia y cita los intervalos.

## Límites epistemológicos

El servidor entrega imágenes extraídas por FFmpeg y timestamps al modelo local. **No** envía el vídeo completo como medio nativo ni representa eventos que ocurran entre muestras. La transcripción de faster-whisper y los fotogramas se sincronizan mediante timestamps: solo informa una correspondencia visual directa cuando un fotograma cae dentro del intervalo de la frase; si no, indica que no hay fotograma muestreado en ese tramo. Silencio detectado no significa ausencia de música o ambiente. Whisper no identifica hablantes ni clasifica música/efectos; la diarización y los eventos de audio no verbales se informan como no disponibles. El OCR local con Tesseract (`video_ocr`) es opcional y puede contener errores; el OCR visual incidental de Qwen puede ayudar, pero texto pequeño requiere mayor resolución.

No envíes contenido/rutas a Gemini, OpenAI, Anthropic, Groq, yt-dlp u otro servicio externo. No inicies ni cambies `llama-server`; solo usa el modelo ya seleccionado en OpenCode.
