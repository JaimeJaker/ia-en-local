# Estudio Manga

Toolkit local para convertir páginas de manga/manhwa en guiones, narración y
vídeos con paneles. Todo el flujo es local: la voz se obtiene con Chatterbox,
con WAV por línea o con una narración completa alineada con faster-whisper.

## Scripts

| Script | Función |
|---|---|
| `herramientas/nuevo_proyecto.py` | Crea la estructura y `proyecto.json`. |
| `herramientas/contratos.py` | Valida los contratos generales de serie, capítulo, escena, línea, memoria y manifiesto. |
| `herramientas/validar_contratos.py` | Comprueba los contratos existentes de un proyecto. |
| `herramientas/memoria.py` | Construye contexto compacto, cierra memoria de capítulo e importa memoria entre capítulos. |
| `herramientas/continuar_capitulo.py` | Crea el capítulo siguiente, hereda solo memoria y contratos de la misma serie, sin copiar assets del anterior. |
| `herramientas/benchmark.py` | Agrega métricas QA y tiempo de render de resúmenes finales bajo una carpeta de series. |
| `herramientas/guion.py` | Valida identidad y estilo del guion, normaliza nombres y aprueba el guion antes de voz. |
| `herramientas/montaje.py` | Valida unidades visuales, repetición, paneles sin arte y un máximo de 3 paneles simultáneos. |
| `herramientas/qa_capitulo.py` | Valida evidencias de QA y registra la revisión humana del borrador antes del final. |
| `herramientas/extraer_cbz.py` | Extrae páginas de CBZ/ZIP con límites de tamaño y cantidad. |
| `herramientas/cortar.py` | Divide páginas o tiras en recortes. |
| `herramientas/paneles.py` | Numera paneles y crea hojas de contacto. |
| `herramientas/guion_lotes.py` | Genera lotes de guion con Qwen4 y valida IDs existentes. |
| `herramientas/fusionar_guion.py` | Fusiona lotes en `guion.json` (1 panel por defecto; hasta 3 simultáneos, sin intro ni «parte»). |
| `herramientas/podar_paneles.py` | Filtrado posterior de paneles sin arte: reduce `paneles.json` y sustituye sus referencias en `guion.json` con copia de seguridad. |
| `herramientas/audio.py` | Construye `narracion.wav` y `build/timeline.json`; admite líneas, narración alineada y Chatterbox local. |
| `pipeline/assets.py` | Crea fondos y primeros planos; filtra paneles sin arte (texto/blanco), parte los altos en subtrozos y genera portada/cierre solo si `titulo_dur`/`cierre_dur` > 0. |
| `pipeline/render.py` | Renderiza borrador/final o vista previa (`--hasta`) con movimientos variados, collages de hasta 3 paneles, secuencias, subtítulos y música/SFX locales con ducking. |
| `herramientas/verificar_mp4.py` | Comprueba resolución, FPS, duración y pista de audio. |

## Ejecución típica

```powershell
python .\herramientas\nuevo_proyecto.py --destino "F:\proyectos\ejemplo"
python .\herramientas\extraer_cbz.py --cbz "F:\manga\capitulo.cbz" --proyecto "F:\proyectos\ejemplo" --limpiar
python .\herramientas\cortar.py --proyecto "F:\proyectos\ejemplo"
python .\herramientas\paneles.py --proyecto "F:\proyectos\ejemplo"
python .\herramientas\guion_lotes.py --proyecto "F:\proyectos\ejemplo"
python .\herramientas\fusionar_guion.py --proyecto "F:\proyectos\ejemplo"
python .\herramientas\validar_contratos.py --proyecto "F:\proyectos\ejemplo"
python .\herramientas\audio.py --proyecto "F:\proyectos\ejemplo" --modo chatterbox
python .\pipeline\assets.py --proyecto "F:\proyectos\ejemplo"
python .\herramientas\audio_ambiente.py --proyecto "F:\proyectos\ejemplo" --por-escenas --escribir
python .\pipeline\render.py --proyecto "F:\proyectos\ejemplo" --escala 0.5
python .\herramientas\qa_capitulo.py aprobar-borrador --proyecto "F:\proyectos\ejemplo" --confirmar-visual
python .\pipeline\render.py --proyecto "F:\proyectos\ejemplo"
python .\pipeline\render.py --proyecto "F:\proyectos\ejemplo" --hasta 60
```

