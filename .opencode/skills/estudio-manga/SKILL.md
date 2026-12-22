---
name: estudio-manga
description: Usar cuando el usuario pida crear, editar, completar o renderizar un proyecto de manga con estudio-manga (CBZ, paneles, guion, audio, timeline, borrador o render final).
---

# Estudio manga local

Contexto: `F:\IA en local\estudio-manga\` (herramientas, pipeline, prompts y
pruebas). Documentación detallada en `estudio-manga\README.md`. Reglas
generales del repositorio en `AGENTS.md`.

> **Regla estricta al editar un vídeo:** Modifica **SOLO** archivos dentro de la
> carpeta del proyecto (`proyecto.json`, `guion.json`, `paneles_manual.json`)
> usando `herramientas\editar_proyecto.py`. **Nunca** modifiques `render.py`,
> `assets.py`, `audio.py` ni `cortar.py` salvo que el usuario pida
> explícitamente cambiar el código del programa.

## Reglas R1–R16 y Regla 2.1 (cualquier manga, manhwa o webtoon)

Valen para crear o editar cualquier vídeo, no solo Plaything. Si hay conflicto
con otra indicación de esta skill, mandan estas reglas. Texto completo en
`AGENTS.md` y `F:\IA en local\Planes\plan.md`.

- **R1 · Ámbito de escritura.** Solo se escribe en la carpeta del proyecto activo
  que indique el usuario. El resto de `F:\IA en local` es **solo lectura**
  (ejemplos, guiones manuales, toolkit, skills, configs, bibliotecas de audio).
- **R2 · Prohibido «Parte N».** Ni «Parte 1» ni «parte1» en títulos, subtítulos,
  cierres, narración, `proyecto.json`, nombres de archivo (`<serie>_cap01.mp4`)
  ni metadatos. Se usa «Capítulo N» y lo siguiente es «Capítulo N+1».
- **R3 · Todo en la raíz del proyecto.** Sin subcarpeta `proyecto/`; solo las
  subcarpetas que generan las herramientas (`paginas/`, `cortes/`, `hojas/`,
  `revision/`, `voz/`, `build/`).
- **R4 · `plan.md` en la raíz del proyecto.** Crearlo antes de cualquier otro
  archivo con la plantilla de `Planes\plan.md` (sección 9) y actualizarlo.
- **R5 · Ejemplos solo lectura.** Se pueden leer (y ver con `video-vision` en
  modo lectura), nunca modificar. No ejecutar `estudio-local_qa` ni
  `--revision-visual` sobre vídeos de ejemplo (escriben junto al vídeo).
- **R6 · La voz la genera el usuario.** Preguntar parámetros (voz, perfil,
  dispositivo, seed, normalizar, reanudar, ¿director?), entregar el comando
  exacto de Chatterbox para Qwen cerrado y detenerse hasta que vuelva con los
  WAV. El agente no ejecuta TTS. Valores por defecto: `voz_de_narrador`,
  `Narrador de cuentos`, `GPU`, seed vacío, normalizar sí, reanudar sí,
  director no.
- **R7 · No tocar código ni configuración.** JSON del proyecto solo con
  `editar_proyecto.py`; si algo falla, informar.
- **R8 · Sin intro ni «Parte 1».** `titulo_dur: 0`; `cierre_dur: 0` por defecto
  (cierre opcional: tarjeta «Capítulo N+1»).
- **R9 · Una imagen por línea por defecto; máximo 3 simultáneos.** Se permiten
  hasta 3 paneles solo para acciones/reacciones realmente simultáneas. Si hay
  más momentos, dividirlos en líneas; los paneles de timelines heredados se
  secuencian en grupos de máximo 3. Cada panel permanece mientras el narrador
  dice su línea y la siguiente imagen entra al empezar la siguiente línea.
- **R10 · Paneles de solo texto/blanco: se conservan para el guion y se
  excluyen del vídeo.** Durante cortes, paneles, hojas y guion se conservan
  (sirven de contexto). Terminado el guion, no se citan como panel visual de una
  línea en `guion.json` y no deben aparecer en el vídeo: se excluyen o
  sustituyen antes de assets/render con `assets.py` (`util: false`,
  `paneles_meta.json`, `sustituto`) y con la poda posterior.
- **R11 · Guion estilo manual** (como `Videos de ejemplo\Mangas\Guiones hechos
  manualmente por mi\`). Prosa en tercera persona y pasado, español neutro,
  nombres canónicos, causa-efecto, diálogos en estilo indirecto. Línea de
  `guion.json`: 1–2 frases (10–25 palabras). Sin etiquetas de hablante, sin
  acotaciones, sin «en la imagen se ve…», sin «Parte 1», sin inventar. Leídas
  seguidas, las líneas de una escena deben sonar como un párrafo del guion
  manual.
- **R12 · Música por escenas y SFX anclados.** Música con 2–3 ánimos distintos
  como mínimo y cobertura total sin huecos; SFX solo en momentos clave, con
  `en_linea`, separados ≥ 10 s y audibles.
- **R13 · Guion con `guion_lotes.py`.** Una hoja = una petición = 3–6 líneas;
  bloques con `--desde/--hasta`; solo IDs existentes; `--repetir` solo para
  lotes inválidos; si una línea sale con 2 o 3 paneles no simultáneos, corregir o
  dividir.
- **R14 · Todo local.** Sin servicios externos, Edge TTS ni descargas.
- **R15 · Puertas de calidad.** Borrador 540p → QA (`deep` + revisión visual)
  aprobado → final 1080p → QA final → resumen.
- **R16 · No borrar originales.** Ni CBZ, ni `paginas/`, `hojas/`, WAV del
  usuario ni `plan.md`.
- **Regla 2.1 · Editar un vídeo existente del usuario.** Si el usuario pide
  corregir, mejorar o completar un vídeo ya hecho, el proyecto activo es la
  carpeta que él indique. Se lee todo lo necesario, pero **solo se edita dentro
  de esa carpeta**, con `herramientas\editar_proyecto.py` y
  `herramientas\aplicar_edicion.py` (nunca a mano) y se re-ejecuta el QA sobre
  el vídeo resultante (borrador 540p → QA profundo + revisión visual → final
  1080p → QA final). Los demás vídeos (v1, v2, Player, guiones manuales) siguen
  siendo **solo lectura**. El `plan.md` de la carpeta activa se actualiza con
  los cambios y su estado. Si se pide editar un ejemplo (p. ej. v1 o v2), pedir
  antes permiso explícito al usuario y tocar solo la carpeta que autorice.

## Solo lectura efectivo (respaldo de R1)

- El permiso de escritura de OpenCode está limitado por el bloque
  `proyecto_activo` que gestiona el usuario con
  `python "F:\IA en local\configurar_proyecto_activo.py" "<carpeta del proyecto>"`.
  No intentar editar fuera de la carpeta activa ni saltarse el bloqueo usando
  `shell`/Python.
- Antes y después de la sesión se puede comprobar que los ejemplos no han
  cambiado con
  `python "F:\IA en local\verificar_solo_lectura.py" --activo "<carpeta activa>"`.
- Si una herramienta necesita escribir fuera de la carpeta activa, el modelo se
  detiene y lo consulta con el usuario; nunca propone un comando que escriba ahí.

## Orden correcto del pipeline

```text
CBZ/páginas → paneles → guion → podar_paneles → WAV → timeline → assets → borrador → QA → final
```

Comandos manuales típicos (desde `F:\IA en local\estudio-manga`):

```powershell
python .\herramientas\nuevo_proyecto.py --destino "F:\proyectos\ejemplo" --cbz "F:\cbz\capitulo.cbz"
python .\herramientas\extraer_cbz.py --cbz "F:\manga\capitulo.cbz" --proyecto "F:\proyectos\ejemplo" --limpiar
python .\herramientas\cortar.py --proyecto "F:\proyectos\ejemplo"
python .\herramientas\paneles.py --proyecto "F:\proyectos\ejemplo"
python .\herramientas\guion_lotes.py --proyecto "F:\proyectos\ejemplo" --desde 1 --hasta 5
python .\herramientas\fusionar_guion.py --proyecto "F:\proyectos\ejemplo"
python .\herramientas\podar_paneles.py --proyecto "F:\proyectos\ejemplo"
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
  (`0` por defecto: sin portada de intro), `cierre_dur` (`0` por defecto: sin
  cierre; si se pide, tarjeta breve con `siguiente` = «CAPÍTULO N+1»), `sfx` y
  `musica` (ver skill `audio-local`). El nombre de salida es
  `<slug>_capNN.mp4` (`comun.slug`), nunca `_parteN`.
