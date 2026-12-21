# Estudio Manga

Toolkit local para convertir páginas de manga/manhwa en guiones, narración y
vídeos con paneles. Todo el flujo es local: la voz se obtiene con Chatterbox,
con WAV por línea o con una narración completa alineada con faster-whisper.

## Scripts

| Script | Función |
|---|---|
| `herramientas/nuevo_proyecto.py` | Crea la estructura y `proyecto.json`. |
| `herramientas/extraer_cbz.py` | Extrae páginas de CBZ/ZIP con límites de tamaño y cantidad. |
| `herramientas/cortar.py` | Divide páginas o tiras en recortes. |
| `herramientas/paneles.py` | Numera paneles y crea hojas de contacto. |
| `herramientas/guion_lotes.py` | Genera lotes de guion con Qwen4 y valida IDs existentes. |
| `herramientas/fusionar_guion.py` | Fusiona lotes en `guion.json`. |
| `herramientas/audio.py` | Construye `narracion.wav` y `build/timeline.json`; admite líneas, narración alineada y Chatterbox local. |
| `pipeline/assets.py` | Crea fondos y primeros planos; filtra paneles sin arte (texto/blanco), parte los altos en subtrozos y genera portada/cierre solo si `titulo_dur`/`cierre_dur` > 0. |
| `pipeline/render.py` | Renderiza borrador/final o vista previa (`--hasta`) con movimientos variados, collage de 2–4 paneles, subtítulos y música/SFX locales con ducking. |
| `herramientas/verificar_mp4.py` | Comprueba resolución, FPS, duración y pista de audio. |

## Ejecución típica

```powershell
python .\herramientas\nuevo_proyecto.py --destino "F:\proyectos\ejemplo"
python .\herramientas\extraer_cbz.py --cbz "F:\manga\capitulo.cbz" --proyecto "F:\proyectos\ejemplo" --limpiar
python .\herramientas\cortar.py --proyecto "F:\proyectos\ejemplo"
python .\herramientas\paneles.py --proyecto "F:\proyectos\ejemplo"
python .\herramientas\guion_lotes.py --proyecto "F:\proyectos\ejemplo"
python .\herramientas\fusionar_guion.py --proyecto "F:\proyectos\ejemplo"
python .\herramientas\audio.py --proyecto "F:\proyectos\ejemplo" --modo chatterbox
python .\pipeline\assets.py --proyecto "F:\proyectos\ejemplo"
python .\herramientas\audio_ambiente.py --proyecto "F:\proyectos\ejemplo" --escribir
python .\pipeline\render.py --proyecto "F:\proyectos\ejemplo" --escala 0.5
python .\pipeline\render.py --proyecto "F:\proyectos\ejemplo" --hasta 60
```

Para un proyecto sin servicios externos, ejecuta `guion_lotes.py` contra un
servidor local compatible con OpenAI y prepara voz localmente (`--modo lineas`,
`--modo chatterbox` o `--modo narracion` con el modelo faster-whisper local).
`--modo edge` está retirado y termina con un error explícito: no se usa Edge TTS
ni ningún servicio online de voz.

`guion_lotes.py` procesa una hoja de contacto por petición y reanuda sin repetir
lotes válidos; puede ejecutarse por bloques con `--desde`/`--hasta`. Si las
hojas son grandes (más de ~1,5 MP), `--max-px 1200000` las redimensiona en
memoria antes de enviarlas, sin modificar los JPG de `hojas/`. Para respuestas
de 3–6 líneas basta `--max-tokens 700`.

`extraer_cbz.py` limita por defecto la extracción a 2 GiB y 10 000 páginas.
`--limpiar` reemplaza las imágenes que ya haya en `paginas/`; sin esa opción,
las conserva. Revisa las imágenes `revision/cortes_*.png` antes de continuar:
las páginas normales se separan por gutters globales y las tiras largas por
bandas vacías. Para layouts irregulares, crea `paneles_manual.json` en el
proyecto con cajas `[x0, y0, x1, y1]` por archivo, por ejemplo:

```json
{
  "001.jpg": [[0, 0, 800, 600], [0, 600, 800, 1200]]
}
```

La dirección de lectura predeterminada es `rtl`; se puede cambiar en
`proyecto.json` a `"direccion_lectura": "ltr"` o por ejecución con
`cortar.py --direccion-lectura ltr`. Los IDs que el modelo puede usar se
limitan a los paneles de cada hoja de contacto.

## Voz Chatterbox

`proyecto.json` admite las claves opcionales:

