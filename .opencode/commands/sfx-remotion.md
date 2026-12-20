---
description: Añade efectos de sonido y/o música de fondo locales (CC0) a una composición Remotion existente
argument-hint: "slug o ruta del proyecto [momentos/segundos o 'proponer']"
---

Añade efectos de sonido (y, si procede, música de fondo) a la composición
Remotion indicada en estos argumentos: $ARGUMENTS.

Carga primero la skill `audio-local` y usa sus catálogos y volúmenes. Trabaja en
local, sin descargas ni servicios externos. No uses URLs externas de audio y no
instales paquetes npm nuevos. No modifiques `Prueba`, `Historia`, `Timeline` ni
`puente.py`.

## 1 · Localizar el proyecto y la composición

- Si en los argumentos viene una carpeta de proyecto (por ejemplo
  `%USERPROFILE%\Documents\video 4 remotion`), trabaja ahí; si no, usa el
  proyecto Remotion del argumento o pregunta cuál es.
- Identifica la composición y su `src/Root.tsx` (duración, fps, escenas). Si hay
  dudas, pregunta antes de tocar nada.
- Antes de escribir, comprueba que el proyecto no esté siendo usado por otro
  proceso; si lo está, no modifiques nada y avísame.

## 2 · Leer las bibliotecas locales

- **SFX:** `F:\IA en local\sfx-locales\README.md` y `catalogo.json` (69 WAV en
  `wav\`: interfaz, transiciones, impactos, objetos, pasos, ciencia ficción,
  jingles y sintéticos). El `catalogo.json` indica `uso`, `volumen_sugerido`,
  `origen` y `licencia`.
- **Música de fondo:** `F:\IA en local\musica-fondo\README.md` y `catalogo.json`
  (32 MP3 CC0 1.0 en `pistas\` curados por `situaciones`: estudio, explicativo,
  ciencia, relajado, lluvia, ambiente, nostalgia, dramatico, epico, divertido,
  arcade, cierre, noche, zen, intro, jingle). Usa `volumen_con_voz` (0,12–0,14)
  o `volumen_sin_voz` (0,20–0,22).
- Si faltan los 11 WAV sintéticos, regenéralos con
  `python "F:\IA en local\sfx-locales\generar_sfx.py"` (local, determinista;
  conserva los demás). No descargues SFX ni música.
- Licencias: todos los SFX Kenney y los sintéticos son CC0 1.0; los 8 archivos
  `remotion_*.wav` proceden de `remotion.media` y no tienen licencia explícita
  (úsalos con criterio). Toda la música de `musica-fondo\` es CC0 1.0.

## 3 · Elegir momentos (cue sheet)

- Si te doy momentos/segundos, úsalos tal cual.
- Si pides «proponer», revisa el guion/escenas/duración y propón una lista de
  cues (segundo → efecto → volumen). Si hay narración, evita tapar la voz y
  baja el volumen a 0,12–0,18 cuando coincidan.
- Si pides música, elige una pista del catálogo cuya `situacion` encaje con el
  tono del vídeo.
- Calcula `frame = round(segundos * fps)`.

## 4 · Integrar

- Copia solo los WAV/MP3 que se vayan a usar a `public\sfx\` y
  `public\musica\` del proyecto (crea las carpetas; no sobrescribas archivos del
  usuario con nombres distintos).
- Crea el cue sheet como JSON dentro del proyecto (por ejemplo
  `src\videos\<slug>\sfx_cues.json`) con `frame`, `archivo`, `volumen`.
- Monta cada cue con:

  ```tsx
  <Sequence from={cue.frame}>
    <Audio src={staticFile(`sfx/${cue.archivo}`)} volume={cue.volumen} />
  </Sequence>
  ```

  o crea/copia un componente `SfxTrack` equivalente (hay uno genérico en
  `F:\IA en local\sfx-locales\integracion\SfxTrack.tsx`). Para música usa
  `<Audio src={staticFile(`musica/${archivo}`)} loop volume={(f) => ...} />` o
  copia `F:\IA en local\musica-fondo\integracion\MusicaFondo.tsx`. No rompas el
  audio de narración existente.
- Volúmenes: SFX 0,20–0,35 (0,12–0,18 si coincide con voz); música 0,12–0,14
  con voz y 0,20–0,22 sin voz. Un efecto por transición suele bastar.
- Si el proyecto tiene narración, comprueba que la mezcla sigue siendo clara.

## 5 · Verificar

- Ejecuta el lint del proyecto (`cmd /c "npm run lint"` en PowerShell).
- Si te lo pido, renderiza un borrador y pásale el QA local (`estudio_local.py qa`
  con `--width`, `--height`, `--fps`); añade `--no-audio` solo si el vídeo es
  completamente mudo.
- Resume qué efectos/música se añadieron, en qué momento y con qué volumen, y
  qué archivos se tocaron.
