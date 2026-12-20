---
description: Flujo guiado para crear un vídeo Remotion local desde historia.json o timeline.json (pregunta por el audio, borrador, QA, fotogramas y final)
argument-hint: "<ruta historia.json o timeline.json> [carpeta salida] [título] [notas de estilo]"
---

Quiero crear un vídeo con Remotion usando el puente local de este repo
(`F:\IA en local\estudio-remotion\puente.py`). No uses servicios externos ni
Remotion Lambda. No modifiques los archivos originales de mi proyecto: el
puente solo copia el audio y las fotos a `estudio-remotion/public/jobs/<job>/`.

Datos indicados: $ARGUMENTS.

Carga las skills `voz-tts-local` (fase de audio en dos sesiones),
`audio-local` (SFX/música) y `estudio-local-qa` (borrador y QA).

Interpreta los datos así:
- El primer argumento es la ruta de entrada: `historia.json` (estudio-video) o
  `build/timeline.json` (`local-timeline/v1`, estudio-manga). Si no hay ruta o
  no queda clara, pídemela y detente; no busques recursivamente.
- La carpeta de salida es la carpeta del proyecto (la del JSON) salvo que se
  indique otra.
- El título es el que se indique o, si falta, el nombre de la carpeta.
- El resto del texto son notas de estilo o contenido a tener en cuenta.

## Paso 0 · Audio: flujo en dos sesiones (siempre lo prepara el usuario)

**Regla de seguridad:** el audio lo hace siempre el usuario con su Generador de
Voz (Chatterbox) o con su propia grabación. El agente **no** debe arrancar
`voz-tts`/Chatterbox ni cargar otro modelo de voz mientras Qwen esté corriendo:
en este equipo ambos a la vez calientan demasiado la CPU/GPU. No ofrezcas
"generarlo con Chatterbox"; si el usuario lo pide expresamente, solo hazlo
después de confirmar que Qwen está descargado y la app de voz está cerrada.

**Sesión 1 · Preparar el guion (si el usuario lo pide: «prepara el guion»,
«deja el guion para Chatterbox», etc.):**
- No renderices ni generes audio.
- Redacta el guion de narración por escenas/bloques (pide tema, tono y duración
  si faltan) y déjalo en la carpeta del proyecto como
  `guion_chatterbox.txt` (un párrafo/línea por escena) y
  `guion_chatterbox.json` con `{"lineas":[{"id":"L01","texto":"..."}]}`
  compatible con `voz-tts\batch_tts.py`.
- Recuérdame: cerrar Qwen/OpenCode, generar los audios con Generador de Voz
  (Chatterbox), cerrar la app de voz y volver a Qwen con la ruta del WAV.
- Termina ahí y espera; no escribas `historia.json` definitivo ni renderices
  todavía.

**Sesión 2 · Continuar con el audio ya hecho:**
Si en los argumentos ya viene decidido (por ejemplo `sin audio`, una ruta
`.wav`/`.mp3`, o el proyecto ya tiene un audio claro), no preguntes. Si falta,
usa `question` para preguntar **solo la ruta del audio**:
«¿Qué audio usamos? (el que hayas preparado con Generador de Voz o tu propia
grabación)» con opciones:
1. **Usar mi audio** — te daré la ruta WAV/MP3 (o lo adjunto en el chat).
2. **Usar el audio que ya está en el proyecto** — si existe
   `audios/narracion.wav` (historia) o `build/voice/narracion.wav` (timeline).
3. **Sin audio** — solo vídeo/subtítulos, con `--sin-audio`.

Si el usuario ya me da un audio existente desde el principio, salta la sesión 1
y haz directamente la sesión 2.

### A · Audio propio
- Pide o confirma la ruta del WAV/MP3. Comprueba que exista y su duración.
- Historia (`estudio-video`):
  1. Si la carpeta del proyecto no está preparada, créala con
     `powershell -ExecutionPolicy Bypass -File "F:\IA en local\estudio-video\herramientas\nuevo_proyecto.ps1" -Destino "<carpeta>" -Guion "<audio>"`.
  2. Ejecuta `transcribir.py` con el Python de `paths.local.json` (`venv_manim`)
     en la carpeta del proyecto para obtener `audios/narracion.wav` y
     `audios/alineacion.json` (faster-whisper local, sin internet).
  3. Usa los tiempos de `audios/alineacion.json` para escribir o ajustar
     `historia.json` (bloques, `inicio` y cues). Si `historia.json` ya existe y
     sus tiempos no coinciden con el audio, avisa antes de tocar nada.