- `guion.json`: cada línea admite `texto`, `paneles` (1 ID por defecto; máximo 3 solo para acción o reacción simultánea real),
  `pausa` (0,2–0,5 s) y opcionalmente `rotulo` o `caption` con el nombre del
  personaje (texto u objeto `{"texto", "color", "posicion", "tamano"}`;
  posiciones: `inferior_izquierda`, `inferior_derecha`,
  `superior_izquierda`, `superior_derecha`).
- `guion_lotes.py` trabaja contra el servidor local compatible con OpenAI
  (Qwen4) a través del proxy `127.0.0.1:8082`; el modelo solo puede usar IDs de
  panel existentes de cada hoja de contacto. Si se inició `run_server.ps1`
  directamente, indica `--url http://127.0.0.1:8080/v1/chat/completions`.
  `fusionar_guion.py` conserva `rotulo`.
- `audio.py --modo`: `lineas`, `chatterbox` o `narracion` (alineación con
  faster-whisper local y `whisper_model_path` ya descargado). `--modo edge`
  está retirado y termina con error: no se usa Edge TTS ni voz online.
- Repite `guion_lotes.py` con `--desde/--hasta` hasta cubrir todas las hojas
  antes de `fusionar_guion.py`.

### Reglas de redacción del guion (R11)

