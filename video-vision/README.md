# Video Vision local para OpenCode

Servidor MCP local de análisis **audiovisual** de vídeos para OpenCode en Windows. FFmpeg extrae fotogramas y audio; opcionalmente `faster-whisper` transcribe voz con un modelo local. OpenCode entrega fotogramas a tu modelo configurado (`local/qwen4`) y recibe los segmentos de voz/silencio con marcas temporales en el mismo contexto. No se envía contenido a servicios externos ni se modifica llama.cpp, Qwen u otra interfaz web.

## Resultado de la auditoría solicitada

### Adjuntos de OpenCode

La documentación de adjuntos consultada enumera texto UTF-8, carpetas, PNG/JPEG/GIF/WebP y PDF como tipos visibles al modelo, y excluye explícitamente vídeo. Que el selector acepte un archivo, o que un cliente etiquete un MP4, no demuestra que sus bytes se incluyan en la petición. El modelo global de este equipo anuncia `input: ["text", "image"]`, no `video`; el proveedor OpenAI-compatible tampoco gana compatibilidad de vídeo por admitir imágenes. Por eso no se usó el adjunto MP4 ni se cambió esa declaración.

Una extensión/plugin puede leer rutas locales en algunas rutas del cliente, pero la auditoría no encontró una ruta de adjunto de vídeo que sea fiable para la versión y configuración existentes. MCP evita depender de ello: recibe una ruta explícita del usuario/agente y devuelve imágenes MCP con marcas de tiempo al modelo.

### Qwen4 y llama.cpp: dos conceptos distintos

- **Entrada de vídeo del servidor:** el binario existente `C:\llm\llama.cpp\b13146\llama-server.exe` informa versión `1.1.1-dev`, build `13146`, commit `ade310008`; su `--help` contiene `--video-fps`, `--video-timestamp-interval` y `--video-ffmpeg-dir`. Con el servidor cargado, `/props` informó `modalities.vision=true`, `modalities.video=true`, `modalities.audio=false`; la plantilla Qwen4 incluye bloques `video`/`video_url`. La implementación upstream `mtmd` convierte entrada de vídeo en fotogramas temporales mediante FFmpeg, no en un tensor 3D de vídeo independiente.
- **Prueba nativa local:** envié un MP4 sintético de 8.755 bytes a `127.0.0.1:8080/v1/chat/completions` tanto como `video_url`/data URI como `input_video`/base64. Ambas variantes devolvieron HTTP 400 `Failed to load image or audio file`; por tanto, el soporte anunciado por `/props` no fue validado de extremo a extremo en este proceso. FFmpeg está instalado, pero el proceso llama-server activo no hereda la ruta WinGet recién añadida a PATH; podría explicar el fallo, aunque no se confirmó ni se modificó/reinició el servidor para probarlo.
- **Ruta implementada aquí:** FFmpeg detecta cortes, extrae fotogramas y trozos de audio; faster-whisper local opcional genera transcripciones fechadas; el MCP devuelve texto sincronizado e imágenes → OpenCode → Qwen4 por el endpoint OpenAI-compatible existente. Esto no es entrada nativa de vídeo. Conserva el soporte de imágenes ya declarado y no modifica el proveedor, la configuración global o el servidor.

Decisión: aunque el binario anuncia vídeo, OpenCode no declara `video` en las capacidades del modelo y su documentación de adjuntos no promete incluir el medio. La ruta nativa falló en la prueba local. Se conserva el flujo MCP de imágenes como camino seguro y probado; no se afirma comprensión nativa de vídeo en la experiencia OpenCode. `video_setup` comprueba el estado del servidor sin arrancarlo ni cargar el modelo.

### Referencias estudiadas y decisiones