## Validación de montaje

```powershell
python .\herramientas\montaje.py --proyecto "F:\proyectos\ejemplo"
python .\herramientas\verificar_aceptacion.py --proyecto "F:\proyectos\ejemplo"
```

El montaje permite de uno a tres paneles simultáneos por línea. Un panel es la
opción predeterminada; varios solo se usan para una acción/reacción simultánea
real. Cuatro o más referencias se rechazan en el guion aprobado y, si llegan a
un timeline legado, el render las distribuye en grupos secuenciales de hasta
tres. Los paneles altos se mantienen como subtrozos secuenciales y los paneles
sin arte no pueden aparecer en el timeline. La repetición visual se informa
como aviso para confirmar que aporta una expresión, reacción o acción nueva.

## Memoria entre capítulos

Cada proyecto mantiene `memoria.json` con tres niveles:

- memoria corta: últimas líneas y personaje activo;
- memoria de capítulo: personajes, revelaciones, decisiones y estado final;
- memoria de serie: hechos confirmados, hilos abiertos y arcos.

Comandos generales:

```powershell
python .\herramientas\memoria.py contexto --proyecto "F:\proyectos\ejemplo"
python .\herramientas\memoria.py cerrar --proyecto "F:\proyectos\ejemplo"
python .\herramientas\memoria.py importar --desde "F:\proyectos\serie\capitulo-12" --proyecto "F:\proyectos\serie\capitulo-13"
python .\herramientas\validar_contratos.py --proyecto "F:\proyectos\ejemplo"
```

`guion_lotes.py` incorpora el contexto compacto y actualizado a nuevas hojas.
El comando `cerrar` resume el guion actual sin inventar hechos: conserva personajes,
líneas confirmadas, revelaciones explícitas y amenazas presentes en los datos.
`memoria.py importar` rechaza series distintas y memorias cuyo campo `serie`
no coincide; no relabela ni mezcla hechos de otra obra.

## Escalado a varios capítulos y series

Organiza los proyectos por serie y capítulo. Antes de continuar, cierra la
memoria del capítulo terminado; luego crea el siguiente desde su carpeta:

```powershell
python .\herramientas\memoria.py cerrar --proyecto "F:\proyectos\Serie A\Capitulo 1"
python .\herramientas\continuar_capitulo.py --desde "F:\proyectos\Serie A\Capitulo 1" --destino "F:\proyectos\Serie A\Capitulo 2"
```

`continuar_capitulo.py` conserva la configuración y los contratos de la serie,
importa su memoria, incrementa el capítulo y limpia música/SFX anclados al
timeline anterior. No copia páginas, cortes, guion ni voz. En capítulos nuevos,
las hojas de contacto y los lotes vuelven a generarse desde sus propias páginas.
Si el capítulo anterior tiene manifiesto, exige que su final y resumen QA estén
correctos antes de continuar.

Los lotes de guion son reanudables por hoja; los JSON válidos se omiten en la
repetición. Para procesar un rango:

```powershell
python .\herramientas\guion_lotes.py --proyecto "F:\proyectos\Serie A\Capitulo 2" --desde 3 --hasta 6
```

Para una corrección local, revisa primero el plan de actualización parcial:

```powershell
python .\herramientas\aplicar_edicion.py --proyecto "F:\proyectos\Serie A\Capitulo 2" --dry-run --json
```

El render invalida la aprobación humana del borrador si cambian las fuentes,
el guion, el timeline o los assets. Para comparar resultados de capítulos y
series a partir de sus resúmenes finales:

```powershell
python .\herramientas\benchmark.py --raiz "F:\proyectos" --salida "F:\proyectos\benchmark.json"
```

El benchmark resume duración, estados y porcentaje de QA técnico aprobado,
hallazgos por capítulo, tramos visuales, música/SFX, tiempo de render y factor
de tiempo real (`tiempo_render_s / duracion_s`); solo lee los
`*_resumen_qa.json` existentes. Los objetivos de rendimiento se calibran cuando
haya al menos tres capítulos finales comparables; el QA técnico aprobado sigue
siendo una puerta obligatoria, no un promedio que compense un capítulo fallido.

## Validación y aprobación del guion

```powershell
python .\herramientas\guion.py validar --proyecto "F:\proyectos\ejemplo"
python .\herramientas\guion.py aprobar --proyecto "F:\proyectos\ejemplo"
```

