# Flujo recomendado para usar el estudio local

El proyecto usa dos modelos y varias herramientas locales. Para evitar conflictos
de memoria, los lanzadores deben usarse por fases y no mantener Qwen4 y
Chatterbox cargados a la vez.

## Lanzadores principales

| Acción | Lanzador |
|---|---|
| Cargar Qwen4 y usar OpenCode | `Cargar Qwen4.bat` |
| Abrir la interfaz de voz | `voz-tts\GeneradorDeVoz.bat` |

`Cargar Qwen4.bat` abre una consola que mantiene el proxy y el modelo activos.
Ciérrala al terminar la fase de texto o revisión. `GeneradorDeVoz.bat` mantiene
la interfaz en `http://127.0.0.1:7860`; ciérrala al terminar la generación de
voz para liberar su modelo de VRAM.

## Flujo general

```text
Diagnóstico
  -> Preparar proyecto
  -> Escribir guion con Qwen4
  -> Cerrar Qwen4
  -> Generar narración con Voz TTS
  -> Cerrar Voz TTS
  -> Renderizar manga o Manim
  -> Abrir Qwen4
  -> Revisar el borrador
  -> Corregir
  -> Renderizar la versión final
  -> Comprobar el MP4
```

No se debe pasar directamente de guion a render final sin una revisión del
borrador.

## Antes de empezar

Desde PowerShell, en la raíz:

```powershell
cd "F:\IA en local"
python .\estudio_local.py diagnose
```

Comprueba FFmpeg, FFprobe, GPU, disco y Tesseract. Crea un manifiesto opcional
para el proyecto:

```powershell
python .\estudio_local.py init --type manga --source "F:\proyectos\capitulo" --output "F:\proyectos\capitulo"
```

Tipos disponibles: `manga`, `video`, `voice` y `analysis`.

Para ejecutar el pipeline por etapas sin repetir trabajo ya terminado:

```powershell
python .\estudio_local.py run "F:\proyectos\capitulo" --type manga --source "F:\proyectos\capitulo"
python .\estudio_local.py run "F:\proyectos\capitulo" --dry-run
```

`run` salta los pasos `done` con artefactos vigentes, repite los que faltan o
cambiaron y registra los artefactos del plan; `--plan plan.json` permite un plan
propio y `--force`/`--keep-going` controlan repetición y fallos. Antes de
arrancar o cambiar de modelo, `status-runtime` muestra puertos, procesos, GPU y
recomendación; los lanzadores de Qwen y voz ya llaman a `guard_model.ps1`
(`estudio_local.py guard qwen|tts|whisper`), que bloquea el arranque si el
modelo contrario está activo o la reserva GPU pertenece a otro consumidor.

## Fase 1: guion y planificación

1. Ejecuta `Cargar Qwen4.bat`.
2. Espera a que aparezca el mensaje de Qwen4 listo.
3. Abre OpenCode y trabaja con `local/qwen4`.
4. Indica al agente una ruta explícita del proyecto o los archivos fuente.
5. Genera o corrige:
   - `guion.json` para manga;
   - `historia.json` para Manim;
   - texto de narración para voz.
6. Guarda los archivos fuente antes de cambiar de modelo.

Comandos útiles:

```text
/crear-manga "F:\ruta\proyecto"
/crear-voz "F:\ruta\narración.txt" "F:\ruta\proyecto\voz"
/estado-proyecto "F:\ruta\proyecto"
/watch-video "F:\ruta\video.mp4"
/revisar-render "F:\ruta\borrador.mp4" "F:\ruta\guion.json"
```

No uses rutas recursivas como sustituto de la ruta explícita.

## Fase 2: sintetizar la voz

1. Cierra la consola de `Cargar Qwen4.bat`.
2. Comprueba con `python .\estudio_local.py status-runtime` que los puertos
   8082/8080 y el modelo ya se hayan liberado; `GeneradorDeVoz.bat` aplica
   igualmente la guarda y no arranca si Qwen sigue activo.
3. Ejecuta `voz-tts\GeneradorDeVoz.bat`.
4. Abre `http://127.0.0.1:7860`.
5. Elige voz y perfil.
6. Genera las líneas o usa el modo por lotes.
7. Conserva el texto y los parámetros usados.

Para textos largos con cambios emocionales, activa **Detectar emociones
automáticamente** y usa **Analizar emociones (solo vista previa)** antes de
generar. Puedes revisar el JSON con los segmentos, emociones, hablantes e
intensidades sin crear todavía ningún WAV.

También puedes elegir **Automático** directamente en:

- **Perfil emocional / narrativo**
- **Estilo de narración**

Para lotes desde terminal:

```powershell
$py = "<venv-voz>\Scripts\python.exe"  # venv_dir de voz-tts\config.local.json
& $py -B ".\voz-tts\batch_tts.py" `
  --guion "F:\ruta\guion.json" `
  --salida-dir "F:\ruta\voz" `
  --voz "Voz integrada" `
  --perfil Neutral `
  --reanudar