- [`Adrian-Mandel/opencode-video-vision`](https://github.com/Adrian-Mandel/opencode-video-vision): patrón MCP stdio, herramientas diferenciadas, comandos `/watch-video` y `/setup-video-vision`, skill que adapta FPS/intervalos/resolución a la pregunta, y marcos/imágenes como bloques MCP. Licencia MIT. Su implementación actual usa dependencias Node/MCP SDK y permite backends de audio externos; aquí se conserva la experiencia útil, sin URLs ni servicios de audio/nube.
- [`gandzekas/llm-video-mcp`](https://github.com/gandzekas/llm-video-mcp): selección dentro de un presupuesto fijo de imágenes, cambios de escena, timeline, caché por hash y reconsulta incremental. Licencia MIT. Se aplican el límite estricto de fotogramas y caché; Whisper se integra localmente, sin descarga de URL, `yt-dlp`, NumPy ni servicios externos.
- [`LaloHao/video-context`](https://github.com/LaloHao/video-context): imágenes clave deduplicadas, marcas de tiempo, OCR/transcripción opcionales, MCP para organizar contexto. Licencia MIT. La extracción temporal se adopta; el OCR local con Tesseract es opcional (`video_ocr`) y el audio local es opcional.
- Documentación oficial: [MCP servers](https://opencode.ai/docs/mcp-servers/), [tools](https://opencode.ai/docs/tools/), [attachments](https://opencode.ai/docs/attachments/), [commands](https://opencode.ai/docs/commands/) y [skills](https://opencode.ai/docs/skills/).

El código de este directorio es una implementación propia; no se copiaron archivos de esos proyectos. El servidor usa Python estándar y el protocolo MCP stdio, sin SDK/runtime adicional. Pillow se usa opcionalmente para hash perceptual; si falta, el flujo visual sigue funcionando, pero se omite esa deduplicación. FFmpeg se instala por separado; en este equipo se instaló `Gyan.FFmpeg.Shared` 9.1, GPL-3.0, localmente y sin redistribuirlo.

## Herramientas MCP

- `video_info(path)`: duración, dimensiones, FPS, contenedor, códecs, tamaño y presencia de pista de audio.
- `video_transcribe(path, export?)`: transcripción local por segmentos con marcas temporales, idioma detectado y silencios FFmpeg. Acepta vídeos y también audios sueltos (WAV, MP3, M4A, AAC, FLAC, OGG, OPUS, WMA, AIFF). Requiere `faster-whisper` y modelo local; si no están disponibles, devuelve los subtítulos laterales o incrustados cuando existan. `export` (`srt`, `vtt` o `both`) escribe subtítulos normalizados en `caché/exports/` sin tocar los archivos del usuario. No hace diarización ni clasificación de sonidos no verbales: ambos campos se informan como no disponibles.
- `video_analyze(path, fps?, resolution?, max_frames?, token_budget?, include_audio?, group_size?, continuation?)`: detecta cortes, elimina imágenes casi duplicadas y devuelve imágenes fechadas. Con `include_audio=true` (o `audio_enabled=true`) añade las transcripciones y solo relaciona las imágenes cuyo instante cae dentro del intervalo hablado correspondiente. Añade subtítulos laterales o incrustados si existen. Con `auto_continue_analysis` activo (por defecto), los resultados se entregan en grupos de hasta 8 fotogramas con un token `continuation` para pedir el siguiente grupo sin recalcular la caché; `group_size` permite fijar otro tamaño.
- `video_detail(path, start, end, fps?, resolution?, max_frames?, token_budget?, group_size?, continuation?)`: muestreo más denso de hasta cinco minutos; útil para movimiento rápido/intervalos concretos. Cachea escenas y fotogramas por intervalo y parámetros y comparte el mismo fraccionamiento por grupos y `continuation`.
- `video_frame(path, time, resolution?)`: una imagen fija en un instante.
- `video_ocr(path, time?, language?, resolution?)`: OCR local opcional con Tesseract sobre una imagen autorizada o un fotograma de vídeo. Usa `compartido/ocr.py`, `TESSERACT_CMD` o `tesseract.exe` en `PATH`, y devuelve el texto con aviso de posibles errores; si Tesseract no está instalado, falla sin contactar servicios externos. También se puede OCR-ear una pista bitmap extrayendo fotogramas con `video_detail`/`video_frame`.
- `video_configure(...)`: límites, cadencia, resolución, FFmpeg/FFprobe, modelo Whisper local, dispositivo, chunks, pista de audio (`audio_stream_index`), OCR (`ocr_language`, `auto_continue_analysis`), endpoints (`llama_server_url` y `llama_backend_url`) y directorios autorizados persistentes.
- `video_setup()`: comprueba ejecutables, endpoints loopback, Pillow, Tesseract y disponibilidad de faster-whisper/modelo local; no carga inferencia ni manda imágenes de prueba. Sin `llama_backend_url`, consulta `/props` en el URL del proxy y no deduce un puerto de backend; configura el endpoint loopback directo si el proxy no lo expone. Devuelve `ready`, `ready_offline` (herramientas listas y proxy apagado, normal si se arranca bajo demanda) o `needs_setup`.

Por defecto se limita cada análisis general a 8 imágenes, 640 px de ancho, 0.2 FPS objetivo, presupuesto visual aproximado de 8.000 tokens, 30 min y 2 GiB. El presupuesto usa una heurística conservadora, no el conteo real de Qwen. La configuración de ejemplo mantiene el audio apagado; en esta instalación está activado con un modelo base local. Los chunks se procesan uno por uno (300 s, CPU/int8) y se borran al terminar; Qwen recibe el resultado después, sin ejecutar ambos modelos pesados simultáneamente. Los fotogramas que caen en silencios FFmpeg se marcan y no se asignan a una frase. Las muestras múltiples se extraen en un solo pase FFmpeg; `video_detail` cachea escenas y fotogramas por hash SHA-256, intervalo y parámetros, y la caché vence a los 14 días. La limpieza nunca borra el modelo de Whisper. Se añaden como fuente textual local los subtítulos laterales (`clip.srt`, `clip.vtt`, `clip.ass` o variantes como `clip.es.srt`) y, si no existen, la primera pista de subtítulos de texto incrustada en el contenedor (SRT/ASS/MOV_TEXT/WebVTT); las pistas bitmap (PGS/DVD) requieren OCR y se omiten. Formatos de vídeo admitidos: MP4, MOV, M4V, MKV, WebM, AVI, MPEG, WMV, FLV, TS/M2TS, 3GP, OGV, VOB, MXF, ASF y F4V. Además, `video_transcribe` admite audios sueltos WAV, MP3, M4A, AAC, FLAC, OGG, OPUS, WMA y AIFF con las mismas rutas autorizadas y el mismo motor Whisper.

Las herramientas pesadas se ejecutan en un hilo de trabajo y se serializan entre sí para no competir por CPU/disco ni pisar la caché. El servidor atiende `notifications/cancelled`, termina el proceso FFmpeg activo y comprueba la cancelación entre segmentos/chunks de Whisper; faster-whisper no ofrece interrupción a mitad de una inferencia individual. Emite `notifications/progress` si la petición incluye `_meta.progressToken`, con avisos periódicos (heartbeat cada 5 s) durante FFmpeg, Whisper, Tesseract y el avance por bloques de audio. La transcripción expone `diarization` y `audio_events` con `available=false`: no se finge diarización de hablantes ni detección de música/golpes/ambiente, solo silencios FFmpeg y voz transcrita. El OCR local con Tesseract es opcional y el servidor no lo descarga ni instala.

## Instalación Windows

1. Instala FFmpeg/FFprobe localmente y verifica ambos:

   ```powershell
   winget install --id Gyan.FFmpeg.Shared --exact --scope user
   ffmpeg -version
   ffprobe -version
   ```

   Si Windows no los encuentra, configura sus rutas absolutas con `video_configure`. Para transcripción, prepara un modelo local; el servidor no lo descarga automáticamente.

2. Para transcripción, instala las dependencias fijadas en `video-vision/requirements-audio.txt` dentro de **el mismo Python que ejecuta el MCP**. Las dependencias base/opcionales del análisis visual (Pillow, solo para deduplicar fotogramas parecidos) están en `video-vision/requirements.txt`. Este equipo usa un entorno aislado CPython 3.13 porque las ruedas binarias de CTranslate2/PyAV no estaban disponibles para su Python 3.15. Coloca un modelo faster-whisper local (empieza por `base`; `small` requiere más recursos). El servidor no descarga modelos ni llama servicios de inferencia remotos. En la RTX 2060 de 6 GB, Whisper usa CPU/int8 para dejar la GPU al Qwen:

   ```text
   video_configure whisper_model_path="C:\\Users\\<usuario>\\.cache\\opencode-video-vision\\models\\faster-whisper-base" whisper_device="cpu" whisper_compute_type="int8" whisper_cpu_threads=4 audio_chunk_seconds=300 audio_enabled=true
   ```

   Para usar CUDA, instala una build compatible de CTranslate2 y configura `whisper_device="cuda"`. `video_setup` solo advierte de competencia de VRAM cuando detecta un Qwen cargado, sin cargar inferencia para comprobarlo.

   OCR opcional: para usar `video_ocr`, instala Tesseract localmente y comprueba los idiomas con `tesseract --list-langs`; si no está en `PATH`, define `TESSERACT_CMD` con la ruta del ejecutable. Configura el idioma por defecto con `video_configure ocr_language="spa"` (o `spa+eng`). `video_setup` informa de su disponibilidad sin ejecutar OCR ni descargar nada.

3. El MCP está declarado en el `opencode.jsonc` de este proyecto (no global). Abre OpenCode en `F:\IA en local`, reinicia/conecta MCP si ya estaba abierto y ejecuta:

   ```text
   /setup-video-vision
   ```

   El servidor usa la ruta absoluta de Python de esta instalación. Si cambias de Python, edita el campo `command` del bloque `mcp.servers.video-vision`.

4. Autoriza directorios de vídeo exactos. La configuración de ejemplo permite `F:\IA en local`, `C:\Users\<usuario>\Videos`, `F:\test de videos\player_video\build\final` y `F:\videos`; no autoriza unidades completas. Para agregar otra carpeta existente, usa `video_configure authorized_roots=[...]` conservando las raíces actuales.

   ```text
   video_configure authorized_roots=["C:\\Videos", "C:\\Users\\<usuario>\\Videos"]
   ```

   O desde OpenCode: pide al agente que invoque `video_configure` con esas carpetas. Solo se aceptan rutas existentes; se resuelven enlaces simbólicos antes de comprobar que el archivo permanezca dentro de una raíz autorizada.

5. Prueba:

   ```text
   /watch-video "C:\Videos\prueba.mp4" Resume cronológicamente lo que sea visible.
   ```

   El servidor local `llama-server` no necesita exponer capacidades `video`: OpenCode manda las imágenes como imágenes. Para que Qwen pueda describirlas, el servidor debe estar iniciado con el `mmproj` de Qwen4; el análisis MCP no inicia/carga el modelo por sí solo.

### Uso conversacional

```text
Analiza este vídeo: C:\Videos\prueba.mp4
Resume este vídeo cronológicamente: C:\Videos\demo.mov
¿Qué sucede entre 01:20 y 01:35? C:\Videos\clip.mp4
¿Qué ocurre exactamente en el segundo 45? C:\Videos\clip.mp4
Analiza detalladamente los movimientos entre 00:10 y 00:14: C:\Videos\deporte.mp4
```

La skill indica al agente que use `video_info` primero, `video_analyze` para resumen, `video_detail` para intervalos/movimiento y `video_frame` para un instante. Si no se proporciona una ruta explícita, el agente debe pedirla, no buscar ni procesar archivos arbitrarios.

## Seguridad y privacidad

- El servidor corre local por stdio; no abre puerto HTTP propio. Sus únicas peticiones HTTP son verificaciones a `127.0.0.1` configuradas.
- El vídeo solo se lee desde raíces autorizadas; valida extensión, archivo regular, tamaño y duración. OpenCode pide aprobación antes de que `video_configure` cambie rutas/permisos.
- Los procesos se invocan como listas de argumentos con `shell=False`; no hay interpolación de parámetros en una shell.
- FFmpeg extrae imágenes y audio localmente. Los WAV temporales por bloques y los fotogramas temporales de OCR se borran al terminar; la transcripción, los fotogramas de análisis y los subtítulos exportados se guardan en la caché local (`exports/`). El OCR solo se ejecuta si se invoca `video_ocr` y usa Tesseract local opcional.
- La limpieza de caché (`video_setup`) solo borra entradas de vídeo caducadas y protege el modelo de Whisper (`models/` y `whisper_model_path`), que el servidor nunca vuelve a descargar.
- Se detectan subtítulos laterales (`clip.srt`, `clip.vtt`, `clip.ass` y variantes con idioma como `clip.es.srt`) y pistas de subtítulos de texto incrustadas, que se convierten a SRT en memoria; las pistas bitmap (PGS/DVD) no se extraen como subtítulo y requieren OCR sobre fotogramas (`video_ocr`). La exportación de subtítulos escribe solo dentro de `caché/exports/`.
- `video_configure` limita endpoints de llama.cpp a localhost y la caché solo se limpia dentro de su propio directorio.
- No se cambia el config global de OpenCode ni el proveedor `local/qwen4`; el config del proyecto se guarda previamente como `opencode.jsonc.pre-video-vision.bak`.

## Pruebas y estado

Ejecuta pruebas unitarias con:

```powershell
python -m unittest discover -s video-vision\tests -v
```

Las pruebas sintéticas FFmpeg, el smoke test de MCP desde OpenCode y la prueba local de Qwen están documentados en `TESTS.md`. Una respuesta de `video_setup` con servidor desconectado no prueba inferencia ni VRAM; las mediciones de tokens/VRAM se informan con su alcance y límites.

## Limitaciones

- El agente razona sobre imágenes aisladas muestreadas y timestamps: acciones rápidas entre fotogramas pueden no aparecer. Incrementa `fps` en `video_detail` para acotar un segmento; aumentar la densidad sube tokens y latencia.
- La detección de escenas usa el filtro `scene` de FFmpeg. Es una heurística, no semántica; puede no detectar cortes suaves o marcar flashes.
- Las imágenes son devueltas como bloques MCP al modelo. El número de imágenes se limita para contener el uso de contexto, pero el tokenizer visual del proveedor puede consumir cantidades distintas.
- La transcripción requiere instalar `faster-whisper` y configurar un directorio de modelo local; las pruebas automatizadas usan un Whisper simulado, y TESTS.md recoge además un smoke test real de 30 s. No hay diarización ni clasificador local de música/lluvia/efectos: FFmpeg solo detecta silencios. Texto pequeño requiere mayor resolución.
- Los adjuntos nativos de vídeo/OpenCode y la entrada de vídeo Qwen4 no forman parte del camino implementado.

## Desinstalar / revertir

1. Quita únicamente el bloque `mcp.servers.video-vision` de `F:\IA en local\opencode.jsonc` (el backup previo está en `opencode.jsonc.pre-video-vision.bak`).
2. Elimina `.opencode\commands\watch-video.md`, `.opencode\commands\setup-video-vision.md`, `.opencode\skills\video-perception\SKILL.md` y esta carpeta `video-vision` si ya no la necesitas.
3. Opcionalmente elimina `%USERPROFILE%\.config\opencode-video-vision` y `%USERPROFILE%\.cache\opencode-video-vision`; contienen solo configuración/caché de esta herramienta. No borres el backup hasta verificar el archivo restaurado.
4. Desinstala FFmpeg mediante `winget uninstall --id Gyan.FFmpeg.Shared` solo si ya no lo usa otro programa.

No se modifica el config global, el proxy Qwen ni el binario llama.cpp.
