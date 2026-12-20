---
description: Analiza audio y vídeo local con el MCP y Qwen
argument-hint: "ruta del vídeo [pregunta]"
---

Analiza el vídeo local indicado en estos argumentos: $ARGUMENTS.

Carga primero la skill `video-perception` y usa exclusivamente el MCP local
`video-vision` y el modelo actualmente seleccionado en OpenCode. No uses
servicios externos, otras interfaces, ni comandos de shell para procesar el
archivo.

Procedimiento:
1. Identifica una ruta de vídeo explícita. Si falta o hay ambigüedad, pregunta al usuario; no rastrees directorios.
2. Invoca `video_info` con la ruta. Si la ruta está fuera de los directorios autorizados, informa y solicita autorizar la carpeta mediante `video_configure`.
3. Para un resumen general o cronológico, invoca `video_analyze` con la configuración conservadora y `include_audio=true` si el vídeo tiene audio; si falta el modelo local, indícalo y solicita configurar Whisper. Para transcripción literal, usa `video_transcribe` (con `export=srt|vtt|both` si el usuario quiere subtítulos). Para un intervalo, usa `video_detail`; para un instante, `video_frame`. Si `video_analyze` o `video_detail` devuelven un token `continuation`, repite la llamada con ese token hasta agotar los grupos antes de resumir.
4. Combina el texto de Whisper y fotogramas únicamente según sus tiempos. Informa en español y cronológicamente; separa observación visual de narración y no atribuyas a una frase fotogramas fuera de su intervalo. No inventes sonidos no verbales ni eventos entre muestras; la diarización y los eventos de audio no están disponibles.
5. Si el usuario pide movimientos rápidos o lectura de pantalla, refina solo el intervalo correspondiente con más FPS y/o resolución, manteniendo el límite de imágenes. Para texto en pantalla puedes usar `video_ocr` (Tesseract local opcional) sobre una imagen o un fotograma, sin sustituir la observación visual. Explica si una acción puede haber ocurrido entre fotogramas.

Este flujo combina extracción de fotogramas FFmpeg, transcripción local faster-whisper y razonamiento de Qwen sobre texto e imágenes en OpenCode. No es entrada nativa de vídeo. Whisper no clasifica música/efectos ni identifica hablantes; los silencios son detecciones acústicas de FFmpeg.
