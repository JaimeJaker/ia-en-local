# Proyecto local OpenCode + Qwen4

Este proyecto reúne una configuración de OpenCode para usar **Qwen4 en local**, herramientas para probar/medir `llama.cpp` y un servidor MCP que analiza vídeos audiovisualmente con FFmpeg y Whisper. La meta es que la inferencia se ejecute en este equipo y que los archivos multimedia no se envíen a servicios de IA externos.

## Índice

- [Arquitectura](#arquitectura)
- [Estudio de vídeo](#crear-videos-con-manim)
- [Estudio manga](#estudio-manga)
- [Voz TTS](#voz-tts-local)
- [Puertos y entornos locales](#puertos-y-entornos-locales)
- [Verificación global](#verificación-global)

## Contenido del proyecto

| Ruta | Función |
|---|---|
| `opencode.jsonc` | Configuración activa de OpenCode V2: modelo predeterminado `local/qwen4` y MCP local `video-vision`. |
| `.opencode/commands/` | Comandos `/watch-video` y `/setup-video-vision`. |
| `.opencode/skills/video-perception/` | Instrucciones que guían al agente al analizar vídeos. |
| `video-vision/` | Servidor MCP audiovisual, configuración de ejemplo, dependencias de audio y pruebas. |
| `qwen4-lab/` | Arranque de `llama-server`, proxy local, chat/agente de laboratorio, benchmarks y ajuste de rendimiento. |
| `opencode.v1.jsonc`, `opencode.v2.jsonc`, `opencode_mode.ps1` | Plantillas y selector entre las configuraciones V1 y V2. |

## Arquitectura

1. **OpenCode V2** usa el modelo `local/qwen4` mediante la configuración del proveedor local.
2. **llama.cpp** sirve Qwen4 localmente. El proxy opcional escucha en `127.0.0.1:8082` y el backend `llama-server` en `127.0.0.1:8080`.
3. **El MCP `video-vision`** recibe rutas locales autorizadas. FFmpeg obtiene metadatos, detecta cortes, extrae y deduplica fotogramas, extrae audio y detecta silencios.
4. **faster-whisper** transcribe voz localmente. OpenCode entrega a Qwen los fotogramas seleccionados y el texto con timestamps en el mismo análisis; Qwen razona sobre esas fuentes, no sobre un MP4 nativo.

El proveedor `local` de OpenCode está definido en la configuración global de usuario y apunta al proxy `http://127.0.0.1:8082/v1`; la configuración de este proyecto selecciona `local/qwen4` y define el MCP. No copies credenciales privadas de la configuración global al README.

El proxy puede iniciar Qwen al recibir la primera petición y apagarlo por inactividad. Que Qwen esté dormido entre usos puede ser normal.

## Qué puede hacer todo el proyecto

### OpenCode Desktop + Qwen4

Con `local/qwen4` como modelo activo, OpenCode puede:

- Conversar en local y trabajar sobre el proyecto o una carpeta que le indiques.
- Leer, crear o editar archivos; buscar archivos y texto; ejecutar comandos con permisos de OpenCode.
- Usar las herramientas incorporadas de OpenCode, como `glob`, `grep`, shell, búsqueda web, lectura de páginas, subagentes y MCP, siempre sujetas al agente y a los permisos configurados.
- Analizar imágenes cuando el servidor Qwen se inicia con el `mmproj` de visión.
- Usar el MCP `video-vision` para vídeos en las carpetas autorizadas.

La integración OpenCode V2 declara shell como `ask`, así que los comandos que requieran aprobación deben solicitarla. El permiso de `video_configure` también pide confirmación en la configuración activa.

### Herramientas independientes de `qwen4-lab`

Estas utilidades hablan directamente con el endpoint local de `llama-server` (por defecto `127.0.0.1:8080`):

| Programa | Capacidad |
|---|---|
| `chat.py` | Chat de terminal con streaming, historial recortado y parámetros de razonamiento/temperatura; permite adjuntar una imagen con `--image` o `/img` si hay visión activa. No ejecuta herramientas. |
| `agent.py` | Agente experimental con herramientas para listar carpetas, leer/buscar/escribir archivos, ejecutar PowerShell, buscar en web, abrir URLs y consultar el clima. Lectura/búsqueda/web están permitidas por defecto; escritura y shell piden confirmación. |
| `bench.py` | Mide espera inicial, prefill/decode, tokens/s, VRAM y RAM con casos de `prompts.json`; guarda resultados JSON y CSV. |
| `tune.py` | Prueba perfiles y parámetros de caché MoE, reparto CPU, batch/ubatch, hilos y MTP; genera resultados y puede parar/iniciar el servidor durante los ensayos. |
| `toolbench.py` | Prueba el formato y la selección de llamadas a herramientas de Qwen. |
| `vision_test.py` | Prueba visión con una imagen sintética o una imagen local. |
| `preflight.ps1` | Comprueba binarios, archivos GGUF, espacio, GPU/RAM y flags de `llama.cpp`. |

`Llama Chat` es otra interfaz integrada dentro de `llama-server` en `http://127.0.0.1:8080`. Sin `-WebTools` sirve para conversar; con `-WebTools` permite herramientas que ejecutan comandos en este PC y debe usarse con cautela.

**Atención a la privacidad:** `agent.py` y las herramientas web de OpenCode pueden hacer solicitudes externas si se les pide buscar o abrir páginas. Eso es independiente del análisis de vídeo: el MCP procesa los medios localmente y no los sube a esos servicios.

### Vídeos y audio

El servidor MCP ofrece estas herramientas:

- `video_info`: duración, resolución, FPS, códecs, tamaño y presencia de audio.
- `video_analyze`: panorama del vídeo, cortes de escena, fotogramas fechados y, con audio activado, transcripción y silencios sincronizados.
- `video_transcribe`: segmentos de voz con timestamps, idioma detectado y silencios FFmpeg.
- `video_detail`: muestreo visual más denso de un intervalo de hasta 5 minutos.
- `video_frame`: fotograma puntual.
- `video_setup`: comprueba FFmpeg, FFprobe, Whisper, modelo local, Pillow y endpoints locales.
- `video_configure`: carpetas autorizadas y opciones de vídeo/audio.

Whisper reconoce voz en español e inglés mediante detección automática. Se ejecuta en CPU/int8 por defecto, procesa audio en bloques de 300 segundos y no comparte GPU simultáneamente con Qwen. En esta máquina está activo `audio_enabled=true` con el modelo local `faster-whisper-base`.

## Crear videos con Manim

Además de analizar vídeo, el proyecto incluye un toolkit para **producir** videos
infográficos animados con Manim, sincronizados con una narración grabada.

| Ruta | Función |
|---|---|
| `estudio-video/plantilla/` | Proyecto base: escena, transcripción, render y permisos |
| `estudio-video/herramientas/` | Crear proyecto, extraer fotogramas, verificar MP4 y alineación |
| `estudio-video/generador/` | `historia.json` → `escena.py` con bloques probados |
| `estudio-video/ejemplos/parte4/` | Video completo de referencia (Parte 4) |
| `~/.config/opencode/skills/video-manim/` | Skill global con el flujo completo |
| `~/.config/opencode/commands/crear-video.md` | Comando `/crear-video` |

Flujo resumido:

1. Se graba la voz (`guion.wav`).
2. `transcribir.py` recorta y transcribe con faster-whisper local.
3. El agente escribe `historia.json` con los tiempos reales.
4. `generar.py` produce `escena.py`; Manim la renderiza con el entorno de
   `..\videos\.pytools`.
5. Se revisa un borrador 480p con fotogramas y se renderiza el final 1080p30.

Requisitos: el mismo equipo y entorno de `videos\` (Python 3.13 + Manim 0.22 +
ffmpeg portable). No descarga modelos ni usa APIs externas. La revisión visual
requiere visión activa en Qwen; los perfiles `work` y `long` la desactivan.

Detalles y solución de problemas: [estudio-video/README.md](estudio-video/README.md)
y `~/.config/opencode/skills/video-manim/references/problemas.md`.

## Estudio manga

[estudio-manga](estudio-manga/) convierte hojas de contacto y guiones en una
versión animada con paneles Ken Burns, narración local y subtítulos. El flujo
principal es:

1. `herramientas/nuevo_proyecto.py`
2. `herramientas/cortar.py`
3. `herramientas/paneles.py`
4. `herramientas/guion_lotes.py`
5. `herramientas/fusionar_guion.py`
6. `herramientas/audio.py --modo chatterbox`
7. `pipeline/assets.py`
8. `pipeline/render.py`

Consulta [estudio-manga/README.md](estudio-manga/README.md).

## Voz TTS local

[voz-tts](voz-tts/) ofrece una interfaz Gradio local para síntesis y clonación
con Chatterbox LatAm. También incluye `batch_tts.py` para producir `L01.wav`,
`L02.wav`, y el manifiesto `lote_resultado.json` sin interfaz web.

Ejemplo offline desde manga:

```powershell
C:\llm\envs\voz-tts\Scripts\python.exe -B voz-tts\batch_tts.py `
  --guion ruta\guion.json `
  --salida-dir ruta\voz `
  --perfil Neutral
```

## Puertos y entornos locales

| Servicio | Dirección | Entorno |
|---|---|---|
| `llama-server.exe` | `127.0.0.1:8080` | C++ / binario local |
| Proxy OpenCode | `127.0.0.1:8082` | Python del sistema o entorno configurado |
| Voz Gradio normal | `127.0.0.1:7860` | `C:\llm\envs\voz-tts` (Python 3.11.9) |
| Voz Gradio vista previa | `127.0.0.1:7861` | `C:\llm\envs\voz-tts` (Python 3.11.9) |
| MCP video-vision | servidor local MCP | `C:\Users\JaimeJaker\AppData\Local\opencode-video-vision\venv` (Python 3.13) |
| Manim | ejecución local | `C:\videos\.pytools\venv` |

## Qué no hace / limitaciones

### Modelo, herramientas y recursos

- El proyecto **no entrena ni ajusta pesos** de Qwen; sirve un modelo GGUF ya descargado y ofrece scripts de evaluación/configuración.
- Qwen4 usa el quant `IQ2_XS` para caber en el hardware disponible. Ahorrar memoria implica un compromiso de precisión; puede cometer errores, inventar detalles o fallar llamadas de herramientas complejas.
- El modelo local por sí solo no tiene datos web en vivo. Las búsquedas y consultas externas requieren herramientas separadas de OpenCode, `agent.py` o Llama Chat con `-WebTools`; esas funciones sí pueden enviar consultas a internet.
- `agent.py` y `-WebTools` son interfaces experimentales con acceso a herramientas. No uses `--allow all`, `--auto` o “Bypass permissions” sin entender que escrituras/comandos podrían ejecutarse en el equipo.
- `tune.py` arranca y detiene configuraciones de servidor para medirlas y puede ocupar la GPU; no lo ejecutes mientras uses Qwen para trabajo normal.
- OpenCode Desktop V2 y la CLI V1 tienen configuraciones distintas. La configuración activa es V2; alternarlas reemplaza `opencode.jsonc` después de crear una copia de seguridad.

### Vídeo y audio

- **No adjunta ni envía el MP4 directamente a Qwen.** OpenCode no incorpora el contenido de vídeo/audio al modelo como un medio nativo; el MCP entrega imágenes fechadas y texto de transcripción.
- **No examina cada fotograma ni todos los cortes.** El límite actual es 8 imágenes por análisis, 640 px, presupuesto heurístico de 8.000 tokens. Detectar un corte no significa que se envíe una imagen de cada corte ni que el análisis continúe automáticamente en grupos posteriores.
- Los eventos rápidos entre muestras pueden pasar inadvertidos. La detección de escenas y la deduplicación son heurísticas, no seguimiento continuo de movimiento.
- `video_detail` es visual y admite hasta 5 minutos por llamada. La transcripción actual procesa el audio completo; todavía no hay una opción para transcribir solo el intervalo de `video_detail`. Para una pregunta temporal, se filtran los segmentos de Whisper por timestamps, pero se habrá procesado el audio entero.
- La asociación visual es deliberadamente conservadora: una imagen solo se asocia a una frase si su timestamp cae dentro del segmento y fuera de un silencio detectado. Si no hay imagen en ese tramo, se informa; no se inventa una correspondencia.
- Whisper no identifica hablantes (diarización) ni clasifica música, lluvia, explosiones, pasos, animales u otros sonidos. FFmpeg detecta silencios; eso no equivale a detectar ausencia de todo sonido.
- El OCR no es independiente: Qwen puede leer texto que resulte visible en un fotograma, por ejemplo subtítulos incrustados, pero no se garantiza que lea texto pequeño. Los archivos SRT/ASS no se procesan automáticamente.
- La pista de audio de Qwen/llama.cpp no se usa (`modalities.audio=false`); la voz la transcribe Whisper.
- La transcripción real se probó con un fragmento de 30 segundos y las pruebas automáticas usan Whisper simulado. No se ha medido la calidad de reconocimiento ni el tiempo/memoria de una transcripción completa de 7 minutos.
- Límites actuales de entrada: 30 minutos y 2 GiB por vídeo. Las imágenes aumentan el contexto y la latencia; la estimación de tokens es orientativa, no el conteo real de Qwen.

Para ampliar la cobertura visual, configura `max_frames` y `token_budget`; el servidor admite hasta 48 fotogramas si el presupuesto lo permite. Por ejemplo, 24 imágenes a 640 px requieren aproximadamente 19.200 tokens según la heurística actual. Más imágenes consumen más contexto y tardan más.

## Hardware y ajustes actuales

- Equipo objetivo: **32 GB de RAM y NVIDIA RTX 2060 de 6 GB**.
- Qwen4: `Qwen4-35B-A3B-UD-IQ2_XS`, con archivos GGUF bajo `C:\llm\models\qwen4\UD-IQ2_XS\` y `mmproj` de visión bajo `C:\llm\models\qwen4\mmproj\`.
- `llama-server.exe`: `C:\llm\llama.cpp\b13146\llama-server.exe`. El quant `IQ2_XS` reduce memoria y permite el modelo local en este hardware, pero puede afectar la precisión frente a un quant mayor.
- OpenCode apunta a `local/qwen4`. El MCP está definido en `opencode.jsonc` y utiliza el entorno aislado `C:\Users\JaimeJaker\AppData\Local\opencode-video-vision\venv\Scripts\python.exe` (Python 3.13).
- faster-whisper `base` se encuentra en `C:\Users\JaimeJaker\.cache\opencode-video-vision\models\faster-whisper-base`; usa CPU/int8 y 4 hilos para reservar la GPU para Qwen.
- Dependencias de audio fijadas en `video-vision/requirements-audio.txt`. PyAV 17.1.0 está fijado porque PyAV 19.1.0 es incompatible con el argumento `metadata_errors` que usa faster-whisper 1.2.1.
- FFmpeg/FFprobe se configuran mediante `VIDEO_FFMPEG` y `VIDEO_FFPROBE` en el MCP.
- Carpetas actualmente autorizadas para vídeos: `F:\IA en local`, `C:\Users\JaimeJaker\Videos`, `F:\test de videos\player_video\build\final` y `F:\videos`. La autorización cubre esas carpetas y sus subcarpetas; **no** autoriza toda la unidad `F:`.

La configuración privada del servidor de vídeo está en `%USERPROFILE%\.config\opencode-video-vision\config.json`; los datos de Whisper/caché están en `%USERPROFILE%\.cache\opencode-video-vision\`. El ejemplo portable está en `video-vision/config.example.json`.

## Cómo ejecutar

### Requisitos

- Windows, OpenCode Desktop V2 para la configuración activa actual, Python 3.13 para el MCP, FFmpeg/FFprobe y los archivos locales de Qwen4/llama.cpp.
- El proveedor `local` de OpenCode debe apuntar al proxy local configurado. No copies credenciales privadas a este README.
- El análisis de audio requiere el entorno virtual y el modelo faster-whisper local descritos arriba. No se descargan modelos durante una llamada MCP.

### Inicio recomendado: escritorio y Qwen bajo demanda

Desde PowerShell, en la raíz del proyecto:

```powershell
cd "F:\IA en local"
.\qwen4-lab\open_opencode_auto.ps1
```

El lanzador inicia el proxy local y OpenCode Desktop. La primera petición a `local/qwen4` carga el modelo; después de 300 segundos sin actividad puede apagarse para liberar recursos. El lanzador permanece activo hasta cerrar OpenCode. Si ya hay otro proxy escuchando en el puerto 8082, no abras una segunda instancia.

### Inicio manual de llama.cpp

Para levantar `llama-server` directamente (por defecto 128k de contexto y visión si encuentra el `mmproj`):

```powershell
cd "F:\IA en local"
.\qwen4-lab\preflight.ps1
.\qwen4-lab\run_server.ps1
```

Este comando ocupa la consola mientras corre el backend en `127.0.0.1:8080`; se usa principalmente para pruebas directas y benchmarks. OpenCode Desktop normalmente entra por el proxy `127.0.0.1:8082`; para el uso diario, utiliza el lanzador automático anterior, que crea ese proxy y puede conectarlo a un backend ya iniciado. Para perfiles medidos, `run_server.ps1 -Profile fast|work|long`; `work` y `long` desactivan visión por recursos. No lances dos servidores en el mismo puerto.

### Chat, agente, visión y evaluación desde terminal

Los siguientes scripts se conectan **directamente a `127.0.0.1:8080`**. Necesitan que `llama-server` esté corriendo en ese puerto; no inician el proxy de OpenCode por sí mismos.

```powershell
cd "F:\IA en local"
python .\qwen4-lab\chat.py
python .\qwen4-lab\chat.py --image "C:\ruta\captura.png"
python .\qwen4-lab\agent.py --root "F:\proyectos\miapp"
python .\qwen4-lab\agent.py --root "F:\proyectos\miapp" --task "Resume los archivos principales"
python .\qwen4-lab\vision_test.py --image "C:\ruta\captura.png"
python .\qwen4-lab\toolbench.py
python .\qwen4-lab\bench.py --runs 3 --cases chat_es,codigo
```

- `chat.py` es chat de texto/imagen en streaming, sin function calling.
- `agent.py` da a Qwen herramientas de lectura, búsqueda, escritura, shell y web. Limita la raíz con `--root`; deja escritura y shell con confirmación. Consulta `qwen4-lab/README.md` antes de cambiar permisos.
- `vision_test.py` valida el `mmproj` con una imagen sintética o una imagen local.
- `toolbench.py` comprueba si el modelo produce llamadas de herramientas con nombres y argumentos válidos.
- `bench.py` espera al backend, ejecuta prompts de prueba y registra velocidad/uso de recursos en `qwen4-lab/results/`.
- `tune.py` prueba parámetros del servidor. Primero simula el plan con `python .\qwen4-lab\tune.py --suite cache --dry-run`; una ejecución real puede arrancar/parar el backend y ocupar la GPU.
- Llama Chat está integrado en `http://127.0.0.1:8080`. `run_server.ps1 -WebTools` le da herramientas que ejecutan comandos en el equipo; déjalas desactivadas salvo que necesites esa función y supervises sus permisos.

Los logs del backend/proxy están en `qwen4-lab/logs/`; resultados de benchmark y tuning, en `qwen4-lab/results/`. Sus opciones completas están en [qwen4-lab/README.md](qwen4-lab/README.md).

### Análisis de vídeo en OpenCode

Abre el proyecto `F:\IA en local` con OpenCode Desktop V2 y usa:

```text
/setup-video-vision
/watch-video "F:\videos\mi_video.mp4"
```

O escribe una petición natural con una ruta explícita autorizada, por ejemplo: `Resume cronológicamente este vídeo: F:\videos\mi_video.mp4`.

Para preguntas sobre un intervalo, especifica el tiempo. Recuerda que `video_detail` devuelve fotogramas de ese intervalo pero actualmente no recorta la transcripción: Whisper procesa el audio completo y OpenCode debe usar solo los segmentos temporales pertinentes.

### Aumentar fotogramas por análisis

El límite de configuración actual es 8. Para subirlo (hasta 48) y dejar contexto para 24 imágenes a 640 px:

```text
video_configure max_frames=24 token_budget=20000
```

Después solicita `video_analyze` con `max_frames=24`, `token_budget=20000` y la resolución deseada. OpenCode no prosigue automáticamente con el siguiente grupo; para inspección progresiva se hacen llamadas adicionales o intervalos con `video_detail`.

### Cambiar entre OpenCode V1 y V2

La configuración activa es V2. El `opencode` que aparece primero en algunos PATH puede ser CLI V1 y no admite las reglas V2 del `opencode.jsonc`. El selector disponible es:

```powershell
.\opencode_mode.ps1        # consultar modo
.\opencode_mode.ps1 v2     # app Desktop V2
.\opencode_mode.ps1 v1     # CLI V1
```

Solo cambia de modo si realmente vas a usar ese cliente; el script guarda una copia de seguridad antes de reemplazar la configuración. Las plantillas `opencode.v1.jsonc`/`opencode.v2.jsonc` son bases y pueden no incluir las personalizaciones más recientes del MCP audiovisual; después de alternar, comprueba el contenido restaurado de `opencode.jsonc` y vuelve a incorporar la sección `mcp.servers.video-vision` si falta. El MCP de vídeo está configurado para la app V2, no para el CLI V1.

## Verificación y pruebas

Para ejecutar toda la suite offline global:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\check_all.ps1
```

Las rutas configurables viven en `paths.local.json`; `paths.example.json` es la
plantilla portable. Cambiar llama-server, FFmpeg, FFprobe o entornos no debería
requerir editar scripts individuales.

```powershell
cd "F:\IA en local"
python -m unittest discover -s video-vision\tests -v
```

Hay 26 pruebas unitarias e integración sintética. También se probaron localmente FFmpeg sobre los vídeos de `F:\test de videos\player_video\build\final`, Qwen sobre fotogramas de las dos versiones, y faster-whisper sobre un clip corto en CPU/int8. La transcripción completa del vídeo de 7:27 todavía no se ha evaluado.

Para medir Qwen con llama.cpp, primero deja el servidor corriendo y consulta los comandos de `qwen4-lab/README.md` (por ejemplo, `python qwen4-lab/bench.py`).

## Privacidad y seguridad

- Vídeos, audio extraído, transcripción e inferencia permanecen locales; el MCP usa rutas autorizadas y ejecuta procesos sin shell.
- Los paquetes y el modelo Whisper se descargaron una vez para instalarlos localmente; el procesamiento de medios no llama a Hugging Face ni a APIs remotas.
- El proxy y el backend de Qwen están ligados a `127.0.0.1`.
- `video_configure` puede ampliar permisos de ruta; autoriza solo las carpetas concretas que realmente necesites.
- Los clips de prueba temporales se eliminan al terminar la validación. La caché normal del MCP permanece bajo el directorio de caché local hasta su expiración.

## Documentación específica

- [MCP de vídeo](video-vision/README.md)
- [Pruebas del MCP](video-vision/TESTS.md)
- [Laboratorio Qwen4, perfiles y benchmarks](qwen4-lab/README.md)