- **Tono:** narrador de cuentos, tercera persona, pasado, español neutro.
- **Línea de `guion.json`:** 1–2 frases, 10–25 palabras, con sentido propio.
  Cada línea acompaña a un panel (R9).
- **Escena = párrafo:** al leer seguidas las líneas de una escena debe sonar
  como un párrafo del guion manual (sujeto → acción → consecuencia →
  pensamiento o réplica indirecta).
- **Claridad antes que lirismo:** identificar quién hace qué y por qué; usar
  nombres canónicos (sin variantes) y «nuestro protagonista» con moderación.
- **No usar:** etiquetas de hablante (`YOON:`, `Narrador:`), acotaciones
  (`(suspira)`), descripciones de viñeta («en la imagen se ve…», «en este
  panel»), «Parte 1», números de panel, frases telegráficas sin verbo que no
  expliquen nada ni hechos inventados que no estén en el capítulo.
- **Diálogo:** en estilo indirecto («le preguntó si…», «respondió que…») o
  entre comillas solo cuando aporte.
- **Continuidad:** mantener el hilo entre líneas y entre lotes; usar el
  contexto (`{contexto}`) de `guion_lotes.py` como últimas líneas del resumen y
  respetar `glosario_serie.json` si existe.
- **Premisa:** si la carpeta trae premisa o intro (p. ej. `introducion.txt` en
  la v3), leerla antes de empezar para entender nombres y motivaciones; no
  narrarla literalmente si no está en los paneles.
- **Sin silencios:** `pausa` 0,2–0,5 s (0,3 por defecto); cada línea debe tener
  contenido suficiente para que su WAV dure lo que dura su panel (≥ 1,5 s
  aprox.).

### Ejemplos mal → bien (genéricos, para cualquier serie)

Ejemplos **ilustrativos y genéricos** (sin personajes ni hechos de una serie
concreta): marcan el registro, no se copian. Adáptalos siempre a lo que muestran
los paneles reales.

