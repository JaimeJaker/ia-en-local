# estudio-video — videos Manim sincronizados con voz

Toolkit local para que OpenCode + Qwen4 (o cualquier agente) pueda crear videos
infográficos animados como la **Parte 4** del laboratorio de densidades, sin
servicios externos.

La narración se graba aparte; el sistema transcribe, calcula los tiempos y
genera una escena Manim con el entorno configurado en `paths.local.json` o
`IA_MANIM_VENV`. Los proyectos copiados fuera del repositorio pueden usar
`IA_MANIM_VENV` y `IA_MANIM_TOOLS_ROOT`.

## Estructura

```
estudio-video/
├── plantilla/            proyecto nuevo listo para copiar
│   ├── escena.py         esqueleto Manim con helpers y sincronización
│   ├── transcribir.py    recorte + faster-whisper -> alineacion.json
│   ├── render.ps1        render genérico (480p/720p/1080p)
│   ├── manim.cfg         media_dir; render.ps1 añade el ffmpeg portable
│   ├── opencode.jsonc    permisos del proyecto
│   └── guion.txt
├── herramientas/
│   ├── nuevo_proyecto.ps1
│   ├── fotogramas.ps1
│   ├── verificar_mp4.py
│   └── comprobar_alineacion.py
├── generador/
│   ├── historia.json     ejemplo completo (6 bloques)
│   ├── bloques.py        biblioteca de bloques
│   └── generar.py        historia.json -> escena.py
└── ejemplos/parte4/      copia de referencia del video Parte 4
```

## Inicio rápido (ruta recomendada)

```powershell
$repo = $env:IA_LOCAL_ROOT
if (-not $repo) { throw "Configura IA_LOCAL_ROOT con la ruta del repositorio." }
$paths = Get-Content (Join-Path $repo "paths.local.json") -Raw | ConvertFrom-Json
$env:IA_MANIM_VENV = $paths.venv_manim
$py = Join-Path $env:IA_MANIM_VENV "Scripts\python.exe"
$env:PYTHONUTF8 = "1"

# 1. Crear proyecto con el audio
powershell -ExecutionPolicy Bypass -File ".\herramientas\nuevo_proyecto.ps1" `
    -Destino "C:\...\video 5" -Guion "C:\...\guion.wav"

cd "C:\...\video 5"

# 2. Transcribir y comprobar
& $py transcribir.py
& $py "F:\IA en local\estudio-video\herramientas\comprobar_alineacion.py"

# 3. Escribir historia.json (ver generador/historia.json)

# 4. Generar escena y compilar
& $py "F:\IA en local\estudio-video\generador\generar.py" --historia historia.json --salida escena.py
& $py -m py_compile escena.py

# 5. Borrador
powershell -ExecutionPolicy Bypass -File .\render.ps1 -Escena Video -Calidad l -Salida "borrador.mp4"

# 6. Fotogramas para revisar
powershell -ExecutionPolicy Bypass -File "F:\IA en local\estudio-video\herramientas\fotogramas.ps1" `
    -Video "borrador.mp4" -Tiempos "3,8,20,45,70,100,120,136" -Salida "fotogramas"

# 7. Final
powershell -ExecutionPolicy Bypass -File .\render.ps1 -Escena Video -Calidad h -Salida "Parte 5.mp4"
& $py "F:\IA en local\estudio-video\herramientas\verificar_mp4.py" "Parte 5.mp4"
```

Las dependencias Python para Python 3.13 se declaran en
`estudio-video/requirements.txt`; FFmpeg/TinyTeX siguen siendo herramientas
externas. Los scripts dentro del repositorio leen `venv_manim`; al copiar un
proyecto fuera del repositorio, establece también `IA_MANIM_TOOLS_ROOT` si
necesitas TinyTeX.

## Ruta de respaldo (edición manual)

Si el visual no encaja en la biblioteca de bloques:

1. Copia `plantilla/escena.py`.
2. Ajusta las constantes `C_*` con los tiempos de `audios/alineacion.json`.
3. Reutiliza los helpers (`cabecera`, `limpiar`, `check`, `cruz`, `torre`).
4. Mantén las animaciones en 0.3–0.5 s y un método por bloque.

## Bloques disponibles

| Bloque | Para qué sirve |
|---|---|
| `titulo` | Portada con globo, línea y subtítulo |
| `capas` | Torre vectorial con etiquetas de densidad y foto opcional |
| `dos_paneles` | Comparación izquierda/derecha con iconos y sello |
| `tarjetas` | Filas con nombre, detalle y valor |
| `checks` | Conclusiones + panel de mejoras |
| `cierre` | Tarjeta final «Gracias» |

El esquema completo está en la skill global
`~/.config/opencode/skills/video-manim/references/bloques.md`.

## Herramientas de control

- `comprobar_alineacion.py`: cues ordenados, sin solapes y dentro del audio.
- `verificar_mp4.py`: 1920×1080, 30 fps, duración y pista de audio.
- `fotogramas.ps1`: extrae PNG en los tiempos indicados para revisión visual.

## Prueba real con Qwen4 (12/12/2026)

- Clip de 40 s de la Parte 4.
- Qwen4 `IQ2_XS` devolvió un `historia.json` válido en **19,6 s** (462 tokens).
- `generar.py` produjo la escena; el render 480p salió de **40,73 s** con 42
  animaciones y audio AAC.
- Resultado guardado en `ejemplos/prueba-qwen/` (`prueba-qwen-40s.mp4`,
  `historia.json`, `escena.py`).

Esto valida la ruta completa: modelo local → JSON → escena → render → revisión.

## Notas

- **No instala nada**: usa el venv y el ffmpeg ya existentes.
- **No sube archivos**: todo el procesamiento es local.
- **No toca `guion.wav`**: las copias van a `audios/`.
- Si Manim termina con código distinto de 0 pero el MP4 existe, el render es
  válido; comprueba el archivo.
- Los errores típicos están documentados en
  `~/.config/opencode/skills/video-manim/references/problemas.md`.