```json
{
  "voz_chatterbox": "Voz integrada",
  "perfil_voz": "Neutral",
  "usar_director": false,
  "direccion_lectura": "rtl",
  "whisper_model_path": "F:\\modelos\\faster-whisper-small",
  "whisper_device": "cpu",
  "whisper_compute_type": "int8",
  "encuadre": "contain",
  "recortar_silencios": true,
  "limpiar_voz": true,
  "filtro_voz": "",
  "titulo_dur": 4.0,
  "cierre_dur": 4.5,
  "musica": "musica/bgm.mp3",
  "musica_db": -22
}
```

El modo `audio.py --modo narracion` solo carga un modelo faster-whisper ya
descargado en `whisper_model_path` y trabaja sin descargar modelos. Al renderizar,
se escribe un informe `_render_report.json`; cualquier discrepancia de QA
(resolución, FPS, audio o duración fuera de un fotograma) hace que el comando
termine con error. `--burn` intenta incrustar subtítulos si FFmpeg incluye
libass; los archivos `.srt` y `.ass` se generan siempre.

## Guion, paneles y rótulos

Cada línea de `guion.json` admite `texto`, `paneles` (de 1 a 4 IDs), `pausa`
(0,2–0,8 s) y, opcionalmente, `rotulo` o `caption` con el nombre del personaje
(hasta 64 caracteres). El rótulo se dibuja con Pillow sobre el panel con fondo
oscuro semitransparente, texto amarillo `#FFD93D` por defecto y borde; también
acepta un objeto `{"texto": "Heo Seol-Jin", "color": "#FFD93D", "posicion":
"inferior_izquierda", "tamano": 0.055}`. Las posiciones válidas son
`inferior_izquierda`, `inferior_derecha`, `superior_izquierda` y
`superior_derecha`. Los guiones generados por lotes pueden incluir `rotulo` y
`fusionar_guion.py` lo conserva; `audio.py` lo copia a `timeline.json`.

## SFX y música locales

`proyecto.json` admite las claves opcionales `sfx` y `musica`:

```json
{
  "sfx": [
    { "en": 1.25, "archivo": "whoosh.wav", "volumen": 0.25 },
    { "frame": 90, "archivo": "impact.wav" }
  ],
  "musica": {
    "situacion": "suspense",
    "volumen": 0.12,
    "entrada": 0.5,
    "salida": 0.75,
    "bucle": true
  }
}
```

