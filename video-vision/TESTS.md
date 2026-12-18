# Informe de pruebas — 12 de diciembre de 2026

## Resultado funcional

- **67 pruebas unitarias e integración sintética:** todas pasan en la validación actual (`python -m unittest discover -s video-vision\tests -v`), incluidas extracción por lote y caché de intervalos, Whisper simulado, sincronización por intervalo, exclusión explícita de fotogramas durante silencios, protección del modelo Whisper frente a la limpieza de caché, caché truncada, subtítulos laterales e incrustados, selección de pista de audio, URL de backend configurable sin asumir puerto, aviso CUDA solo con Qwen cargado, cancelación del proceso FFmpeg, límite de salida en streaming, robustez del protocolo MCP, exportación SRT/VTT a caché, OCR local simulado con Tesseract y continuación por grupos de fotogramas con token.
- FFmpeg/FFprobe instalados desde `Gyan.FFmpeg.Shared` 9.1; ambas rutas y versiones se verificaron con `video_setup`. El paquete está licenciado GPL-3.0; solo se instala localmente, no se redistribuye con esta herramienta.
- **MCP real en OpenCode V2.5.1:** `opencode-cli.exe mcp list` mostró `video-vision connected`.
- Se ejecutó `/watch-video` desde `opencode run --model local/qwen4`. OpenCode llamó a `video-vision_video_info` y `video-vision_video_analyze`. `video_analyze` devolvió al mensaje un bloque MCP `image/jpeg` base64 con timestamp; Qwen leyó correctamente el texto sintético **“VIDEO VISION TEST”** a **00:00:02.500**. No se envió el archivo a ningún proveedor externo.
- Tiempo medido para la llamada a `video_analyze` en ese clip: **2,465 s** (desde el inicio hasta la respuesta de la herramienta, conforme al log CLI). La imagen fue una muestra porque el clip era estático; la respuesta no inventó actividad entre muestras.

## Casos sintéticos cubiertos

| Caso | Construcción | Comprobación |
|---|---|---|
| 10 s | `testsrc2`, 320×240, 10 FPS, MP4 sin audio | `video_info`, `video_analyze`, límites y JPEG válido |
| 30 s, varias escenas | tres segmentos de alto contraste con cortes a 10 s/20 s | FFmpeg devuelve cortes ordenados y dentro del intervalo |
| 3 min | plano estático a 2 FPS | análisis completo, límite de imágenes y presupuesto sin cargar el clip en RAM |
| Movimiento rápido | `testsrc2`, 30 FPS, 4 s | `video_detail` con mayor FPS produce más de una muestra y respeta el tope |
| Texto de pantalla | captura sintética negra con "ERROR 500" dibujado | extracción del fotograma/JPEG; `video_ocr` usa Tesseract local si está instalado (pruebas unitarias con OCR simulado) |
| Sin audio | plano azul sin pista de audio | metadatos `has_audio=false`, extracción visual normal |
| OpenCode → Qwen | 10 s, 640×360, pantalla “VIDEO VISION TEST” | MCP llamado desde OpenCode y lectura correcta de la imagen por Qwen |

Los vídeos generados por las pruebas automáticas se crean en un directorio temporal y se limpian al finalizar. Los dos MP4 manuales usados para el smoke test también se borran al cerrar esta validación.

## Medidas de recursos/contexto

- Después de la llamada visual, `llama-server.exe` informaba **Working Set 15.751.688.192 bytes (~14,67 GiB)** y memoria privada **10.085.224.448 bytes (~9,39 GiB)**. Es una lectura del proceso Qwen ya cargado (pesos mapeados incluidos), no un pico aislado atribuible al MCP.
- `nvidia-smi` informó **5.763/6.144 MiB** de memoria GPU total y 7 % de utilización en la observación posterior a la petición. Es el uso total del dispositivo, no una medición exclusiva del extractor; la extracción FFmpeg se ejecuta en CPU.
- OpenCode reportó en el conjunto de pasos del smoke test **7.200 tokens de entrada y 1.760 de salida**. Incluye prompt, carga de skill, llamadas/herramientas, imagen y respuesta final; no es una medición aislada del contenido visual. El contador de caché del proveedor fue reportado por separado y no se suma aquí.
- La configuración MCP impone un presupuesto **heurístico** de tokens visuales a partir del tamaño de imagen y limita fotogramas. No se presenta la estimación como consumo exacto del tokenizer.
- No se midió memoria pico exclusiva de FFmpeg/MCP. No se fuerza carga adicional del modelo ni se atribuye el uso de VRAM del escritorio al extractor.

## Comparación de entrada nativa

El servidor cargado anunció `vision=true`, `video=true`, `audio=false` en `/props`, y su plantilla incluye partes de contenido `video` y `video_url`. Se probó un MP4 sintético local red→azul (8.755 bytes) directamente en `127.0.0.1:8080/v1/chat/completions` con dos formatos:

1. `video_url` con URI `data:video/mp4;base64,...`
2. `input_video` con base64 sin prefijo

Ambos devolvieron HTTP 400: `Failed to load image or audio file`; por tanto, no hubo inferencia nativa demostrable en esta ejecución. `ffmpeg`/`ffprobe` sí funcionan desde el MCP, pero el `PATH` heredado por el proceso llama-server activo no incluye la carpeta WinGet instalada recientemente; es una posible causa no confirmada. No se reinició ni modificó el servidor del usuario para forzar otra prueba.

La variante comprobada de extremo a extremo es B: FFmpeg extrae fotogramas con marcas de tiempo, OpenCode recibe bloques de imagen MCP y Qwen responde sobre ellos. No es entrada nativa de vídeo. OpenCode tampoco anuncia `video` en las capacidades configuradas del modelo y sus docs de adjuntos no listan vídeo como tipo visible.

## Pendiente / límites

- No se probaron grabaciones reales con contenido sensible; solo vídeos sintéticos locales.
- No se midió VRAM pico durante una pasada aislada ni inferencia por vídeo nativo exitosa.
- Se instaló faster-whisper 1.2.1 + CTranslate2 4.9.3 en un venv CPython 3.13, con `Systran/faster-whisper-base` local (145.217.532 bytes), CPU/int8 y 4 hilos. PyAV se fijó en 17.1.0: PyAV 19.1.0 ya no acepta el argumento `metadata_errors` que usa faster-whisper 1.2.1. Una prueba real de 30 s reconoció español, devolvió segmentos fechados y silencios; además, `video_analyze(include_audio=true)` produjo el contexto sincronizado con un fotograma. Esto es un smoke test, no una evaluación de WER ni de memoria de la transcripción del vídeo completo. El clasificador de sonidos no verbales sigue sin implementarse; solo se detectan silencios con FFmpeg.
- La prueba nativa fallida y la falta de una prueba positiva con llama-server deben considerarse limitaciones abiertas, no una capacidad lista para OpenCode.
