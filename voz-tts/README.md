# Voz TTS local — Chatterbox LatAm

Interfaz en español para síntesis y clonación de voz con Chatterbox Multilingual ajustado a español latinoamericano. Procesa localmente y escucha solo en `127.0.0.1`; no crea enlaces públicos.

## Iniciar y detener

En PowerShell:

```powershell
cd "F:\IA en local\voz-tts"
.\iniciar_voz.ps1
```

Se abrirá `http://127.0.0.1:7860`. Para detener el servidor:

```powershell
.\iniciar_voz.ps1 -Stop
```

La aplicación no carga el modelo hasta la primera generación. Tras la descarga inicial funciona sin conexión; el lanzador activa el modo offline. Para iniciar sin abrir el navegador (por ejemplo, al probar), usa `.\iniciar_voz.ps1 -NoBrowser`; en ese modo el servidor queda activo hasta que ejecutes `.\iniciar_voz.ps1 -Stop`. Las muestras deben durar entre 10 y 30 segundos y quedan en `voces\`; los WAV generados quedan en `salidas\`. Puedes cancelar una solicitud mientras espera en la cola antes de iniciar; si la síntesis ya comenzó, se detendrá al terminar la frase TTS. También puedes renombrar voces desde «Mis voces» o liberar el modelo/VRAM sin cerrar la interfaz. Al borrar una voz, el WAV se mueve a `voces\.papelera\` para poder recuperarlo desde el Explorador de Windows.

Los lanzadores (`GeneradorDeVoz.bat`, `GeneradorDeVoz.ps1`, `iniciar_voz.ps1` y `GeneradorDeVoz.cs`) ejecutan `guard_model.ps1` antes de arrancar. Si Qwen u otro consumidor mantiene la reserva GPU o el modelo contrario está activo, bloquean el arranque y muestran el motivo; no se deben cargar Qwen y Chatterbox a la vez.

### Cierre del servidor

Al iniciar desde `GeneradorDeVoz.bat`, el servidor corre en primer plano dentro de la ventana CMD. Deja esa ventana abierta mientras usas la aplicación y ciérrala manualmente para detener el servidor. Cerrar la pestaña del navegador no detiene la consola ni el servidor.

El `.bat` cierra primero una instancia anterior iniciada por el lanzador y comprueba que el puerto 7860 esté libre. Si otra aplicación ocupa ese puerto, muestra un error en CMD en vez de iniciar un servidor duplicado.

Si prefieres que el servidor se ejecute en segundo plano y se cierre al cerrar el navegador, inicia con `.\iniciar_voz.ps1`; su cierre automático permanece disponible solo al cerrar la pestaña o la ventana (cambiar de pestaña o minimizar no lo detiene).

`GeneradorDeVoz.bat` abre automáticamente el navegador y activa el modo offline solo para el proceso local; no modifica variables globales de Windows.

## Ubicaciones

Las rutas se leen de `config.json` (valores portables por defecto) y de
`config.local.json` (ignorado por Git), con precedencia de las variables
`VOZ_PROJECT_DIR`, `VOZ_MODEL_DIR`, `VOZ_CACHE_DIR`, `VOZ_VENV_DIR` y
`VOZ_SERVER_PORT`. En la instalación local actual, `config.local.json` fija:

- Entorno (`venv_dir`): `C:\llm\envs\voz-tts\`
- Modelos (`model_dir`): `C:\llm\models\chatterbox\`
- Cachés HF, Torch y pip (`cache_dir`): `C:\llm\cache\`
- Código, voces y audios: carpeta `voz-tts\` del repositorio (o `VOZ_PROJECT_DIR`)

El lanzador establece las variables de caché solo para sus procesos; no cambia variables globales de Windows. La interfaz intenta usar GPU si hay al menos 4,5 GiB libres. Si no alcanza la memoria, avisa y usa CPU.

## Dependencias

El entorno comprobado usa Python 3.11.9 y las versiones fijadas en `requirements.txt` (torch/torchaudio 2.6.0+cu124, Gradio 6.8.0, Chatterbox 0.1.7, NumPy 1.26.4 y librosa 0.11.0). Para recrear el entorno:

```powershell
$py = "<venv-voz>\Scripts\python.exe"  # venv_dir de config.local.json
& $py -m pip install -r requirements.txt
```

El archivo incluye instrucciones para sustituir las ruedas CUDA por las de CPU. En el resto de ejemplos, `$py` se refiere al Python de ese entorno virtual configurado. El proyecto es un repositorio git; usa `git status` y `git diff` para revisar cambios antes de tocar los lanzadores.

## Probar con GPU

Cierra Qwen y cualquier otra tarea que use la GPU; comprueba el espacio disponible con `nvidia-smi` y luego inicia la interfaz. Genera un texto corto: el estado de la interfaz indicará si se usó GPU o CPU. Si hay menos de 4,5 GiB libres, la aplicación selecciona CPU; si la GPU se queda sin memoria durante la generación, reintenta en CPU.

La prueba mínima de Fase 3, que fuerza CPU, se ejecuta con:

```powershell
& $py -B ".\prueba_minima.py"
```

## Ejecutable y acceso directo

En el escritorio hay un acceso directo **«Generador de Voz»** que apunta a `GeneradorDeVoz.bat`. Al hacer doble clic, se abre una ventana CMD que permanece abierta mientras el servidor corre y también abre el navegador en `http://127.0.0.1:7860`. Cierra la ventana CMD manualmente para detener el servidor.

