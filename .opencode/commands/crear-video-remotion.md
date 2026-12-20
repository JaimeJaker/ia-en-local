---
description: Crea y renderiza un vídeo Remotion local desde historia.json o timeline.json
argument-hint: "ruta/historia.json o ruta/build/timeline.json [--escala 0.5]"
---

Crea y renderiza el vídeo Remotion indicado en estos argumentos: $ARGUMENTS.

Carga la skill `estudio-local-qa` para el QA del borrador; si el JSON incluye
`sfx` o `musica`, consulta también `audio-local`.

Flujo:
1. Identifica una fuente explícita: `historia.json` (estudio-video) o `build/timeline.json` (estudio-manga). Si falta, pide la ruta; no busques recursivamente.
2. Si es `historia.json`, comprueba tipos de bloque válidos (`titulo`, `capas`, `dos_paneles`, `tarjetas`, `checks`, `cierre`, `linea_tiempo`, `codigo`, `grafica`, `diagrama`), `inicio` creciente y cues (`en`, `etiquetas_en`, `nota_en`) dentro de su bloque.
3. Si la carpeta del proyecto no tiene `proyecto.local.json`, créalo con `python estudio_local.py init --type video --source "<fuente>" --output "<carpeta>"`.
4. Comprueba antes el JSON con `puente.py props` (bloques/cues y avisos de `sfx`/`musica`) y genera el borrador con el puente local:
   `python "F:\IA en local\estudio-remotion\puente.py" render --historia "<historia.json>" --salida "<carpeta>\out\borrador.mp4" --escala 0.5 --manifiesto "<carpeta>\proyecto.local.json"`
   Para timeline usa `--timeline "<build\timeline.json>" --audio "<build\voice\narracion.wav>"` (el audio se autodetecta si está en `build/voice/narracion.wav`). Si el JSON trae `sfx`/`musica`, el puente los copia de las bibliotecas locales (`sfx-locales\`, `musica-fondo\`) y los monta; `--sin-audio` solo quita la narración.
5. Comprueba el QA impreso (`RESULTADO: aprobado`) y revisa el borrador con `/revisar-render` usando el MCP local `video-vision`.
6. Si hay cambios, corrige `historia.json`/`timeline.json` y repite. Para el final renderiza 1920x1080 (sin `--escala`) a `out\final.mp4`.
7. Resume `props.json`, MP4, `*_render_report.json` y el estado del manifiesto.

No llames a servicios externos ni a Remotion Lambda. No ejecutes `npx`/`npm` directamente en PowerShell: usa `puente.py` (que ya invoca `npx.cmd` con `shell=False`).
