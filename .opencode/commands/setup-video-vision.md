---
description: Comprueba y configura el análisis audiovisual local de vídeos
---

Ejecuta la herramienta MCP local `video_setup` y resume el resultado en español, incluyendo el estado de faster-whisper y la ruta local del modelo. Si FFmpeg o FFprobe faltan, da las instrucciones de instalación local de `winget` y solicita reiniciar OpenCode si se añadió FFmpeg al PATH. No descargues modelos ni arranques el servidor de inferencia.

Comprueba también si la ruta que el usuario quiere analizar está incluida entre los directorios autorizados. Para autorizar, usa `video_configure` con las rutas de carpeta exactas que el usuario nombre; no autorices unidades completas ni raíces arbitrarias por iniciativa propia. Si el usuario quiere activar transcripción, configura solo un modelo faster-whisper local ya existente y empieza con CPU/int8; nunca configures descarga automática. Audio puede mantenerse desactivado hasta que esté instalado y probado el modelo. El clasificador de sonidos no verbales no está implementado.