El `.bat` detiene primero cualquier instancia anterior registrada por `iniciar_voz.ps1`. Si el puerto 7860 sigue ocupado por un proceso que no puede identificar como Voz local, no lo detiene y muestra el error en la consola. El lanzador PowerShell guarda el PID en `<cache_dir>\voz-tts-server.pid`; sus logs quedan en `<cache_dir>\voz-tts-<fecha>.stdout.log` / `.stderr.log` (con `cache_dir` de `config.local.json`, `C:\llm\cache\` en este equipo).

Para iniciar manualmente desde PowerShell:

```powershell
cd "F:\IA en local\voz-tts"
.\iniciar_voz.ps1
```

Para detener manualmente:

```powershell
.\iniciar_voz.ps1 -Stop
```

Para diagnosticar problemas de arranque:

```powershell
.\diagnosticar.ps1
```

## Control de dispositivo (CPU/GPU)

En la sección **Generación**, hay un selector de dispositivo con tres opciones:

- **Auto (recomendado)**: Usa GPU si hay al menos 4.5 GiB libres al cargar el modelo (o reutiliza el modelo ya cargado con al menos 1.2 GiB); de lo contrario, usa CPU.
- **GPU (si hay VRAM)**: Fuerza el uso de GPU cuando CUDA está disponible. Si la GPU se queda sin memoria al cargar o generar, reintenta en CPU.
- **CPU**: Fuerza el uso de CPU. Útil para pruebas o cuando la GPU está compartida con otros procesos.

Este control es especialmente útil cuando:
- La GPU está siendo usada por Qwen u otros modelos
- Quieres verificar que la generación funciona en CPU
- Necesitas soltar VRAM explícitamente

## Narración segmentada y perfiles

### Interpretación emocional automática

En la pestaña **Texto a voz**, seleccionar **Automático** en **Perfil emocional /
narrativo** o en **Estilo de narración** activa el análisis de emociones del
director Qwen4. También puedes activar **Detectar emociones automáticamente**
con perfiles manuales: Qwen analiza cada segmento y los perfiles seleccionados
se aplican a los segmentos neutrales. Divide textos largos en segmentos y
asigna emoción, hablante, intensidad y pausas. El botón **Analizar
emociones (solo vista previa)** permite revisar el JSON sin sintetizar audio.
La generación automática alterna los modelos para no mantenerlos cargados a la
vez: libera Chatterbox, analiza con Qwen, descarga Qwen y sintetiza con
Chatterbox. Al terminar —también si la síntesis se cancela o falla después del
análisis— libera Chatterbox e intenta volver a cargar Qwen. La interfaz informa
si no logra completar esa recarga. Una vez recargado, Qwen vuelve a ocupar su
memoria en reposo; el proxy local puede descargarlo más tarde por inactividad.
La opción **Liberar Chatterbox antes de analizar (vista previa)** solo aplica al
botón de análisis y no cambia este ciclo de generación.

La clasificación automática requiere que el proxy local de Qwen esté disponible
en el endpoint configurado; el proxy puede iniciar el backend bajo demanda. Para
que la alternancia sea segura, el backend debe estar administrado por ese proxy.
Si no se confirma que Qwen quedó descargado —por ejemplo, porque otro lanzador
lo mantiene activo— la app cancela la síntesis automática y muestra el motivo,
en vez de cargar ambos modelos a la vez. Al detener Qwen se libera la memoria
del proceso y deja de competir por CPU; Windows aún puede conservar caché de
archivos. Para generar sin Qwen, selecciona una emoción concreta y un estilo
distinto de **Automático**, y deja desactivada **Detectar emociones
automáticamente**.
La síntesis manual sigue disponible sin Qwen; el ciclo de alternancia solo se
usa cuando se solicita interpretación automática.

Para lotes completos, añade `--director`:

```powershell
& $py -B .\batch_tts.py `
  --guion "F:\ruta\guion.json" `
  --salida-dir "F:\ruta\voz" `
  --voz "Voz integrada" `
  --perfil Neutral `
  --director
```

Para analizar sin crear WAV:

```powershell
& $py -B .\batch_tts.py `
  --guion "F:\ruta\guion.json" `
  --salida-dir "F:\ruta\voz" `
  --director `
  --solo-analizar-director
```

La interpretación queda guardada como `director_segmentos.json`. El lote
normal también guarda este archivo junto a `lote_resultado.json`. Si revisas el
JSON, el texto concatenado debe coincidir exactamente con el guion original.

La pestaña **Texto a voz** conserva la voz integrada, las muestras guardadas y la clonación mediante `audio_prompt_path`. Incluye perfiles editables para Neutral, Feliz, Triste, Enfadado, Sorprendido, Asustado, Emocionado, Susurrante, Dramático, Humorístico, Narrador de documentales y Narrador de cuentos. En **Perfiles editables**, abre un perfil para ajustar su velocidad, exaggeration, CFG Weight y temperatura con controles deslizantes; **Guardar perfiles** los guarda en `preferencias.json` y **Restaurar recomendados** vuelve a los valores de fábrica y aplica los del perfil seleccionado a los controles de generación. Generar audio no escribe los perfiles: solo lo hacen esos dos botones.

La variante comprobada localmente es `chatterbox-tts 0.1.7`, Python 3.11.9, PyTorch/Torchaudio 2.6.0+cu124, Gradio 6.8.0, NumPy 1.26.4, librosa 0.11.0, s3tokenizer 0.3.0, Transformers 5.2.0, Diffusers 0.29.0, resemble-perth 1.0.1, conformer 0.3.2, safetensors 0.5.3, pykakasi 2.3.0, pyloudnorm 0.2.0 y omegaconf 2.4.0. El metadato declara también `spacy-pkuseg`, que no está instalado en este entorno; la síntesis LatAm y la clonación CPU comprobadas no lo necesitaron. La clase real `ChatterboxMultilingualTTS.generate()` acepta `language_id`, `audio_prompt_path`, `exaggeration`, `cfg_weight`, `temperature`, `repetition_penalty`, `min_p` y `top_p`. El ajuste LatAm local usa `t3_es_mx_latam.safetensors` y S3Gen V3.

**Límite importante:** esta variante no expone categorías emocionales (triste/feliz), instrucciones de estilo, control nativo de velocidad ni etiquetas como `[laugh]`. `exaggeration` modifica la condición de intensidad expresiva, no el tipo de emoción. Por eso los perfiles son valores iniciales configurables de parámetros reales, pero el resultado emocional depende de la voz, el texto y el modelo. «Susurrante» no fuerza un susurro nativo. `speed` se aplica después con estiramiento temporal de librosa, preservando tono en lo posible; cambios extremos pueden sonar menos naturales. `seed` se aplica externamente con el generador aleatorio de PyTorch porque `generate()` no tiene argumento `seed`.

La división por frases y párrafos conserva exactamente los caracteres y el orden del texto. No se inyectan direcciones ni etiquetas al guion. Cada segmento se sintetiza con sus parámetros y se une con rampas breves y pausas configurables: Corta usa 0,04 s, Normal 0,10 s y Dramática 0,32 s. Se recorta el silencio sobrante al principio y al final de cada muestra sintetizada, conservando los silencios internos y un margen seguro (60 ms al inicio y 180 ms al final, añadidos si el modelo termina justo al acabar de hablar) con un umbral conservador de -60 dB respecto al pico para no cortar colas suaves de voz ni sonar a frase inacabada. La voz clonada se prepara una vez por trabajo y se reutiliza para sus segmentos. La opción de comparación genera en serie cuatro WAV (Neutral, Feliz, Triste y Dramático), no en paralelo; todos los segmentos usan la voz seleccionada.

Los perfiles recomendados tienen contrastes mayores de intensidad expresiva para que las diferencias se perciban con más facilidad; sus velocidades nunca bajan de 1,0 para evitar que el estiramiento temporal vuelva extraña la voz. La emoción sigue siendo una aproximación de parámetros y no una categoría nativa de Chatterbox; se puede ajustar cada perfil desde **Perfiles editables**. El reproductor integrado de Gradio muestra el progreso, el tiempo transcurrido y la duración completa del WAV.

## Preferencias, historial y pruebas

Antes de generar, escribe el nombre deseado en **Nombre del audio WAV**; se limpian caracteres no válidos y se añade fecha/identificador para no sobrescribir resultados. La página muestra la ruta completa de la carpeta local donde se guardan los WAV. El audio aparece en un solo reproductor con descarga integrada. Seleccionar una entrada del historial carga ese archivo en el mismo reproductor; **Actualizar historial** vuelve a leer `salidas/`. Las rutas de `voces/` y `salidas/` no cambian.

En pantallas amplias, **Controles de generación** permanece en la columna lateral. Si falta espacio horizontal o vertical, se convierte en una barra lateral compacta pegada al borde derecho, como el menú lateral de ChatGPT. Pulsa su icono para abrir el panel deslizable con todos los controles; al cerrarlo queda solo la barra de icono y el contenido no se desplaza debajo del guion. El encabezado principal tiene un estilo diferenciado de sus secciones internas. Al sintetizar, una barra visible en la página muestra el nombre de la etapa y el porcentaje de 0 a 100; se actualiza al avanzar por las frases y al guardar el WAV, sin reportar cada paso interno del muestreo.

Pruebas offline de segmentación, validación JSON, persistencia, controles reales enviados al motor, unión/cancelación con TTS simulado:

```powershell
cd "F:\IA en local\voz-tts"
& $py -B -m unittest -v test_narration.py test_render_pipeline.py
```

Comprobación de inicio de interfaz sin cargar el modelo (solo vista previa en el puerto 7861):

```powershell
$env:VOZ_SOLO_UI = '1'
& $py -B .\app.py
```

Para restaurar el archivo principal anterior a estos cambios (copia guardada el 13-12-2026), desde PowerShell:

```powershell
Copy-Item .\respaldo\app.py.pre-narracion-20261213_105930.bak .\app.py -Force
```

La copia anterior del README es `respaldo/README.md.pre-narracion-20261213_110518.bak`. Los archivos nuevos son `narration.py`, `test_narration.py` y `test_render_pipeline.py`; `preferencias.json` se crea en el primer guardado de preferencias. Para una reversión total, restaura también el README y elimina solo esos tres archivos nuevos y `preferencias.json` si se creó; no borres `voces/` ni `salidas/`.

### Revertir el cierre automático

Las copias justo anteriores a esta funcionalidad están en `respaldo/*pre-cierre-navegador-20261213_112026.bak`. Para revertir solo este cambio:

```powershell
# Primero detén el servidor si está activo
.\iniciar_voz.ps1 -Stop

# Restaura los archivos anteriores
Copy-Item .\respaldo\app.py.pre-cierre-navegador-20261213_112026.bak .\app.py -Force
Copy-Item .\respaldo\iniciar_voz.ps1.pre-cierre-navegador-20261213_112026.bak .\iniciar_voz.ps1 -Force
Copy-Item .\respaldo\GeneradorDeVoz.bat.pre-cierre-navegador-20261213_112026.bak .\GeneradorDeVoz.bat -Force
```

## Fase 3: configuración e instalación reproducible

La configuración portable está en `config.json`; los valores propios de la
máquina pueden ir en `config.local.json` (ignorado por Git) y se aplican encima
de los valores base. Las variables `VOZ_PROJECT_DIR`, `VOZ_MODEL_DIR`,
`VOZ_CACHE_DIR`, `VOZ_VENV_DIR`, `VOZ_SERVER_PORT`, `VOZ_PREVIEW_PORT`,
`VOZ_GPU_LOAD_MIN_GIB`, `VOZ_GPU_KEEP_MIN_GIB`, `VOZ_OUTPUT_RETENTION_COUNT` y
`VOZ_LUFS_TARGET` tienen precedencia sobre ambos archivos.

Para crear el entorno y fijar dependencias desde cero:

```powershell
.\instalar.ps1
```

Si el entorno ya existe y solo necesitas comprobarlo:

```powershell
.\instalar.ps1 -NoDependencies
```

Para crear un ZIP de distribución local sin modelos, voces personales, preferencias ni audios generados:

```powershell
.\crear_paquete.ps1
```

El ZIP se guarda en `cache_dir` (por defecto `%LOCALAPPDATA%/voz-tts/cache`, o la ruta configurada en `config.local.json`) y contiene:

- `voz-tts\`: código, lanzadores, `batch_tts.py`, motores, estilos, almacén de voces, pruebas y recursos;
- `compartido\`: módulos necesarios para la guarda de arranque;
- `guard_model.ps1` y `estudio_local.py`: bloqueo local que impide cargar Chatterbox mientras Qwen u otro modelo esté activo.

No incluye `config.local.json`, modelos, voces personales, `preferencias.json`, salidas ni registros.

### Instalar en otro equipo

1. Copia el ZIP al equipo destino y extráelo conservando la estructura, por ejemplo en `C:\VozLocal\` (debe quedar `C:\VozLocal\voz-tts\`, `C:\VozLocal\compartido\`, `C:\VozLocal\guard_model.ps1` y `C:\VozLocal\estudio_local.py`).
2. Copia la carpeta de modelos de Chatterbox desde el equipo original a `%LOCALAPPDATA%\voz-tts\models` o indica otra ruta en `voz-tts\config.local.json` (`model_dir`) o con `VOZ_MODEL_DIR`. En este equipo de origen, `config.local.json` usa `C:\llm\models\chatterbox`. Los modelos no se descargan solos.
3. Instala Python 3.11 y ejecuta una vez `C:\VozLocal\voz-tts\instalar.ps1` (crea el entorno virtual e instala `requirements.txt`; en un equipo sin GPU usa las líneas CPU indicadas en `requirements.txt`). Si ya copiaste el entorno virtual y las rutas coinciden, comprueba con `.\instalar.ps1 -NoDependencies`.
4. Verifica las dependencias y ejecuta las pruebas locales:
   ```powershell
   cd C:\VozLocal\voz-tts
   & .\.venv\Scripts\python.exe -B .\prueba_minima.py
   & .\.venv\Scripts\python.exe -B -m unittest -v test_voz_config.py test_batch_tts.py test_narration.py test_render_pipeline.py
   ```
5. Inicia con `.\GeneradorDeVoz.bat` o `.\iniciar_voz.ps1`. Para detenerlo: `.\iniciar_voz.ps1 -Stop`.
6. El acceso directo opcional se crea con `.\CrearAccesoDirecto.ps1` (apunta a `GeneradorDeVoz.bat`) y el ejecutable con `.\compile_exe.ps1` si tienes el compilador de .NET Framework.

La guarda de seguridad se mantiene en el equipo destino: `guard_model.ps1` llama a `estudio_local.py guard tts` antes de arrancar la interfaz y bloquea el inicio si Qwen u otro consumidor tiene la GPU reservada. El flujo sigue siendo local: no se usan Edge TTS, voces en la nube ni URLs externas de audio. Detalles de configuración y pruebas en las secciones anteriores.

Pruebas offline recomendadas tras un cambio:

```powershell
cd "F:\IA en local\voz-tts"
& $py -B -m unittest -v test_narration.py test_render_pipeline.py test_voz_config.py test_batch_tts.py
```