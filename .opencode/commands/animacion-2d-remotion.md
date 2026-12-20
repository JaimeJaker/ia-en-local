---
description: Crea una composición Remotion 2D a medida (React/SVG) a partir de un brief de escenas y narración
argument-hint: "ruta/brief.md [notas de estilo o audio]"
---

Quiero crear una animación 2D a medida en Remotion a partir del brief indicado
en estos argumentos: $ARGUMENTS.

Trabaja en el proyecto existente `F:\IA en local\estudio-remotion` (Remotion
4.0.550, React 19, TypeScript estricto, Chrome Headless Shell local y skills en
`.agents/skills/`). Carga además la skill `voz-tts-local` para la fase de audio,
`audio-local` para SFX/música y `estudio-local-qa` para el QA del borrador. No
uses generadores de vídeo por IA, Remotion Lambda ni servicios externos. No
instales paquetes npm nuevos.

## 1 · Leer el brief

- El argumento principal es la ruta de un `brief.md` con el mismo formato que
  `estudio-remotion\plantillas\animacion-2d.md`. Si no hay ruta, busca el brief
  más reciente en `estudio-remotion\videos\` o pídemelo; si solo te doy una idea o
  un tema, crea el brief con la plantilla y enséñamelo para que lo confirme
  antes de programar.
- Del brief extrae: título, slug/composición, duración total y por escena, fps,
  resolución (por defecto 1920×1080 y 30 fps), estilo visual, personajes,
  componentes, escenas con animaciones y narración, y la decisión de audio.
- Comprueba que la suma de escenas coincide con la duración total y que el
  nombre de composición no existe ya en `src/Root.tsx`. Si el brief no fija
  slug, derívalo del título en kebab-case; la composición en PascalCase.

## 2 · Audio: flujo en dos sesiones (siempre lo prepara el usuario)

**Regla de seguridad:** el audio lo hace siempre el usuario con su Generador de
Voz (Chatterbox) o con su propia grabación. El agente **no** debe arrancar
`voz-tts`/Chatterbox ni cargar otro modelo de voz mientras Qwen esté corriendo:
en este equipo ambos a la vez calientan demasiado la CPU/GPU. No ofrezcas
"generarlo con Chatterbox"; si el usuario lo pide expresamente, solo hazlo
después de confirmar que Qwen está descargado y la app de voz está cerrada.

Flujo recomendado (dos sesiones de Qwen):

**Sesión 1 · Preparar el guion (cuando el usuario lo pida: «prepara el guion»,
«deja el guion para Chatterbox», etc.):**
- No renderices ni generes audio. Si falta el brief, créalo con
  `plantillas\animacion-2d.md` y confírmalo.
- Deja la narración cerrada por escena y crea junto al brief:
  - `voz\guion_chatterbox.json` con
    `{"lineas":[{"id":"E01","texto":"..."},{"id":"E02","texto":"..."}]}`
    (una línea por escena, IDs `E01`, `E02`…);
  - `voz\guion_chatterbox.txt` legible con el texto de cada escena y el nombre
    de WAV esperado (`E01.wav`, `E02.wav`…), indicando el rango de duración
    aproximado de cada escena.
- Recuérdame: cerrar Qwen/OpenCode, generar los audios con Generador de Voz
  (Chatterbox), cerrar la app de voz y volver a Qwen con la ruta de los WAV.
- Termina ahí y espera; no programes ni renderices todavía.

**Sesión 2 · Continuar con los audios ya hechos:**
- Si no te doy la ruta o carpeta de audios, pregúntala con `question` (solo
  ruta o «sin audio»). Comprueba que los archivos existan y su duración.
- Copia los WAV (sin modificar originales) a `public\videos\<slug>\` y
  colócalos con `<Audio src={staticFile("videos/<slug>/...")} />` al inicio de
  cada escena (`E01.wav` → escena 1, etc.).
- Si un clip dura más que su escena, ajusta duraciones o pídeme confirmación
  antes de recortar; si hay varios archivos y no está claro cuál va en cada
  escena, pregunta. Si algún clip falta, indícalo antes de renderizar.
- Si el brief dice `sin audio`, renderiza mudo y añade `--no-audio` al QA.
- Música: usa la biblioteca local CC0 `F:\IA en local\musica-fondo\` (lee
  `README.md` y `catalogo.json`; elige por `situaciones`). Copia la pista a
  `public\videos\<slug>\musica\` y móntala con `MusicaFondo.tsx` (de
  `musica-fondo\integracion\`, con fundido y bucle) o con
  `<Audio src={staticFile(...)} loop />`. Volumen 0,12–0,14 con voz y 0,20–0,22
  sin voz. No uses URLs externas ni pistas sin licencia clara.
- Efectos de sonido (SFX): si el brief o yo los pido, usa la biblioteca local
  `F:\IA en local\sfx-locales\` (lee `README.md` y `catalogo.json`: 69 WAV con
  categoría, uso, `volumen_sugerido` y licencia). Copia los WAV necesarios a
  `public\videos\<slug>\sfx\` y móntalos con `<Sequence>` +
  `<Audio src={staticFile(...)} />` (o el componente `SfxTrack`). Volúmenes
  0,20–0,35; 0,12–0,18 si coinciden con voz. No descargues efectos ni uses
  URLs externas; si falta un sonido, pídemelo.

Si el usuario ya me da un audio existente desde el principio, salta la sesión 1
y haz directamente la sesión 2.

## 3 · Código

- Crea el código en `src\videos\<slug>\` con archivos `.tsx` (no `.jsx`) y
  separa componentes reutilizables (`Stickman`, `Computer`, `Window`,
  `FileIcon`, `Button`, `Background` o los que pida el brief), animaciones y
  escenas. Puedes reutilizar componentes ya existentes en `src\videos\` si
  encajan, sin romper otras composiciones.
- Registra la composición `<NombreComposicion>` en `src/Root.tsx` con la
  duración, fps y tamaño del brief (o `calculateMetadata` si procede), sin
  modificar `Prueba`, `Historia`, `Timeline` ni `puente.py`.
- Requisitos: SVG, `useCurrentFrame`, `useVideoConfig`, `interpolate`, `spring`
  y `Sequence`. Las animaciones dependen del frame (no CSS keyframes no
  deterministas); los movimientos de cámara son transformaciones
  (scale/translate) de la escena. Nada de imágenes estáticas como sustituto de
  animaciones. No uses recursos remotos.
- Respeta el estilo, paleta y personajes del brief; si el brief pide un
  personaje articulado, expón sus controles (posición, rotación, brazos,
  piernas, expresión, mirada, cabeza, parpadeo, manos) con animaciones
  reutilizables.

## 4 · Comprobar y renderizar

1. Inspecciona `src/Root.tsx`, `tsconfig`, eslint y `package.json` antes de
   tocar nada.
2. Comprueba tipos y lint con `cmd /c "npm run lint"` (no ejecutes
   `npm`/`npx` directamente en PowerShell: está bloqueado). Si lanzas Remotion
   desde Python usa `shutil.which("npx.cmd")` y `shell=False`. Corrige todos los
   errores antes de renderizar.
3. Renderiza un borrador 960×540 en
   `out\<slug>_borrador.mp4` con `--scale=0.5` (vía `cmd /c` o Python).
   Pasa QA:
   `python "F:\IA en local\estudio_local.py" qa "<borrador>" --width 960 --height 540 --fps <fps>`
   (añade `--no-audio` solo si el vídeo es mudo).
4. Extrae 5-6 fotogramas representativos con el `ffmpeg` de
   `F:\IA en local\paths.local.json` y muéstralos en el chat con la herramienta
   de lectura de imágenes. Si el brief no dice «autónomo», espera mi OK antes
   del final. Si pido cambios, corrige, repite lint y borrador.
5. Cuando esté aprobado, renderiza el final 1920×1080 en `out\<slug>.mp4`
   (sin `--scale`) y pásale QA con 1920×1080, fps y audio según corresponda.
6. Si algo falla, identifica el error, corrígelo y repite. Al terminar resume:
   archivos creados, ruta del borrador/final, resultado del QA, audio usado y
   limitaciones o avisos.

Restricciones:
- No borres ni sobrescribas archivos del usuario que no sean los del nuevo
  vídeo, los props o los informes de QA.
- No subas contenido fuera del equipo ni uses servicios en la nube.