```

El audio generado queda en la carpeta `voz/` o `salidas/` del proyecto. Si una
línea falla, ejecuta otra vez con `--reanudar` para conservar los WAV válidos.

Al terminar la fase de voz:

1. Cierra la interfaz o la consola de `GeneradorDeVoz.bat`.
2. Comprueba que ya no uses el puerto 7860.
3. Continúa con el render.

## Fase 3A: crear un resumen manga

Secuencia manual:

```powershell
cd "F:\IA en local\estudio-manga"

python .\herramientas\nuevo_proyecto.py --destino "F:\proyectos\ejemplo" --cbz "F:\cbz\capitulo.cbz"
python .\herramientas\paneles.py --proyecto "F:\proyectos\ejemplo"
python .\herramientas\guion_lotes.py --proyecto "F:\proyectos\ejemplo"
python .\herramientas\fusionar_guion.py --proyecto "F:\proyectos\ejemplo"
python .\herramientas\audio.py --proyecto "F:\proyectos\ejemplo" --modo chatterbox
python .\pipeline\assets.py --proyecto "F:\proyectos\ejemplo"
python .\pipeline\render.py --proyecto "F:\proyectos\ejemplo" --escala 0.5
```

El resultado principal aparece en `build/final/`.

El orden correcto es:

```text
CBZ
  -> páginas
  -> paneles
  -> guion
  -> WAV
  -> timeline
  -> assets
  -> borrador
```

## Fase 3B: crear un vídeo Manim

1. Graba o genera el WAV de la narración.
2. Escribe `historia.json` con los tiempos y bloques.
3. Genera `escena.py`:

```powershell
cd "F:\IA en local\estudio-video"
python .\generador\generar.py --historia historia.json --salida escena.py --clase Video
```

4. Compila la escena.
5. Renderiza un borrador a 480p.
6. Extrae fotogramas y revisa encuadre, texto y tiempos.
7. Corrige `historia.json` o `escena.py`.
8. Renderiza el final a 1080p30.

No editas directamente los tiempos generados si puedes volver a producirlos desde
`historia.json`.

## Fase 4: revisar con visión

Después del borrador:

1. Ejecuta de nuevo `Cargar Qwen4.bat`.
2. Usa `/revisar-render` con una ruta `.mp4` explícita.
3. Revisa:
   - resolución y FPS;
   - pista de audio;
   - texto dentro del encuadre;
   - pantallas negras inesperadas;
   - congelamientos largos;
   - relación entre narración y paneles;
   - cortes y intervalos problemáticos.

Ejemplo:

```text
/revisar-render "F:\proyectos\ejemplo\build\final\ejemplo.mp4" "F:\proyectos\ejemplo\guion.json"
```

Usa `video_detail` solo en intervalos concretos y `video_analyze` para el
panorama general.

## Fase 5: corregir y publicar

Corrige el origen, no solo el render:

- texto → `guion.json` o `historia.json`;
- tiempos → timeline o alineación;
- voz → perfil, semilla o WAV;
- paneles → hojas/paneles originales;
- animación → escena o bloques Manim.

Después vuelve a renderizar y ejecuta el QA final:

```powershell
cd "F:\IA en local"
python .\estudio_local.py qa "F:\ruta\render_final.mp4" --width 1920 --height 1080 --fps 30
```

Para añadir el QA profundo con FFmpeg (pantallas negras, congelamientos,
silencios y volumen), agrega `--deep`:

```powershell
python .\estudio_local.py qa "F:\ruta\render_final.mp4" --width 1920 --height 1080 --fps 30 --deep
```

Para revisar además, de forma automática, solo los tramos sospechosos (no el
vídeo completo) con `video_detail` de `video-vision` o, si no está disponible,
con FFmpeg, y guardar el informe y las hojas de contacto:

```powershell
python .\estudio_local.py qa "F:\ruta\render_final.mp4" --width 1920 --height 1080 --fps 30 --deep --revision-visual
python .\estudio_local.py revision-visual "F:\ruta\borrador.mp4" --salida "F:\ruta\revision_visual.json"
```

Cada consulta a `video_detail` respeta el máximo de 5 minutos; los tramos se
fusionan, recortan y dividen. `estudio-manga\pipeline\render.py` ya lanza este
QA profundo y la revisión visual automática tras cada render, con informe
`<slug>_render_report.json` y `<slug>_revision_visual.json`.

Conserva estos archivos:

- fuente original;
- guion;
- timeline o alineación;
- manifiesto;
- perfil y voz utilizados;
- borrador;
- informe de revisión;
- render final;
- subtítulos.

## Reglas para no perder estabilidad

1. Una sola carga pesada a la vez: Qwen4, Whisper o Chatterbox.
2. Qwen4 para escribir, revisar y razonar.
3. Chatterbox para narrar.
4. FFmpeg y Manim para producir después de liberar los modelos.
5. `video-vision` para revisar sin subir los medios.
6. Rutas explícitas y locales en todos los comandos.
7. Borrador antes que final.
8. Manifestar o registrar los archivos intermedios que deban repetirse.

## Resumen rápido

```text
Cargar Qwen4
  -> guion, plan o corrección
Cerrar Qwen4
  -> GeneradorDeVoz
  -> narración
Cerrar Voz
  -> manga o Manim
  -> borrador
Cargar Qwen4
  -> revisión visual
  -> corrección
Cerrar Qwen4
  -> render final
  -> QA
```