| Mal (telegráfico, sin historia) | Bien (estilo manual) |
|---|---|
| «La joven llora con el rostro descompuesto.» | «La joven caminaba bajo la lluvia con el rostro descompuesto por el llanto, sin poder contener las lágrimas que le corrían por las mejillas.» |
| «Deja sus zapatos en el suelo del estacionamiento.» | «Al llegar al estacionamiento se quitó los zapatos y los dejó tirados en el suelo, como si quisiera dejar atrás todo lo que la esperaba.» |
| «Baja al estacionamiento bajo el cielo rojo.» | «Mientras el cielo se teñía de rojo, ella bajó las escaleras hacia el estacionamiento con la mirada perdida y un único pensamiento en la cabeza: no podía volver atrás.» |
| «—¡Vete! —gritó él.» | «Él le gritó que se fuera, incapaz de contener la rabia que llevaba dentro.» |
| «[Nombre inventado] llora al borde del edificio.» | «La figura al borde del edificio temblaba sin poder contener el llanto.» (sin nombre si la hoja, la premisa o el glosario no confirman quién es) |

- **No confundir identidades:** el nombre canónico solo se usa si la hoja, la
  premisa, el glosario o los `personajes` del proyecto confirman quién aparece.
  Ante la duda, describe la acción sin nombre; nunca asignes a un personaje un
  hecho de otro.
- **Causa-efecto:** cada línea añade información (acción → consecuencia →
  pensamiento o réplica indirecta), no una etiqueta suelta.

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
- Prueba rápida del prompt: al empezar una serie o cambiar el prompt de guion,
  genera 3 hojas de prueba y lee las líneas seguidas; si no forman un párrafo
  coherente o asignan mal un nombre, corrige el prompt o el guion antes de
  seguir.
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
  sibilancias que suenan como pitidos en 22–29 s. Normaliza a WAV mono PCM
  16-bit/48 kHz y rechaza líneas con menos de 1,5 s de voz útil tras el recorte.
  Se desactiva con
  `"limpiar_voz": false` o se sustituye con `"filtro_voz": "highpass=f=80,..."`.
  Si cambias filtro, WAV o `titulo_dur`, vuelve a ejecutar `audio.py` (reconvierte
  solo lo necesario y actualiza `timeline.json` y los subtítulos). Ejecútalo
  antes de `assets.py`/`render.py`.
- Montaje automático: `assets.py` clasifica cada panel (arte/texto/blanco con
  `mid`/`croma`/`tinta`); los paneles que solo tienen texto, onomatopeya o
  blanco se marcan `util: false` con un `sustituto` útil vecino, y los paneles
  muy altos (h/w > 2,2) se parten en `partes` (`P003_1`, `P003_2`…) que
  `render.py` reparte en secuencia dentro de la misma línea.
- **Filtrado posterior (`podar_paneles.py`):** se ejecuta al terminar y revisar
  `guion.json`, antes de `audio.py`/`assets.py`. Reduce `paneles.json` a los
  paneles con arte (anotados `util`/`tipo`), sustituye en `guion.json` las
  referencias a paneles sin arte por su `sustituto` o el vecino útil sin
  repetir paneles de líneas contiguas, guarda `guion.json.bak` y
  `paneles.json.bak` y escribe `build\paneles_podados.json` (`--dry-run` solo
  informa). Los paneles de texto/blanco se conservaron antes para el guion; en
  el vídeo no deben aparecer.
- **Collage y secuencia:** hasta 3 paneles simultáneos se muestran como collage
  de tarjetas redondeadas con entrada escalonada (acción/reacción real); nunca
  más de 3 a la vez. Si un timeline heredado llega con más de 3 paneles,
  `render.py` los reparte en shots secuenciales de máximo 3 dentro del tiempo
  de la línea. Nunca se
  fuerza una imagen a pantalla completa. El movimiento de cámara es
  determinista y variado (`zoom_in`, `zoom_out`, `pan_der`, `pan_izq`,
  `pan_abajo`, `pan_arriba`, `diag_ab`, `diag_ba`).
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
3. Filtrado posterior del guion: con `guion.json` ya fusionado y revisado,
   ejecuta `python .\herramientas\podar_paneles.py --proyecto "$P"` (primero
   `--dry-run` si quieres ver el antes/después). Revisa que ninguna línea quede
   con un panel sin arte ni repita paneles de la línea vecina.
