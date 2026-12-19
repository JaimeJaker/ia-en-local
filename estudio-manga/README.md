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
| `pipeline/assets.py` | Crea fondos y primeros planos. |
| `pipeline/render.py` | Renderiza el borrador/final con Ken Burns, subtítulos y música opcional con ducking. |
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
python .\pipeline\render.py --proyecto "F:\proyectos\ejemplo" --escala 0.5
```

Para un proyecto sin servicios externos, ejecuta `guion_lotes.py` contra un
servidor local compatible con OpenAI y prepara voz localmente (`--modo lineas`,
`--modo chatterbox` o `--modo narracion` con el modelo faster-whisper local).
`--modo edge` está retirado y termina con un error explícito: no se usa Edge TTS
ni ningún servicio online de voz.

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