- Timeline (`estudio-manga`):
  - Si ya existe `build/timeline.json` y solo quieres cambiar el audio, pasa
    `--audio "<ruta>"` al puente.
  - Si hay que regenerar el timeline desde un audio propio, copia el audio a
    `<carpeta>\voz\narracion.wav` y ejecuta
    `python "F:\IA en local\estudio-manga\herramientas\audio.py" --proyecto "<carpeta>" --modo narracion`
    (necesita `guion.json` y faster-whisper local).

### B · Sin audio
- Pasa `--sin-audio` al puente y no pidas ni generes audio. El QA se hará sin
  `require_audio` salvo que `historia.json`/`timeline.json` incluya `sfx` o
  `musica`, porque esos siguen sonando y el QA entonces exige pista de audio.

### SFX y música opcionales
- `historia.json` y `timeline.json` pueden incluir `sfx` (lista de
  `{ "en"|"frame", "archivo", "volumen"? }` de `F:\IA en local\sfx-locales\wav\`)
  y `musica` (`{ "archivo"|"situacion", "volumen"?, "entrada"?, "salida"?, "bucle"? }`
  de `F:\IA en local\musica-fondo\pistas\`), con catálogos en
  `sfx-locales\README.md` y `musica-fondo\README.md`.
- Si el usuario los pide, propón pocos cues bien elegidos (un efecto por
  transición/aparición y una pista cuya `situacion` encaje) y añádelos al JSON
  antes de generar el borrador. El puente los copia a `public/jobs/<job>/` y
  los normaliza; si falta `volumen` usa el catálogo.
- Revisa los avisos de `puente.py props` sobre archivos ausentes o tiempos
  fuera de duración.

## Flujo de render (igual para todas las opciones)

1. Valida la entrada antes de renderizar:
   - `historia.json`: bloques con tipo válido (`titulo`, `capas`,
     `dos_paneles`, `tarjetas`, `checks`, `cierre`, `linea_tiempo`, `codigo`,
     `grafica`, `diagrama`), `inicio` creciente y cues (`en`, `etiquetas_en`,
     `nota_en`) dentro de su bloque. Puedes usar
     `python "F:\IA en local\estudio-remotion\puente.py" props --historia "<ruta>" --salida "<temp>\props.json"`
     para ver los avisos sin renderizar.
   - `timeline.json`: schema `local-timeline/v1`, `total` y `cues` con
     `id/start/end/text`.
   - Avísame de cualquier problema o aviso antes de continuar.
2. Si en la carpeta del proyecto no existe `proyecto.local.json`, créalo con:
   `python "F:\IA en local\estudio_local.py" init --type video --source "<entrada>" --output "<carpeta>" --title "<título>"`
3. Genera un borrador 960x540 en `<carpeta>\out\borrador.mp4`:
   - Historia: `python "F:\IA en local\estudio-remotion\puente.py" render --historia "<entrada>" --salida "<carpeta>\out\borrador.mp4" --escala 0.5 --manifiesto "<carpeta>\proyecto.local.json"` (añade `--sin-audio` o `--audio "<ruta>"` si aplica).
   - Timeline: igual con `--timeline "<entrada>"` (el audio se autodetecta en
     `build/voice/narracion.wav`; si está en otro sitio, añade `--audio "<ruta>"`).
4. Informa del resultado del QA (`RESULTADO: aprobado` o `rechazado`). Si se
   rechaza, explica el fallo, corrígelo si está en tu mano y repite el borrador.
5. Extrae 5-6 fotogramas representativos del borrador (usa `ffmpeg` de
   `F:\IA en local\paths.local.json`) y muéstralos en el chat con la herramienta
   de lectura de imágenes para que los revise. `/revisar-render` es opcional.
6. Espera mis indicaciones antes de hacer el render final. Si pido cambios,
   edita `historia.json`/`timeline.json` (o pídeme permiso si son datos que debo
   aportar yo), repite el borrador y vuelve a enseñar fotogramas.
7. Cuando lo apruebe, renderiza el final 1920x1080 (sin `--escala`) en
   `<carpeta>\out\final.mp4` con el mismo manifiesto y confirma el QA.
8. Resume al final: rutas de `props.json`, `borrador.mp4`/`final.mp4`,
   `*_render_report.json`, estado de las etapas `render`/`qa` del manifiesto y
   cualquier aviso pendiente.

Restricciones:
- No ejecutes `npx`/`npm` directamente en PowerShell (está bloqueado); usa
  siempre `puente.py`, que invoca `npx.cmd` con `shell=False`.
- No uses Remotion Lambda, servicios en la nube ni subas contenido fuera del
  equipo.
- No borres ni sobrescribas archivos del usuario que no sean la salida del
  render, los props o el informe de QA del proyecto.