- `sfx`: lista de efectos con `en` (segundos) o `frame`, `archivo` y `volumen`
  opcional (0–1). Si el nombre es simple se busca en `sfx-locales\wav\`; también
  vale una ruta relativa al proyecto o absoluta. Sin `volumen` se usa el
  `volumen_sugerido` de `sfx-locales\catalogo.json`. Cada efecto se mezcla con
  retardo exacto; los que no existan o caigan tras el final se omiten con aviso.
- `musica`: objeto con `archivo` o `situacion` (elegida del catálogo local
  `musica-fondo\catalogo.json`), `volumen` 0–1 o `volumen_db` en dB, `entrada`,
  `salida` y `bucle`. Se aplica ducking con `sidechaincompress` usando la
  narración como señal de control y fundidos de entrada/salida.
- Compatibilidad: `"musica": "musica/bgm.mp3"` con `"musica_db": -22` sigue
  funcionando como antes (ruta relativa al proyecto, sin fundidos).
- El resultado se mezcla con `amix` en un único pase de FFmpeg; no se descarga
  audio ni se usan URLs externas. La mezcla pasa por `alimiter` con
  `level=disabled` y límite 0,89 (≈ -1 dBFS) para que la suma de voz, música y
  SFX no sature al codificar en AAC.
- `herramientas\audio_ambiente.py --proyecto RUTA` propone la música (por las
  palabras del guion o `--situacion`) y reparte SFX de escena con separación
  mínima; sin `--escribir` solo imprime el JSON y con `--escribir` actualiza
  `proyecto.json` conservando lo existente (`--forzar` lo sustituye). Es el
  camino recomendado para que el modelo local aplique música/SFX sin editar a
  mano.

## Encuadre, márgenes y silencios

- `pipeline/assets.py` recorta los márgenes blancos de cada corte antes de
  escalar. Con `"encuadre": "contain"` (predeterminado) el primer plano se
  escala para caber completo en el cuadro (hasta 2×) y los lados libres se
  rellenan con el fondo desenfocado; nunca se recorta la imagen. Con
  `"encuadre": "ancho"` se recupera el recorte vertical clásico por `fg_ancho`.
  Si cambias `assets.py` o el proyecto, vuelve a ejecutarlo antes de renderizar.
- Clasificación de paneles: `assets.py` calcula `mid`, `croma`, `tinta`, `util`
  y `tipo` (`arte`, `texto`, `blanco`) por panel. Los paneles sin arte quedan
  `util: false` con un `sustituto` vecino útil; `render.py` los sustituye y
  deduplica la línea. Los paneles muy altos (h/w > 2,2) se dividen en `partes`
  (`P003_1`, `P003_2`…) buscando bandas uniformes o bordes de escena; en una
  línea de un solo panel se muestran en secuencia con reparto proporcional.
- Collages: las líneas con 2–4 paneles se muestran a la vez como tarjetas
  redondeadas sobre fondo desenfocado global, con entrada escalonada (fade +
  deslizamiento) y sin forzar la imagen a pantalla completa. La animación de
  cada panel es determinista (`md5(pid|idx)`) y varía entre `zoom_in`,
  `zoom_out`, `pan_der`, `pan_izq`, `pan_abajo`, `pan_arriba`, `diag_ab` y
  `diag_ba`; `render.py` usa `zoompan` sobre una base compuesta con Pillow y
  limpia los PNG temporales.
- `audio.py` recorta en memoria el silencio inicial y final de cada WAV antes de
  montar `narracion.wav` y `timeline.json`; los WAV originales no se tocan. Se
  desactiva con `"recortar_silencios": false`.
- Limpieza de voz: `audio.py` aplica por defecto un de-esser suave
  (`deesser=i=0.55:m=0.5:f=0.5`) a los WAV convertidos para quitar sibilancias
  agudas. Se desactiva con `"limpiar_voz": false`; `"filtro_voz"` permite una
  cadena FFmpeg a medida (por ejemplo `highpass=f=80,deesser=i=0.55:m=0.5:f=0.5`).
  La marca `build/voice/.filtro_voz` hace que solo se reconvierta si cambia el
  filtro.
- Portada y cierre: `_titulo.png` solo se genera si `titulo_dur` > 0 y
  `_cierre.png` si `cierre_dur` > 0. Con `"titulo_dur": 0` la primera línea
  empieza en `inicio = 0`.
- Vista previa: `render.py --hasta 60` trabaja sobre una copia recortada de la
  timeline (no modifica `build/timeline.json`), ajusta `total`/`cierre`/`cues`,
  renderiza solo los shots hasta el corte, añade `-t total` al mux y nombra la
  salida `<slug>_60s.mp4` salvo `--salida`.
- Para evitar huecos largos entre frases (y en el título/cierre), añade siempre
  `musica` de fondo y `sfx` en escenas clave; la música lleva ducking con la voz.
- La firma de caché de cada shot (`render_revision: 3`) incluye los archivos
  usados, los metadatos de todos los paneles del shot, el layout y los
  parámetros de render; si algo cambia solo se regenera lo afectado.

## QA profundo y revisión visual automática

`render.py` ejecuta tras el render un QA profundo (`blackdetect`, `freezedetect`,
`silencedetect`, `ebur128`) y después una revisión visual automática de solo los
tramos sospechosos: pantallas negras, congelamientos, silencios, volumen
anómalo y cortes muy juntos o en ráfaga. No analiza el vídeo completo.

- Se guarda `<slug>_revision_visual.json` junto al vídeo final y carpetas
  `<slug>_revision_visual/T01/` con fotogramas fechados y `hoja_contacto.jpg`.
- Cada tramo se consulta con `video_detail` del MCP local `video-vision` (máximo
  5 minutos por llamada; los tramos se fusionan, recortan y dividen si hace
  falta). Si `video-vision` no está disponible, se extraen fotogramas con
  FFmpeg y se indica `origen: "ffmpeg"` en el informe.
- La revisión no invalida el render objetivo: si no hay intervalos sospechosos
  el estado es `sin_intervalos_sospechosos`; si falla la revisión se avisa sin
  ocultar los hallazgos del QA.
- También se puede lanzar a mano:
  ```powershell
  python .\estudio_local.py revision-visual "F:\ruta\borrador.mp4" --salida "F:\ruta\revision.json"
  python .\estudio_local.py qa "F:\ruta\borrador.mp4" --width 1920 --height 1080 --fps 30 --deep --revision-visual
  ```
  Usa `--sin-mcp` para forzar la extracción directa con FFmpeg.

## Pruebas

Dependencia Python directa:

```powershell
python -m pip install -r requirements.txt
```

FFmpeg/FFprobe siguen siendo ejecutables del sistema y se resuelven mediante
`compartido`; OCR/Tesseract no es requisito para el pipeline manga.

```powershell
python -m unittest estudio-manga.test_plan2 -v
```

La suite incluye fixtures de gutters, guiones y caché, más un render pequeño
real con FFmpeg/FFprobe cuando ambas herramientas están disponibles.
