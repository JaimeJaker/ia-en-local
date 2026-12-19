---
name: voz-tts-local
description: Usar cuando el usuario pida preparar, generar, revisar o depurar narración o voz local con Chatterbox (voz-tts, batch_tts.py, guion_chatterbox, audios por línea o por escenas).
---

# Narración local con Chatterbox (voz-tts)

Contexto del proyecto: `F:\IA en local\voz-tts\` (interfaz Gradio y
`batch_tts.py`). Documentación completa en `voz-tts\README.md` y flujo diario en
`FLUJO_USUARIO.md`.

## Reglas de seguridad (obligatorias)

- **Qwen y Chatterbox no se ejecutan a la vez** en este equipo (CPU ~83 W y
  99 °C). El agente **no** arranca `voz-tts`, `GeneradorDeVoz.bat`,
  `iniciar_voz.ps1` ni el modelo de voz mientras Qwen esté activo.
- No detengas Qwen, Chatterbox ni otros procesos del usuario sin permiso
  expreso.
- No uses Edge TTS, voces en la nube ni URLs externas de audio.
- No cargues pesos para hacer pruebas: usa solo tests offline con `DummyTTS`.
- El audio lo prepara siempre el usuario con Generador de Voz o grabación
  propia. El agente escribe guiones y valida resultados.

## Flujo en dos sesiones

1. **Con Qwen activo**: si el usuario pide «prepara el guion», deja el guion
   por escenas (`guion_chatterbox.json` y, si se pide, `.txt`) y detente. No
   generes audio.
2. **El usuario cierra Qwen**, ejecuta `voz-tts\GeneradorDeVoz.bat` (o
   `batch_tts.py`), genera los WAV y cierra también la aplicación de voz.
3. **El usuario vuelve a Qwen** y pasa las rutas de los audios; entonces
   continúa (validar, montar timeline, renderizar).

Para orientar al usuario sobre el estado de puertos y guardas (solo lectura):

```powershell
python "F:\IA en local\estudio_local.py" status-runtime
python "F:\IA en local\estudio_local.py" guard qwen   # 0 = seguro, 2 = bloqueado
python "F:\IA en local\estudio_local.py" guard tts
```

## Formatos de guion para batch_tts.py

JSON (claves admitidas: `lineas`, `lines`, `bloques` o `guion`; lista de
cadenas o de objetos):

```json
{
  "lineas": [
    {"id": "L01", "texto": "Primera línea de la narración.", "pausa": 0.22},
    {"id": "L02", "texto": "Segunda línea.", "paneles": ["001"], "pausa": 0.3}
  ]
}
```

- `texto` (o `text`/`content`): texto exacto de la línea; no añadas etiquetas
  de emoción ni direcciones dentro del texto.
- `id` opcional (por defecto `L01`, `L02`, ...).
- `pausa` opcional en segundos, se limita a 0–2 s (por defecto 0.22 s).
- `paneles` opcional; solo lo usa `estudio-manga`.
- TXT: bloques separados por línea en blanco; cada línea no vacía es una
  locución. El texto debe conservar exactamente la puntuación y el orden del
  original.

## Generación por lotes (la ejecuta el usuario, no el agente)

```powershell
$py = "C:\llm\envs\voz-tts\Scripts\python.exe"  # venv_dir de voz-tts\config.local.json
& $py -B ".\voz-tts\batch_tts.py" `
  --guion "F:\ruta\guion_chatterbox.json" `
  --salida-dir "F:\ruta\voz" `
  --voz "Voz integrada" `
  --perfil Neutral `
  --reanudar
```

- Opciones: `--voz`, `--perfil`, `--seed`, `--dispositivo Auto|GPU|CPU`,
  `--sin-normalizar`, `--reanudar` (conserva WAV válidos y repite lo que falló),
  `--director`, `--endpoint` (por defecto proxy local `127.0.0.1:8082`),
  `--modelo`, `--solo-analizar-director`.
- `--director` usa Qwen a través del proxy local para interpretar emociones y
  alterna modelos; úsalo solo si el usuario lo pide y el proxy local está
  disponible. `--solo-analizar-director` no crea WAV.
- Salida: un WAV por línea, `lote_resultado.json` y `director_segmentos.json`
  (si hay director). Revisa que el texto concatenado coincida con el guion.
- Cada muestra se recorta solo en silencios de borde con umbral conservador
  (-60 dB, márgenes de 60 ms al inicio y 180 ms al final); no cambies esos
  valores sin actualizar `test_render_pipeline.py`.

## Pruebas y diagnóstico (offline, sin cargar el modelo)

```powershell
$py = "C:\llm\envs\voz-tts\Scripts\python.exe"
& $py -B -m unittest -v test_narration.py test_render_pipeline.py test_batch_tts.py test_voz_config.py
& "$env:TEMP\ruff-tool\bin\ruff.exe" check voz-tts\app.py voz-tts\test_render_pipeline.py
```

- `--solo-analizar-director` o la vista previa de emociones permiten revisar el
  JSON sin sintetizar.
- Qwen4 no escucha audio: para transcribir un WAV usa el MCP local
  `video-vision` con `video_transcribe` y la ruta absoluta del archivo.