4. Clasificación y activos: confirma `"encuadre": "contain"` (valor por defecto)
   y `"recortar_silencios": true` en `proyecto.json`. Ejecuta
   `python .\pipeline\assets.py --proyecto "$P"`: recorta márgenes, clasifica
   paneles (los de solo texto/blanco se sustituyen por el vecino útil), parte
   los paneles altos en `partes`, y genera `build\bg`, `build\fg` y
   `build\paneles_meta.json` (solo crea `_titulo.png`/`_cierre.png` si
   `titulo_dur`/`cierre_dur` > 0). Revisa el resumen impreso
   (`N paneles (M sin arte filtrados, K subtrozos de paneles altos)`).
   Si cambias cortes, proyecto o assets, repite este paso.
5. Música y SFX: ejecuta primero
   `python .\herramientas\audio_ambiente.py --proyecto "$P" --por-escenas --escribir`
   para guardar una lista de música por escenas (`en_linea`/`hasta_linea`) y
   efectos anclados. Define las escenas en `escenas.json` o en la tabla de
   `plan.md`; si no existen, el ayudante las deduce. Usa `--forzar` solo para
   sustituir la música/SFX ya configurados.
   Después ejecuta
   `python .\herramientas\audio_ambiente.py --proyecto "$P" --revisar`
   y no continues mientras haya errores de cobertura, ánimos insuficientes,
   SFX huérfanos o separación menor a 10 s. Al terminar, `proyecto.json` debe
   tener `musica` y `sfx` no vacíos y sus tiempos deben caer dentro de
   `timeline["total"]`.
6. Borrador y vista previa: `python .\pipeline\render.py --proyecto "$P" --escala 0.5`
   y, si quieres revisar solo el arranque, `--hasta 60` (genera
   `<slug>_60s.mp4`). Después ejecuta
   `python "F:\IA en local\estudio_local.py" qa "<vídeo>"
   --width <w> --height <h> --fps <fps> --deep --revision-visual` y mira
   fotogramas de paneles partidos, collages y cambios de escena. No pases al
   final si el QA no queda aprobado.
7. Final 1080p: `python .\pipeline\render.py --proyecto "$P"` (o `--hasta 60`
   para entregar solo los primeros 60 s a 1080p). El propio render valida
   resolución, FPS, duración y audio, y escribe
   `build\final\<slug>_render_report.json` y `<slug>_revision_visual.json`.
8. Comprueba el resultado y resume al usuario la ruta del MP4, duración, si el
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
  panel es mixto (arte + mucho texto) y la línea tiene 2 o 3 paneles, se muestra
  en collage; si quieres verlo más grande, divídelo en el guion en líneas con
  un solo panel. Si una línea heredada quedó con más de 3 paneles, `render.py`
  los muestra en secuencia (máximo 3 por shot) y avisa `editar_proyecto.py`.
- No inicies ni detengas Qwen, Chatterbox ni servidores; si un paso de voz
  requiere Chatterbox, para y pide al usuario que lo genere con Qwen cerrado.

## Edición rápida de un vídeo ya generado

Aplica la **Regla 2.1**: solo se edita la carpeta del proyecto activo que indique
el usuario, con `editar_proyecto.py`/`aplicar_edicion.py`, y se re-ejecuta el QA;
el resto de vídeos (incluidos v1, v2, Player y guiones manuales) es solo lectura.
Si se pide editar un ejemplo, pedir antes permiso explícito.

Cuando el usuario pida corregir o mejorar un capítulo ya renderizado (en
cualquier manga o manhwa):

1. **Localiza** qué suena y qué se ve en ese punto con `estudio-local_inspect_time`
   o `python .\herramientas\donde.py --proyecto "$P" --segundo <T> --json` (o
   `--linea L14`). No leas `paneles_meta.json` completo.