La aprobación guarda una huella del `guion.json` en `manifiesto.json`. `audio.py`
rechaza continuar si el guion cambió después de aprobarlo. Los proyectos creados
sin manifiesto conservan compatibilidad temporal.

Para un proyecto sin servicios externos, ejecuta `guion_lotes.py` contra un
servidor local compatible con OpenAI y prepara voz localmente (`--modo lineas`,
`--modo chatterbox` o `--modo narracion` con el modelo faster-whisper local).
`--modo edge` está retirado y termina con un error explícito: no se usa Edge TTS
ni ningún servicio online de voz.

`audio.py` convierte las fuentes a WAV mono PCM 16-bit/48 kHz, reporta los WAV
que no puede leer y rechaza líneas con menos de 1,5 segundos de voz útil después
del recorte de silencios. En modo narración aplica el mismo mínimo a cada tramo
alineado del timeline. Los WAV originales no se modifican.

`guion_lotes.py` procesa una hoja de contacto por petición y reanuda sin repetir
lotes válidos; puede ejecutarse por bloques con `--desde`/`--hasta`. Si las
hojas son grandes (más de ~1,5 MP), `--max-px 1200000` las redimensiona en
memoria antes de enviarlas, sin modificar los JPG de `hojas/`. Para respuestas
de 3–6 líneas basta `--max-tokens 700`. Por defecto usa el proxy local de
OpenCode en `127.0.0.1:8082`, que mantiene el servidor activo mientras procesa
cada hoja. Si arrancas `run_server.ps1` manualmente sin proxy, indica
`--url http://127.0.0.1:8080/v1/chat/completions`.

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
  "titulo_dur": 0.0,
  "cierre_dur": 0.0,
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

