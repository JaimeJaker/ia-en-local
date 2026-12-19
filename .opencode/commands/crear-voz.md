---
description: Prepara el guion de narración para Chatterbox local sin arrancar el modelo
argument-hint: "ruta del texto o proyecto [ruta de salida]"
---

Prepara el guion de voz para: $ARGUMENTS.

Carga primero la skill `voz-tts-local` y sigue su flujo en dos sesiones. Trabaja
en español y no uses Edge TTS, voces en la nube ni URLs externas de audio.

Pasos:
1. Identifica una ruta de texto o proyecto y una carpeta de salida explícitas
   (por defecto, `<proyecto>\voz\`). Si falta la fuente o hay ambigüedad,
   pregúntala; no la inventes.
2. **No arranques Chatterbox, Gradio ni ningún modelo.** Si Qwen está activo
   es lo esperado: esta fase es solo de guion.
3. Divide el texto en escenas o líneas breves, respetando el texto original
   (puntuación, acentos y orden; no añadas etiquetas ni direcciones dentro del
   texto). Escribe `guion_chatterbox.json` con la estructura:
   `{"lineas": [{"id": "L01", "texto": "...", "pausa": 0.22}]}`
   y, si el usuario lo pide, `guion_chatterbox.txt` (un párrafo o línea no
   vacía por locución).
4. Valida el JSON con Python y comprueba que el texto concatenado coincide con
   el original. No generes WAV.
5. Explica al usuario los pasos manuales para generar el audio:
   - guardar/cerrar la consola de Qwen y comprobar con
     `python "F:\IA en local\estudio_local.py" status-runtime` que los puertos
     8080/8082 están libres;
   - abrir `voz-tts\GeneradorDeVoz.bat` (o usar `batch_tts.py` con el Python
     del venv de `voz-tts\config.local.json`, `--guion`, `--salida-dir`,
     `--voz`, `--perfil` y `--reanudar`);
   - cerrar la aplicación de voz al terminar, volver a abrir Qwen y pasar las
     rutas de los WAV para continuar.
6. Recuerda que Qwen y Chatterbox no deben ejecutarse a la vez. Termina
   indicando las rutas creadas y detente a la espera de los audios.