2. **Edita** siempre con `python .\herramientas\editar_proyecto.py` (nunca
   edites `guion.json` ni `proyecto.json` a mano):
   - Línea/paneles/pausa/rótulo: `editar-linea`, `dividir-linea`, `unir-lineas`,
     `reemplazar-nombre`.
   - Configuración/música/SFX: `configurar`, `set-musica`, `add-sfx --en-linea LXX`,
     `remove-sfx`, `desplazar-sfx`.
3. **Re-renderiza** en borrador solo lo afectado:
   `python .\herramientas\aplicar_edicion.py --proyecto "$P" --escala 0.5 --hasta 60`.
4. **Verifica** con `estudio-local_qa` (`deep=true`, `revision_visual=true`).
5. Solo tras aprobar el borrador, lanza
   `python .\herramientas\aplicar_edicion.py --proyecto "$P"` a 1080p.

## Criterios de edición (cualquier manga o manhwa)

- **Ritmo por tipo de escena:**
  - *Acción / pelea:* frases cortas (1.5–2.5 s), `pausa` baja (`0.2`–`0.3`),
    collage de 2 paneles de golpes/reacciones y música `accion`/`tension`.
  - *Drama / flashback:* frases pausadas (3–5 s), `pausa` `0.4`–`0.5`, planos
    únicos (sin collage) y música `emotivo`/`nostalgia`.
  - *Misterio / revelación:* `pausa` `0.5` antes del giro, `sub_drop.wav` o
    `riser.wav` anclado con `en_linea` y música `suspense`/`dramatico`.
- **Regla de oro de collage (máximo 3 paneles):** úsalo solo para acciones
  simultáneas o reacciones paralelas. **Nunca** más de 3 paneles a la vez;
  nunca metas en collage un globo de texto suelto ni un panel sustituto que ya
  salga en la línea siguiente.
- **Paneles de conector (`"ADEMÁS"`, `"MIENTRAS TANTO"`):** no les dediques un
  shot entero; fusiónalos con el panel visual siguiente.
- **Paneles partidos (`PXXX/1`, `PXXX/2`):** lee ambas mitades juntas antes de
  redactar o editar para no confundir el contexto espacial.
- **Primeras apariciones y audio:** añade `"rotulo"` cuando aparezca un
  personaje o lugar clave, y ancla los `sfx` con `en_linea` (y `musica` por
  escenas con `en_linea`/`hasta_linea`) para que no se desincronicen al editar.
- **Ejemplo (Mal vs Bien):**
  - *Mal:* editar `guion.json` a mano dejando un collage `[P005, P006]` donde
    `P006` es texto (que se sustituirá por `P007`) seguido de `L06: [P007]`,
    con una sola pista `accion` para todo el vídeo.
  - *Bien:* usar `editar_proyecto.py` para dejar `L05: [P005]` y `L06: [P007]`
    limpio, añadir `"rotulo"` al protagonista y anclar `sfx` con `--en-linea`.
- **Prompt de lote (`prompts\lote.md`):** exige 3–6 líneas, IDs base existentes,
  nombres canónicos, pausas 0,2–0,5 s según emoción, collage de hasta 3 paneles
  para acción/reacción,
  fusión de texto conector y lectura conjunta de paneles partidos.
- **Glosario persistente:** si existe `glosario_serie.json` junto a la serie,
  respeta `"canonicos"`/`"aliases"` para nombres visibles y `"pronunciacion"`
  para Chatterbox. Nunca escribas variantes distintas dentro del mismo capítulo.

## Reglas

- Todo local: sin APIs de pago, Edge TTS ni servicios externos. No uses
  `shell=True` desde Python; usa `shell=False` (y `npx.cmd`/`npm.cmd` si hace
  falta en Remotion).
- El guion se escribe con `guion_lotes.py`; no se leen hojas completas en el
  chat salvo petición expresa del usuario.
- No borres originales, `paginas/`, `hojas/` ni WAV del usuario.
- Pruebas del módulo: `python -B -m unittest -v test_plan2.py` desde
  `estudio-manga`.