Cada línea de `guion.json` admite `texto`, `paneles` (1 ID por defecto; hasta 3
solo si son acción/reacción simultánea real), `pausa` (0,2–0,5 s) y,
opcionalmente, `rotulo` o `caption` con el nombre del personaje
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
    { "en_linea": "L04", "archivo": "impact_punch_001.wav", "volumen": 0.16 },
    { "frame": 90, "archivo": "impact.wav" }
  ],
  "musica": [
    { "situacion": "suspense", "en_linea": "L01", "hasta_linea": "L08" },
    { "situacion": "accion", "en_linea": "L09", "hasta_linea": "L15" }
  ]
}
```

- `sfx`: lista de efectos con `en_linea` (y `offset` opcional), `en` (segundos)
  o `frame`, más `archivo` y `volumen` opcional (0–1). Si el nombre es simple
  se busca en `sfx-locales\wav\`; también vale una ruta relativa al proyecto o
  absoluta. Sin `volumen` se usa el `volumen_sugerido` de
  `sfx-locales\catalogo.json`. Los SFX automáticos solo se proponen cuando el
  texto describe una acción acústica concreta; una mera mención de un objeto o
  emoción no añade un efecto. La propuesta se ancla al ID de línea y limita el
  volumen a 0.12–0.18 porque coincide con voz. Las referencias de línea
  inexistentes detienen el render, en vez de omitirse.
- `musica`: objeto con `archivo` o `situacion` (elegida del catálogo local
  `musica-fondo\catalogo.json`), o lista de segmentos por escena con
  `en_linea`/`hasta_linea`. La opción `--por-escenas` propone segmentos
  continuos por líneas y elige pistas locales según el ánimo de cada escena.
  Cada segmento acepta `volumen` 0–1, `entrada`, `salida` y `bucle`. Se aplica
  ducking con `sidechaincompress` usando la narración como señal de control y
  fundidos de entrada/salida.
- Compatibilidad: `"musica": "musica/bgm.mp3"` con `"musica_db": -22` sigue
  funcionando como antes (ruta relativa al proyecto, sin fundidos).
- El resultado se mezcla con `amix` en un único pase de FFmpeg; no se descarga
  audio ni se usan URLs externas. La mezcla pasa por `alimiter` con
  `level=disabled` y límite 0,89 (≈ -1 dBFS) para que la suma de voz, música y
  SFX no sature al codificar en AAC.
- `herramientas\audio_ambiente.py --proyecto RUTA --por-escenas` propone
  música por escenas y SFX de acción separados al menos 12 segundos; sin
  `--escribir` solo imprime el JSON y con `--escribir` actualiza `proyecto.json`
  conservando lo existente (`--forzar` lo sustituye). Añade `--revisar` para
  comprobar cobertura continua, IDs de línea, separación y niveles de mezcla
  antes del render.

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
- `herramientas\podar_paneles.py --proyecto RUTA` hace el **filtrado posterior**
  una vez revisado `guion.json`: sustituye las referencias a paneles sin arte
  por su `sustituto` útil o el vecino útil (sin repetir paneles de líneas
  contiguas), deja `paneles.json` solo con los paneles con arte anotados con
  `util`/`tipo`, guarda `guion.json.bak` y `paneles.json.bak` y escribe
  `build/paneles_podados.json`; `--dry-run` solo informa. Acepta `--guion`.
- Collages: de 2 o 3 paneles simultáneos, como tarjetas redondeadas sobre
  fondo desenfocado global, con entrada escalonada (fade + deslizamiento) y sin
  forzar la imagen a pantalla completa. Si un timeline legado llega con 4 o más
  paneles en una línea, `render.py` los reparte en shots secuenciales de máximo
  3 dentro del tiempo de la línea. La animación de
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
- Portada y cierre: por defecto `titulo_dur` y `cierre_dur` son `0` (sin intro
  ni cierre) y `_titulo.png`/`_cierre.png` solo se generan si son > 0. Con
  cierre, `siguiente` es «CAPÍTULO N+1» (nunca «Parte N»). Con
  `"titulo_dur": 0` la primera línea empieza en `inicio = 0`.
- Vista previa: `render.py --hasta 60` trabaja sobre una copia recortada de la
  timeline (no modifica `build/timeline.json`), ajusta `total`/`cierre`/`cues`,
  renderiza solo los shots hasta el corte, añade `-t total` al mux y nombra la
  salida `<slug>_60s.mp4` salvo `--salida`.
- Para evitar huecos largos entre frases (y en el título/cierre), añade siempre
  `musica` de fondo y `sfx` en escenas clave; la música lleva ducking con la voz.
- La firma de caché de cada shot (`render_revision: 5`) incluye los archivos
  usados, los metadatos de todos los paneles del shot, el layout y los
  parámetros de render; si algo cambia solo se regenera lo afectado.

## QA profundo y revisión visual automática

`render.py --escala 0.5` guarda el borrador en `build/borrador/`; el render a
resolución completa se guarda en `build/final/`. Las vistas `--hasta` se aíslan
en `build/preview/` y no sustituyen ni el borrador ni el final.

Cada render ejecuta QA profundo (`blackdetect`, `freezedetect`,
`silencedetect`, `ebur128`) y después una revisión visual automática de solo los
tramos sospechosos: pantallas negras, congelamientos, silencios, volumen
anómalo y cortes muy juntos o en ráfaga. No analiza el vídeo completo.

- En cada etapa se guardan el MP4, `_render_report.json` y
  `_revision_visual.json` en su carpeta; el final incluye además
  `_resumen_qa.json`.
- Ningún render final de un proyecto con `manifiesto.json` se permite hasta
  aprobar el borrador. Primero revisa el MP4 de `build/borrador/`, su informe y
  las hojas de contacto. Después registra esa decisión explícita:
  ```powershell
  python .\herramientas\qa_capitulo.py aprobar-borrador --proyecto "F:\proyectos\ejemplo" --confirmar-visual
  ```
  El comando verifica QA profundo, referencias, montaje, música y SFX; guarda
  huellas de los archivos revisados. Si cambia el borrador o sus informes,
  vuelve a requerir aprobación. Proyectos antiguos sin manifiesto conservan
  compatibilidad y no tienen esta puerta automática.
- Se guarda `<slug>_revision_visual.json` junto al vídeo de cada etapa y carpetas
  `<slug>_revision_visual/T01/` con fotogramas fechados y `hoja_contacto.jpg`.
- Cada tramo se consulta con `video_detail` del MCP local `video-vision` (máximo
  5 minutos por llamada; los tramos se fusionan, recortan y dividen si hace
  falta). Si `video-vision` no está disponible, se extraen fotogramas con
  FFmpeg y se indica `origen: "ffmpeg"` en el informe.
- El detector visual no representa aprobación humana: si no hay intervalos
  sospechosos el estado es `sin_intervalos_sospechosos`; si falla la revisión
  se avisa sin ocultar los hallazgos técnicos. La revisión humana del borrador
  sigue siendo obligatoria para habilitar el final.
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
