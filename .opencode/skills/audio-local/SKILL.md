---
name: audio-local
description: Usar cuando el usuario pida añadir efectos de sonido (SFX), música de fondo o jingles a un vídeo, timeline o proyecto local (historia.json, timeline.json, Remotion, estudio-manga) o consultar el catálogo local de audio.
---

# Audio local: SFX y música de fondo

Bibliotecas locales en `F:\IA en local\`:

- `sfx-locales\`: 69 WAV (48 kHz, 16 bits, mono) en `wav\`, catálogo en
  `catalogo.json`, guía por situación en `sfx-locales\README.md` e integración
  en `sfx-locales\integracion\` (`SfxTrack.tsx`, `sfx_cues.ejemplo.json`).
- `musica-fondo\`: 32 MP3 CC0 1.0 en `pistas\`, catálogo en `catalogo.json`
  (etiquetas `situaciones`, `volumen_con_voz`, `volumen_sin_voz`, `energia`),
  guía en `musica-fondo\README.md` e integración en
  `musica-fondo\integracion\MusicaFondo.tsx`.

## Reglas

- No descargues audio ni uses URLs externas. Añade solo archivos locales con
  licencia clara.
- **Licencias SFX**: 11 sintéticos locales (`generar_sfx.py`) y 50 de packs
  Kenney son CC0 1.0; los 8 `remotion_*.wav` son demos de `remotion.media` sin
  licencia explícita: úsalos con criterio y revisa su licencia antes de un uso
  comercial masivo; si se necesita una biblioteca 100 % CC0, usa los demás.
- **Música**: las 32 pistas son CC0 1.0 (autor y origen en `catalogo.json`).
- Elige el archivo por `catalogo.json` (uso/situación) en lugar de inventar
  nombres; si dudas, consulta el catálogo.
- Volúmenes: SFX 0,20–0,35; baja a 0,12–0,18 si coincide con voz. Música: usa
  `volumen_con_voz` (0,12–0,14) si hay narración y `volumen_sin_voz`
  (0,20–0,22) si no la hay; si la música tapa la voz, baja 0,02–0,04 más o
  elige una pista de energía baja.
- No instales paquetes nuevos.
- En proyectos de `estudio-manga`, antes de renderizar añade siempre a
  `proyecto.json` una `musica` de fondo (volumen 0,10–0,14 con voz) y varios
  `sfx` en escenas clave con `en` sacado del `inicio` de las líneas de
  `build\timeline.json`: el estilo de referencia lleva música continua para que
  no queden silencios largos. El camino corto es
  `herramientas\audio_ambiente.py --proyecto RUTA --escribir`, que elige una
  pista del catálogo local y reparte efectos sin amontonarlos. Ver la skill
  `estudio-manga`.
- Si cambias la duración de la voz (por ejemplo `"titulo_dur": 0` para quitar
  la intro, o recortar silencios), vuelve a ejecutar `herramientas\audio.py` y
  recalcula los `en` de `sfx` con el nuevo `inicio` de cada línea; un SFX con
  `en` antiguo queda desfasado o fuera del vídeo y se omite con aviso.
- En `estudio-manga`, `audio.py` aplica por defecto un de-esser suave a la voz
  (`limpiar_voz: true`) para evitar sibilancias/pitidos agudos; se puede
  desactivar con `"limpiar_voz": false` o afinar con `"filtro_voz"`.

## Claves en `historia.json` y `timeline.json`

El puente `estudio-remotion\puente.py` y `estudio-manga` resuelven nombres del
catálogo, copian los archivos a `public\jobs\<job>\` o al proyecto y los montan
sin modificar los originales. Claves opcionales:

```json
{
  "sfx": [
    {"en": 1.25, "archivo": "whoosh.wav", "volumen": 0.25},
    {"frame": 90, "archivo": "impacto.wav"}
  ],
  "musica": {
    "archivo": "terminal-rain.mp3",
    "situacion": "suspense",
    "volumen": 0.12,
    "entrada": 0.5,
    "salida": 0.75,
    "bucle": true
  }
}
```

- Cada elemento de `sfx` lleva `en` (segundos) o `frame`, `archivo` y
  `volumen` opcional (0–1). Sin `volumen` se usa el `volumen_sugerido` del
  catálogo. Los efectos inexistentes o posteriores al final se omiten con
  aviso.
- `musica` admite `archivo` o `situacion` (primera pista del catálogo con esa
  etiqueta), `volumen` 0–1 o `volumen_db`, `entrada`, `salida` y `bucle`.
  Aplica ducking con la narración como control.
- Compatibilidad: `"musica": "musica/bgm.mp3"` con `"musica_db": -22` sigue
  funcionando (ruta relativa al proyecto, sin fundidos).
- `--sin-audio` del puente solo quita la narración: el QA sigue exigiendo
  pista de audio si hay narración, música o SFX.
- En proyectos Remotion propios, copia los archivos a `public\sfx\` o
  `public\videos\<slug>\musica\` y monta con `<Sequence>` + `<Audio>` o con
  `SfxTrack.tsx` / `MusicaFondo.tsx`. Para el flujo guiado usa
  `/sfx-remotion` y `/animacion-2d-remotion`.
