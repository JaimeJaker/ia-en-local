---
name: estudio-manga
description: Usar cuando el usuario pida crear, editar, completar o renderizar un proyecto de manga con estudio-manga (CBZ, paneles, guion, audio, timeline, borrador o render final).
---

# Estudio manga local

Contexto: `F:\IA en local\estudio-manga\` (herramientas, pipeline, prompts y
pruebas). Documentación detallada en `estudio-manga\README.md`. Reglas
generales del repositorio en `AGENTS.md`.

## Orden correcto del pipeline

```text
CBZ/páginas → paneles → guion → WAV → timeline → assets → borrador → QA → final
```

Comandos manuales típicos (desde `F:\IA en local\estudio-manga`):

```powershell
python .\herramientas\nuevo_proyecto.py --destino "F:\proyectos\ejemplo" --cbz "F:\cbz\capitulo.cbz"
python .\herramientas\extraer_cbz.py --cbz "F:\manga\capitulo.cbz" --proyecto "F:\proyectos\ejemplo" --limpiar
python .\herramientas\cortar.py --proyecto "F:\proyectos\ejemplo"
python .\herramientas\paneles.py --proyecto "F:\proyectos\ejemplo"
python .\herramientas\guion_lotes.py --proyecto "F:\proyectos\ejemplo" --desde 1 --hasta 5
python .\herramientas\fusionar_guion.py --proyecto "F:\proyectos\ejemplo"
python .\herramientas\audio.py --proyecto "F:\proyectos\ejemplo" --modo chatterbox
python .\pipeline\assets.py --proyecto "F:\proyectos\ejemplo"
python .\pipeline\render.py --proyecto "F:\proyectos\ejemplo" --escala 0.5
```

- No uses `extraer_cbz.py --limpiar` ni sobrescribas nada sin confirmación del
  usuario; sin `--limpiar` se conservan las páginas existentes.
- `extraer_cbz.py` limita a 2 GiB y 10 000 páginas por defecto.
- Revisa `revision\cortes_*.png` antes de continuar. Para layouts irregulares,
  crea `paneles_manual.json` en el proyecto con cajas `[x0, y0, x1, y1]` por
  archivo (ejemplo en `estudio-manga\README.md`).
- La dirección de lectura por defecto es `rtl`; se cambia en `proyecto.json`
  (`"direccion_lectura": "ltr"`) o con `cortar.py --direccion-lectura ltr`.

## Guion y proyecto

- `proyecto.json` admite `voz_chatterbox`, `perfil_voz`, `usar_director`,
  `direccion_lectura`, `whisper_model_path`, `whisper_device`,
  `whisper_compute_type`, `encuadre` (`contain` por defecto u `ancho`),
  `recortar_silencios`, `limpiar_voz` (de-esser, `true` por defecto),
  `filtro_voz` (cadena FFmpeg opcional; `""` la desactiva), `titulo_dur`
  (0 quita la portada de intro), `cierre_dur`, `sfx` y `musica` (ver skill
  `audio-local`).
- `guion.json`: cada línea admite `texto`, `paneles` (1 a 4 IDs existentes),
  `pausa` (0,2–0,8 s) y opcionalmente `rotulo` o `caption` con el nombre del
  personaje (texto u objeto `{"texto", "color", "posicion", "tamano"}`;
  posiciones: `inferior_izquierda`, `inferior_derecha`,
  `superior_izquierda`, `superior_derecha`).
- `guion_lotes.py` trabaja contra el servidor local compatible con OpenAI
  (Qwen4); el modelo solo puede usar IDs de panel existentes de cada hoja de
  contacto. `fusionar_guion.py` conserva `rotulo`.
- `audio.py --modo`: `lineas`, `chatterbox` o `narracion` (alineación con
  faster-whisper local y `whisper_model_path` ya descargado). `--modo edge`
  está retirado y termina con error: no se usa Edge TTS ni voz online.
- Repite `guion_lotes.py` con `--desde/--hasta` hasta cubrir todas las hojas
  antes de `fusionar_guion.py`.

### Rendimiento del guion

- El guion se genera SIEMPRE con `herramientas\guion_lotes.py`; no leas las
  hojas de contacto en el chat (`read`, `video_detail` o `video_analyze`). Una
  hoja = una petición = 3–6 líneas: el contexto no crece y el proceso se
  reanuda.
- Procesa por bloques de 3–5 hojas; los `lotes\lote_XX.json` válidos se omiten
  solos. Usa `--repetir` solo para regenerar un lote inválido o si el usuario
  lo pide.
- Antes de lanzar el guion, mira el tamaño de `hojas\sheet_XX.jpg`. Si supera
  ~1,5 MP (p. ej. 1248×2500), añade `--max-px 1200000`: redimensiona la imagen
  en memoria y no toca los JPG. Las etiquetas P001 deben seguir legibles.
- Para 3–6 líneas basta `--max-tokens 700`; no subas de 1200 salvo que el
  modelo corte respuestas.
- La lentitud de visión suele venir del servidor: con `--no-mmproj-offload` el
  encoder visual está en CPU. Para el guion basta un perfil corto (`work` 64k
  o `fast` 32k) y, si la VRAM lo permite, `-Vision -MmprojGpu`. El usuario
  reinicia Qwen; el agente no arranca ni detiene modelos.

## Voz y seguridad

- La voz la genera el usuario con Chatterbox cuando Qwen esté cerrado; el
  agente no arranca `voz-tts` con Qwen activo. Sigue la skill
  `voz-tts-local` para el flujo en dos sesiones y las guardas
  (`estudio_local.py status-runtime` / `guard`).
- Si el proyecto usa director automático, el proxy local `127.0.0.1:8082`
  debe estar disponible.

## Render, QA y revisión visual

- Borrador: `pipeline\render.py --escala 0.5`; después revisa con
  `/revisar-render` o la skill `estudio-local-qa`. No pases a render final sin
  revisar el borrador.
- Encuadre: por defecto `assets.py` usa `"encuadre": "contain"` (imagen completa
  centrada, sin recortar, con fondo desenfocado rellenando los lados). No lo
  cambies a `"ancho"` salvo que el usuario lo pida. Si tocas `assets.py`, el
  proyecto o los cortes, reejecuta `assets.py` antes del render.
- Audio: `audio.py` recorta el silencio inicial/final de cada WAV al montar
  `narracion.wav` y `timeline.json` (`recortar_silencios`, por defecto activo)
  y aplica un de-esser suave (`deesser=i=0.55:m=0.5:f=0.5`) para quitar
  sibilancias que suenan como pitidos en 22–29 s. Se desactiva con
  `"limpiar_voz": false` o se sustituye con `"filtro_voz": "highpass=f=80,..."`.
  Si cambias filtro, WAV o `titulo_dur`, vuelve a ejecutar `audio.py` (reconvierte
  solo lo necesario y actualiza `timeline.json` y los subtítulos). Ejecútalo
  antes de `assets.py`/`render.py`.
- Montaje automático: `assets.py` clasifica cada panel (arte/texto/blanco con
  `mid`/`croma`/`tinta`); los paneles que solo tienen texto, onomatopeya o
  blanco se marcan `util: false` con un `sustituto` útil vecino, y los paneles
  muy altos (h/w > 2,2) se parten en `partes` (`P003_1`, `P003_2`…) que
  `render.py` reparte en secuencia dentro de la misma línea. Si una línea tiene
  2–4 paneles se muestra como collage simultáneo con tarjetas redondeadas y
  entrada escalonada; nunca se fuerza una imagen a pantalla completa. El
  movimiento de cámara es determinista y variado (`zoom_in`, `zoom_out`,
  `pan_der`, `pan_izq`, `pan_abajo`, `pan_arriba`, `diag_ab`, `diag_ba`).
- Vista previa corta: `render.py --proyecto "$P" --hasta 60` renderiza solo los
  primeros 60 s (no modifica `build\timeline.json`, no pisa el vídeo completo y
  guarda `<slug>_60s.mp4`; se puede combinar con `--escala 0.5` y `--salida`).
  Úsala para revisar el arranque antes de lanzar el render completo.
- Antes de renderizar, `proyecto.json` **debe** tener música de fondo y SFX; no
  renderices un capítulo solo con voz. El camino corto (recomendado para el
  modelo local) es ejecutar el ayudante, que lee `build\timeline.json`, elige
  una pista CC0 del catálogo local según las palabras del guion y reparte SFX
  de escena con >= 12 s de separación:

```powershell
python .\herramientas\audio_ambiente.py --proyecto "F:\proyectos\ejemplo" --escribir
```

  - Sin `--escribir` solo imprime la propuesta en JSON y no toca `proyecto.json`.
  - Con `--escribir` añade `musica` y `sfx` si faltan y conserva lo que ya
    exista; usa `--forzar` para sustituirlos y `--situacion accion|suspense|
    tension|emotivo|nostalgia|dramatico` para forzar el ánimo de la música.
  - El ayudante no descarga nada ni toca los WAV originales; los nombres que
    escribe existen siempre en `musica-fondo\` y `sfx-locales\wav\` (evita por
    defecto los `remotion_*.wav` salvo `--incluir-remotion`).
  - Si prefieres editar a mano, `proyecto.json` admite (usa el campo `inicio`
    de cada línea en `build\timeline.json` como `en`):

```json
"musica": {"situacion": "dramatico", "volumen": 0.11, "entrada": 1.0, "salida": 1.5, "bucle": true},
"sfx": [
  {"en": 21.13, "archivo": "sub_drop.wav", "volumen": 0.24},
  {"en": 32.98, "archivo": "notificacion.wav", "volumen": 0.20}
]
```

  - `musica`: elige `archivo` o `situacion` del catálogo local
    `musica-fondo\catalogo.json` (`dramatico`, `manga`, `accion`, `tension`,
    `suspense`, `emotivo`, `nostalgia`, `cierre`, `explicativo`…); con voz usa
    `volumen` 0,10–0,14, `entrada` 0,5–1,5 s y `salida` 0,75–2 s.
  - `sfx`: 1–3 efectos por escena clave (impactos, noticias, transiciones,
    revelaciones, pasos), no en cada línea; separa los efectos al menos 10 s.
    Nombres habituales: `whoosh.wav`, `whoosh_corto.wav`, `sub_drop.wav`,
    `riser.wav`, `pop.wav`, `notificacion.wav`, `impact_glass_001.wav`,
    `impact_punch_001.wav`, `impact_soft_001.wav`,
    `footstep_concrete_001.wav`. Catálogo completo en
    `sfx-locales\catalogo.json`.
  - Sin música, las pausas entre frases y el título/cierre suenan como silencios
    largos aunque los WAV estén recortados. Comprueba el resultado con
    `estudio_local.py qa --deep` (`silencedetect` no debe marcar huecos > 1 s
    salvo títulos o pausas dramáticas justificadas).
- `render.py` escribe `<slug>_render_report.json`; cualquier discrepancia de QA
  (resolución, FPS, audio o duración fuera de un fotograma) hace que termine
  con error.
- Tras el render ejecuta QA profundo (`blackdetect`, `freezedetect`,
  `silencedetect`, `ebur128`) y una revisión visual automática **solo de los
  tramos sospechosos** (no del vídeo completo), con `video_detail` del MCP
  `video-vision` o, si no está disponible, con FFmpeg (`origen: "ffmpeg"`).
  Guarda `<slug>_revision_visual.json` y carpetas `T01...` con fotogramas y
  `hoja_contacto.jpg`.
- `--burn` incrusta subtítulos si FFmpeg incluye libass; los `.srt` y `.ass` se
  generan siempre.
- QA manual: `python "F:\IA en local\estudio_local.py" qa "<mp4>" --width <w> --height <h> --fps <fps> [--deep] [--revision-visual]`.

## Receta para el modelo local (paso a paso)

Sigue este orden sin saltarte pasos ni pedir servicios externos. Sustituye
`$P` por la ruta del proyecto (la carpeta que contiene `proyecto.json`).

1. Comprueba `$P\proyecto.json` y `$P\build\timeline.json`. Si el usuario movió
   la carpeta, usa la ruta nueva; no busques por todo el disco. Si entrega de
   referencia empieza sin portada, pon `"titulo_dur": 0` (y `"cierre_dur": 0`
   solo si no quieres cierre); si quitas la intro, los `en` de `sfx` deben
   ajustarse restando los segundos de portada para que sigan cayendo en la
   misma línea (usa el `inicio` de `build\timeline.json` como referencia).
2. Voz/timeline: si los WAV, `guion.json`, `titulo_dur` o el filtro cambiaron,
   ejecuta `python .\herramientas\audio.py --proyecto "$P"` para regenerar
   `build\voice\narracion.wav` (con de-esser por defecto), `build\timeline.json`
   y los `.srt/.ass`. Si hace falta, ajusta `limpiar_voz`/`filtro_voz`.
3. Clasificación y activos: confirma `"encuadre": "contain"` (valor por defecto)
   y `"recortar_silencios": true` en `proyecto.json`. Ejecuta
   `python .\pipeline\assets.py --proyecto "$P"`: recorta márgenes, clasifica
   paneles (los de solo texto/blanco se sustituyen por el vecino útil), parte
   los paneles altos en `partes`, y genera `build\bg`, `build\fg` y
   `build\paneles_meta.json` (solo crea `_titulo.png`/`_cierre.png` si
   `titulo_dur`/`cierre_dur` > 0). Revisa el resumen impreso
   (`N paneles (M sin arte filtrados, K subtrozos de paneles altos)`).
   Si cambias cortes, proyecto o assets, repite este paso.
4. Música y SFX: ejecuta
   `python .\herramientas\audio_ambiente.py --proyecto "$P" --escribir`
   (añade `--forzar` solo si quieres cambiar los que ya había, o `--situacion`
   para fijar el ánimo). Al terminar, `proyecto.json` debe tener `musica` y
   `sfx` no vacíos y sus tiempos deben caer dentro de `timeline["total"]`.
5. Borrador y vista previa: `python .\pipeline\render.py --proyecto "$P" --escala 0.5`
   y, si quieres revisar solo el arranque, `--hasta 60` (genera
   `<slug>_60s.mp4`). Después ejecuta
   `python "F:\IA en local\estudio_local.py" qa "<vídeo>"
   --width <w> --height <h> --fps <fps> --deep --revision-visual` y mira
   fotogramas de paneles partidos, collages y cambios de escena. No pases al
   final si el QA no queda aprobado.
6. Final 1080p: `python .\pipeline\render.py --proyecto "$P"` (o `--hasta 60`
   para entregar solo los primeros 60 s a 1080p). El propio render valida
   resolución, FPS, duración y audio, y escribe
   `build\final\<slug>_render_report.json` y `<slug>_revision_visual.json`.
7. Comprueba el resultado y resume al usuario la ruta del MP4, duración, si el
   QA quedó `aprobado`, cuántos SFX/música se usaron y cuántos paneles sin arte
   se filtraron / paneles altos se partieron.

### Si el QA o el render fallan

- `No existe proyecto.json`: la ruta está mal o la carpeta se movió; pide la
  ruta correcta.
- Avisos de silencio > 1 s entre escenas: falta `musica` o el volumen quedó
  demasiado bajo; vuelve a ejecutar el paso 4 con `--escribir --forzar` y
  comprueba que `build\timeline.json` tenga `lineas`.
- Planos congelados (`freezedetect`): falta el margen de movimiento de
  `contain`; reejecuta `assets.py` y `render.py` (la firma de caché de cada
  shot cambia con `render_revision` y se regenera solo lo necesario).
- Imagen muy recortada o ampliada: `proyecto.json` tiene `"encuadre": "ancho"`
  o los cortes no tienen márgenes blancos recortados; vuelve a `contain` y
  reejecuta `assets.py`.
- Pico de audio a 0 dBFS: el limitador final ya actúa; baja el volumen de la
  música/SFX o de la voz en `proyecto.json` en lugar de subir nada.
- Sibilancia o pitidos agudos en la voz: limpia con el de-esser por defecto
  (`"limpiar_voz": true`); si aún molesta afina `"filtro_voz"` con FFmpeg
  local (por ejemplo `equalizer=f=6500:t=q:w=1.5:g=-4,deesser=i=0.55:m=0.5:f=0.5`)
  y reejecuta `audio.py`.
- Paneles que muestran poco o nada: `assets.py` los filtra solo si su
  clasificación `mid/croma/tinta` es correcta; revisa `paneles_meta.json`
  (`util`, `sustituto`, `partes`, `tipo`) y los paneles altos partidos. Si un
  panel es mixto (arte + mucho texto) y la línea tiene 2–4 paneles, se muestra
  en collage; si quieres verlo más grande, divídelo en el guion en líneas con
  un solo panel.
- No inicies ni detengas Qwen, Chatterbox ni servidores; si un paso de voz
  requiere Chatterbox, para y pide al usuario que lo genere con Qwen cerrado.

## Reglas

- Todo local: sin APIs de pago, Edge TTS ni servicios externos. No uses
  `shell=True` desde Python; usa `shell=False` (y `npx.cmd`/`npm.cmd` si hace
  falta en Remotion).
- El guion se escribe con `guion_lotes.py`; no se leen hojas completas en el
  chat salvo petición expresa del usuario.
- No borres originales, `paginas/`, `hojas/` ni WAV del usuario.
- Pruebas del módulo: `python -B -m unittest -v test_plan2.py` desde
  `estudio-manga`.
