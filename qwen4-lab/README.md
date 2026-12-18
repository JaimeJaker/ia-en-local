# qwen4-lab

Banco de pruebas local para **Qwen4-35B-A3B** en una **RTX 2060 6GB** + Ryzen 5 3600 + 32GB DDR4-3200.

El objetivo es comprobar si el modelo alcanza **20-30 t/s** de generacion usando llama.cpp con los expertos MoE en RAM y una cache de expertos en VRAM.

## Estructura

```
qwen4-lab/
  preflight.ps1    comprueba binarios, modelo, mmproj, GPU, RAM, flags y puertos
  run_server.ps1   arranca llama-server con los parametros del test
  opencode_proxy.py proxy local con arranque bajo demanda y apagado por inactividad
  open_opencode_auto.ps1 abre OpenCode junto con el proxy y gestiona su ciclo de vida
  start_qwen_console.ps1 lanzador de consola usado por Cargar Qwen4.bat
  test_opencode_proxy.py pruebas del proxy y del temporizador
  test_lab_tools.py pruebas de chat, bench, agente y utilidades del proxy
  bench.py         mide TTFT, prefill, decode, VRAM y RAM; guarda JSON+CSV
  regression.py    evalua respuestas contra checks de prompts.json y compara perfiles
  tune.py          barrido automatico de configuraciones
  chat.py          chat interactivo (streaming)
  agent.py         agente con herramientas (archivos, comandos, web)
  toolbench.py     banco de tool calling (valida nombre, JSON y argumentos)
  vision_test.py   prueba de vision (genera una imagen y pregunta colores)
  prompts.json     6 casos de prueba
  INFORME_BASE_LLAMA_CPP.md  foto del estado del motor y del modelo
  results/         resultados de bench y tune
  logs/            logs de llama-server y del proxy
```

Todos los scripts de `qwen4-lab` usan solo la biblioteca estandar de Python: no hay
`requirements.txt` ni que instalar nada (salvo `llama-server` y el modelo).

Binarios y modelo (fuera del HDD, en el NVMe):

```
C:\llm\llama.cpp\b13146\    llama-server.exe + DLLs CUDA 12.4
C:\llm\models\qwen4\UD-IQ2_XS\   2 shards GGUF (12.95GB + 11.52GB Engram)
```

> Importante: el Engram (segundo shard) se lee del disco en caliente. Debe estar en NVMe, nunca en `F:` (HDD).

En la raiz del proyecto (`F:\IA en local`) viven ademas:

```
opencode.jsonc       config activa de OpenCode (V2 o V1, no ambas)
opencode.v2.jsonc    plantilla V2 (app de escritorio)
opencode.v1.jsonc    plantilla V1 (CLI opencode-ai)
opencode_mode.ps1    conmuta entre las dos
```

## Comprobar antes de arrancar

```powershell
cd "F:\IA en local\qwen4-lab"
powershell -ExecutionPolicy Bypass -File .\preflight.ps1
```

Revisa, sin cargar el modelo: el `llama-server.exe` y sus DLLs, que los dos shards
del GGUF esten completos (el tamano exacto solo se exige al `UD-IQ2_XS`), el `mmproj`
de vision, espacio en `C:`, VRAM libre, RAM, los flags que soporta el build y si los
puertos 8080/8082 estan ocupados. Los puertos ocupados son un aviso, no un fallo:
puede ser una instancia que ya esta corriendo.

## Arrancar el servidor

Para abrir Qwen4 para OpenCode, haz doble clic en `Cargar Qwen4.bat` en la raiz del proyecto.
Inicia el proxy en el puerto 8082 y carga el modelo con el perfil long de 128k. Deja la ventana
abierta; al cerrarla, el proxy detiene `llama-server` y libera la VRAM. Si alguno de los puertos
8080/8082 ya esta ocupado, el lanzador no toca esa instancia.

En una terminal:

```powershell
cd "F:\IA en local\qwen4-lab"
powershell -ExecutionPolicy Bypass -File .\run_server.ps1
```

Sin `-Profile`, arranca con **128k** (el mismo contexto que OpenCode V2). Para 64k usa
`-Profile work` y para 32k `-Profile fast`.

Parametros utiles:

```powershell
.\run_server.ps1 -Ctx 16384 -MoeCache 1536          # prueba conservadora
.\run_server.ps1 -Ctx 32768 -MoeCache 2048 -Mtp 2   # ajuste objetivo
.\run_server.ps1 -Profile long -Vision               # 128k y vision activa
.\run_server.ps1 -Ncmoe 36 -MoeCache 0              # baseline estatico (sin cache)
.\run_server.ps1 -Mtp 0                             # sin speculative decoding
.\run_server.ps1 -Detach                            # sobrevive al cerrar la terminal
.\run_server.ps1 -WebTools                          # herramientas para Llama Chat (ver seccion)
.\run_server.ps1 -Model "C:\llm\models\otro.gguf"   # GGUF exacto (alias -ModelPath)
```

Los perfiles `work` y `long` desactivan vision para ahorrar recursos; `fast` y el arranque sin
perfil la dejan activa. `-Vision` la vuelve a activar y `-NoVision` la desactiva explicitamente.

Espera a ver `server is listening on http://127.0.0.1:8080`. El **primer request tarda 20-30 s** por el JIT de PTX en sm_75 (Turing); es normal y no se mide.

Para probar otro quant sin duplicar el Engram (el shard 2 es identico byte a byte entre quants):

```powershell
# una sola vez: enlace duro al shard Engram del IQ2
New-Item -ItemType HardLink `
  -Path "C:\llm\models\qwen4\UD-IQ3_XXS\Qwen4-35B-A3B-UD-IQ3_XXS-00002-of-00002.gguf" `
  -Target "C:\llm\models\qwen4\UD-IQ2_XS\Qwen4-35B-A3B-UD-IQ2_XS-00002-of-00002.gguf"

.\run_server.ps1 -ModelDir "C:\llm\models\qwen4\UD-IQ3_XXS" -Ctx 131072 -MoeCache 1024 -Ctk q4_0 -Ctv q4_0
```

## Medir

En otra terminal (el servidor debe seguir corriendo):

```powershell
python bench.py
python bench.py --runs 5 --cases chat_es,codigo,contexto_8k
python bench.py --max-tokens 128
```

Salida por caso:

```
caso              TTFT s  prefill t/s  decode t/s  out tok   VRAM MB
------------------------------------------------------------------
chat_es             0.82        181.4        24.6      200      5400
codigo              0.79        176.9        22.1      400      5400
contexto_8k         2.95        167.3        21.4      120      5500
```

Cada ejecucion guarda `results/bench-<fecha>.json` (incluye perfil, `/props`, VRAM de la GPU y
argumentos) y anade filas a `results/bench-runs.csv`. Usa `--profile work` para etiquetar la
configuracion y `--no-warmup` para omitir el calentamiento.

## Regresión de calidad

`bench.py` mide rendimiento; `regression.py` evalúa si las respuestas cumplen
criterios por caso definidos en `checks` dentro de `prompts.json`
(`must_include_any`, `must_include_all`, `must_include_groups`,
`must_not_include`, `regex_all`, `json_object`/`json_fields`, `min_chars` y
`max_chars`). El servidor debe estar arrancado:

```powershell
python regression.py run --profile work --out results/regression-work.json
# cambia de perfil/quant y repite con otro nombre
python regression.py run --profile long --out results/regression-long.json
python regression.py compare results/regression-work.json results/regression-long.json
python regression.py compare base.json candidato.json --json --tolerance 0.05
```

`run` guarda cada respuesta (recortada), los checks individuales, el score y la
latencia mediana; sale con código 1 si algún caso no cumple todos sus criterios.
`compare` marca `regressions` cuando un caso empeorado pasa de aprobado a
suspenso o baja de score, lista `improvements` y calcula la diferencia de
latencia mediana; sale con código 1 si hay regresiones. El informe y la
comparación son locales: no se envían respuestas ni rutas fuera del equipo.

## Auto-tuning

Para el servidor manual antes de lanzar el barrido (usa el puerto 8090 y necesita toda la VRAM):

```powershell
python tune.py --suite cache            # baseline + moe-cache 1024/1536/2048/2560
python tune.py --suite cache --cache-values 768,1024,1280,1536   # ajustado a VRAM libre
python tune.py --suite share            # moe-cache-cpu-share 0.95/0.99/1.0
python tune.py --suite ub               # batch/ubatch 256..1024
python tune.py --suite threads          # 6 vs 8 hilos
python tune.py --suite mtp              # MTP 0/1/2
python tune.py --suite all --best-cache 2048
python tune.py --suite cache --dry-run  # solo imprime comandos
```

Cada configuracion arranca el servidor, calienta, mide 3 runs de 192 tokens y lo para. Guarda `results/tune-<fecha>.csv` y `.json`, y muestra un resumen ordenado por velocidad.

`tune.py` ya **no construye su propia linea de comandos**: lanza `run_server.ps1`
con los overrides de cada configuracion, asi que el barrido usa los mismos flags
que produccion (`--cache-reuse`, razonamiento, perfil, etc.). Por defecto lee
`paths.local.json` para el `llama-server.exe` y el shard 1 del modelo; tambien
acepta `--server` y `--model`. Opciones nuevas:

```powershell
python tune.py --suite cache --ctk q4_0 --ctv q4_0    # probar KV de 4 bits
python tune.py --suite cache --cache-reuse 0          # sin reutilizacion de prompt
python tune.py --suite cache --vision                 # deja vision activa
python tune.py --suite cache --model "C:\ruta\otro.gguf"
```

Los resultados antiguos de `tune-*.csv` no son directamente comparables con los
nuevos si cambian los flags de produccion; el CSV guarda `ctk`, `ctv` y
`cache_reuse` para que se vea la diferencia.

Duracion aproximada: 2-3 min por configuracion (carga del modelo incluida).

## Chat manual

```powershell
python chat.py
python chat.py --effort low
```

Todos los clientes de este laboratorio (`chat.py`, `agent.py`, `bench.py`,
`toolbench.py`, `vision_test.py`) aceptan `--base-url`. Por defecto apuntan al backend
directo `http://127.0.0.1:8080`; si solo tienes el proxy en marcha, usa
`--base-url http://127.0.0.1:8082` y el proxy cargara el backend con la primera peticion.

Comandos dentro del chat: `/exit`, `/reset`, `/effort off|low|high|xhigh`, `/temp 0.7`,
`/img <ruta>` (adjunta una imagen al siguiente mensaje; requiere arrancar con `-Mmproj`).

```powershell
python chat.py --image "C:\ruta\captura.png"
```

## Agente con herramientas (agent.py)

El modelo no tiene manos: `agent.py` le da un bucle de *function calling* contra el mismo
`llama-server`. El modelo propone una herramienta, el programa la ejecuta y le devuelve el
resultado; asi hasta que responde.

```powershell
python agent.py                                  # directorio actual como raiz
python agent.py --root "F:\proyectos\miapp"      # limita el agente a esa carpeta
python agent.py --task "Lista los .py y dime cuantos hay"
python agent.py --image "C:\ruta\captura.png"   # vision en el primer mensaje
python agent.py --allow shell                    # arranca sin confirmar comandos
python agent.py --allow web                      # habilita Internet solo en esta sesion
```

| Herramienta | Que hace | Permiso por defecto |
|---|---|---|
| `listar_directorio` | lista archivos y tamanos (recursivo opcional) | permitido |
| `leer_archivo` | lineas numeradas, con `inicio` y `limite` | permitido |
| `buscar_texto` | regex en archivos (`include` glob) | permitido |
| `escribir_archivo` | crea o anexa texto | **confirmar** |
| `ejecutar_comando` | PowerShell, devuelve stdout/stderr/exit | **confirmar** |
| `buscar_web` | DuckDuckGo, titulos y URLs | **deshabilitado**; habilitar con `/allow web` |
| `abrir_url` | descarga una pagina y quita el HTML (`crudo=true` para APIs/JSON) | **deshabilitado**; habilitar con `/allow web` |
| `clima` | tiempo actual y prevision en vivo (Open-Meteo) | **deshabilitado**; habilitar con `/allow web` |

La confirmacion muestra el comando o el archivo con sus primeras lineas y acepta:

- `s` -> solo esta vez
- `t` -> **todo ese tipo durante la sesion** (equivale a `/allow shell`)
- `N` -> cancelar

Comandos de la sesion:

| Comando | Efecto |
|---|---|
| `/allow` | permite todo el resto de la sesion, incluido el acceso externo |
| `/allow shell` / `/allow write` / `/allow web` | permite solo ese tipo |
| `/ask` | vuelve a pedir confirmacion |
| `/tools` | tabla de herramientas y permisos actuales |
| `/reset` | borra el historial |
| `/effort off\|low\|high\|xhigh` | razonamiento |
| `/temp 0.8` | temperatura |
| `/img <ruta>` | adjunta una imagen al siguiente mensaje (requiere mmproj) |

Detalles de seguridad:

- Todo se resuelve contra `--root`; leer o escribir fuera pide permiso aparte.
- Las herramientas web/URL/clima no realizan solicitudes externas hasta que se habilite
  `web` con `/allow web` o `--allow web`; `/allow` y `--allow all` tambien lo habilitan
  explicitamente para esa sesion.
- El prompt de sistema lleva la **fecha y hora local** (con desplazamiento UTC), asi que el modelo no
  necesita ejecutar `Get-Date` para responder la hora.
- `clima` usa la API publica de Open-Meteo (geocodificacion + prevision), sin clave. Las peticiones
  HTTP reintentan 3 veces porque el DNS de Windows falla de forma intermitente aqui.
- `abrir_url` escapa acentos y espacios en la URL, y con `crudo=true` devuelve el cuerpo tal cual
  (util para APIs JSON/XML como Open-Meteo o Hacker News).
- Los comandos se ejecutan con `powershell -NoProfile` en la raiz, con timeout (120 s por defecto,
  max 600). No hay lista blanca: la proteccion es la confirmacion. Para un agente autonomo,
  usa `--allow shell` solo en una carpeta de pruebas.
- La salida de cada herramienta se recorta a 6000 caracteres y el historial se poda al acercarse
  al contexto del servidor, para no desbordar los 128k.
- Con un quant de 2 bits el tool calling acierta en esquemas simples (verificado), pero se equivoca
  mas con herramientas de muchos parametros. Para uso intensivo de agente, `UD-IQ3_XXS` es mejor.

## Usar desde OpenCode

Hay dos OpenCode instalados en esta maquina y **no comparten formato de config**:

| Cliente | Version | Archivo | Comando |
|---|---|---|---|
| App de escritorio | V2 (2.3.2) | `opencode.jsonc` (V2) | abre la app en la carpeta del proyecto |
| CLI de terminal | V1 (1.18.35) | `opencode.v1.jsonc` | `opencode` |

`opencode_mode.ps1` activa uno u otro (solo puede haber un `opencode.jsonc`):

```powershell
.\opencode_mode.ps1        # ver modo actual
.\opencode_mode.ps1 v2     # app de escritorio / opencode2
.\opencode_mode.ps1 v1     # CLI `opencode`
```

El cambio copia la plantilla `opencode.v<Target>.jsonc` sobre `opencode.jsonc` (antes
guarda un `.bak` con fecha). Por eso las plantillas deben estar sincronizadas con los
bloques que uses (MCP, permisos, etc.): si la plantilla pierde un bloque, el script
avisa y ese bloque desaparece de la config activa hasta restaurar el backup.

**App de escritorio (V2, recomendado).** Ya esta activo el modo v2 y validado: el modelo aparece
como `local/qwen4`.

El proveedor `local` esta definido en el **config global**, no en el del proyecto:

```
%USERPROFILE%\.config\opencode\opencode.jsonc
```

Es importante: si el bloque `providers` esta solo en el `opencode.jsonc` de una carpeta, el modelo
**desaparece al abrir un chat en otro proyecto**. Con el global aparece en todos.

Abre OpenCode en la raiz del proyecto y elige `/models` -> **Qwen4-35B-A3B IQ2_XS (64k)**
(`local/qwen4`).

### Inicio bajo demanda y apagado por inactividad

El icono **OpenCode** del escritorio y el acceso directo **OpenCode (Qwen automatico)** del
menu Inicio inician el proxy local solo al abrir la app.
El proxy escucha en `127.0.0.1:8082`; `llama-server` sigue usando `127.0.0.1:8080`.
Consultar la lista de modelos no carga Qwen: el servidor arranca cuando se envia la primera
peticion a `local/qwen4`. La primera respuesta espera a que el modelo cargue (hasta 15 minutos).
El perfil automatico de escritorio usa 128k de contexto, KV q4_0, cache MoE de 1024 MiB y
vision desactivada. Es el ajuste para sesiones largas; el prefill tarda mas cuando se envian
prompts grandes.

Despues de cada respuesta, el temporizador vuelve a cinco minutos. Si no llegan mas peticiones
a Qwen, el proxy detiene el `llama-server` que el mismo inicio y libera la VRAM. Las peticiones
a otros proveedores no reinician el temporizador. Al cerrar OpenCode, tambien se cierra el proxy.
Si `llama-server` ya estaba iniciado manualmente, el proxy lo usa pero no lo apaga.
El lanzador acepta `-IdleSeconds 300` para cambiar el tiempo de apagado.

Para obtener este comportamiento, abre OpenCode desde el icono **OpenCode** del escritorio o
el acceso directo **OpenCode (Qwen automatico)** del menu Inicio. El acceso normal **OpenCode**
del menu Inicio puede ser restaurado por el instalador y abrir la app directamente; si lo usas,
el proxy no se inicia. Se conserva **OpenCode (directo)** para abrir la app sin el proxy; ese
modo no puede usar `local/qwen4` a menos que arranques el proxy por separado. El CLI V1 mantiene
el flujo manual: arranca `run_server.ps1` directamente antes de usar `local/qwen4`.

### Ver estado y velocidad en vivo

`estado_modelo.py` consulta el proxy y `llama-server` sin dependencias externas y
muestra modelo/cuantizacion, contexto, temperaturas y muestreo, VRAM/uso de GPU y,
si hay una peticion activa, tokens de prompt/cache/generados y tokens por segundo:

```powershell
python "F:\IA en local\qwen4-lab\estado_modelo.py"          # foto + 2 s de muestreo
python "F:\IA en local\qwen4-lab\estado_modelo.py" --muestreo 0  # solo foto
python "F:\IA en local\qwen4-lab\estado_modelo.py" --seguir      # refresco continuo
```

Tambien se puede abrir con doble clic **`F:\IA en local\Estado Qwen4.bat`**
(acceso directo **Estado Qwen4** en el escritorio): muestra la configuracion de
arranque y actualiza cada segundo el estado, los tokens y los tok/s. El bloque
de parametros (modelo, contexto, muestreo y flags) se repite cada 10 s para que
no se pierda al desplazarse; se puede cambiar con `--cabecera-cada <segundos>`
(0 = solo al inicio). No inicia ni detiene el modelo; si no esta cargado, abre
OpenCode o `Cargar Qwen4.bat`.

Tambien se pueden consultar a mano los endpoints locales:
`http://127.0.0.1:8082/health` (estado del proxy), `http://127.0.0.1:8080/props`
(configuracion del modelo), `http://127.0.0.1:8080/slots` (peticion activa y
tokens) y `nvidia-smi` para GPU/VRAM. En el perfil `long` actual (128k, KV q4_0,
cache 1024) lo normal es ~35-37 t/s en prompts cortos y ~19 t/s con el contexto
lleno; el prefill a 6k ronda ~380 t/s y a 64-100k ~195 t/s.

### Endpoints del proxy

El proxy escucha en `127.0.0.1:8082` y reenvia todo lo demas a `llama-server` en
`127.0.0.1:8080`. Opciones utiles de `opencode_proxy.py`:

| Opcion | Defecto | Uso |
|---|---|---|
| `--listen-port` / `--backend-port` | 8082 / 8080 | puertos local y del backend |
| `--profile` | `work` | perfil que pasa a `run_server.ps1` (`fast`, `work`, `long`) |
| `--idle-seconds` | 300 | apagado del backend propio tras inactividad |
| `--startup-timeout` | 900 | maxima espera a que `llama-server` este listo |
| `--vision-mode` | `auto` | `auto` cambia a vision solo si la peticion trae imagen; `on`/`off` lo fijan |
| `--owner-pid` | - | si ese proceso muere, el proxy se cierra y apaga el backend |
| `--server-script` / `--server-exe` | obligatorios | ruta de `run_server.ps1` y del exe |

Ademas de `/v1/*`, `/health`, `/props`, etc., el proxy expone endpoints de control
(solo en `127.0.0.1`):

| Endpoint | Efecto |
|---|---|
| `GET /health` | estado del proxy (`proxy: ok`, peticiones activas, modo vision, handoff) |
| `GET /v1/models` | lista `qwen4` sin arrancar el backend |
| `POST /_sleep` o `/_unload` | apaga el backend propiedad del proxy; `?wait=1` espera a que terminen las peticiones activas (409 si estan ocupadas) |
| `POST /_handoff` | como `/_sleep`, pero ademas reserva Qwen para otra tarea pesada (p. ej. TTS/Chatterbox): bloquea nuevas peticiones de chat con HTTP 503 y caduca a las 6 h |
| `POST /_resume` | recarga el backend y libera el handoff; si falla devuelve 503 |
| `POST /_release` (o `/_handoff/release`) | libera la reserva **sin** recargar Qwen; la siguiente peticion lo arranca. Sirve para desbloquear a mano si un TTS se cerro sin llamar a `/_resume` |
| `POST /_shutdown` | cierra el proxy y, si es suyo, apaga `llama-server` |

Un backend arrancado a mano (no propiedad del proxy) se reutiliza pero el proxy no lo
apaga; por eso `/_handoff` responde 409 con `external_backend` en ese caso.

El `opencode.jsonc` del proyecto solo fija `"model": "local/qwen4"` y los permisos. Si quieres que
`qwen4` sea el modelo por defecto **en todas partes**, anade tambien `"model": "local/qwen4"` al
config global.

Para comprobar que el modelo esta disponible en una carpeta:

```powershell
cd "F:\cualquier\proyecto"
opencode-cli models | Select-String local/qwen4
```

Con eso OpenCode le da al modelo **todas sus herramientas**: leer/editar archivos, glob, grep,
shell, webfetch, websearch, subagentes y MCP. No hay que escribir nada mas.

**CLI de terminal (V1).** Cambia a modo v1, arranca el CLI y elige `local/qwen4`:

```powershell
.\opencode_mode.ps1 v1
cd "F:\IA en local"
opencode            # pide confirmacion para cada comando
opencode --auto     # permite los comandos durante esa sesion (peligroso)
```

Permisos de comandos:

- V2: `shell` esta en **ask**; cada comando pide aprobacion. En el dialogo, *Allow once*
  aprueba solo ese comando y *Allow always* guarda una regla de prefijo para el proyecto
  (por ejemplo `shell: git status * -> allow`).
- V1: `bash` esta en **ask**; `--auto` lo permite durante la sesion sin tocar la config.
- `dir`, `where`, `type`, `git status/diff/log` y `python --version` ya estan permitidos porque
  son de solo lectura (solo en la config V2).
- Para volver atras en V2, borra la regla guardada o edita `permissions` en `opencode.jsonc`.

Notas:

- El contexto anunciado es 131072 en V2 y V1. Si arrancas el servidor con otra ventana, ajusta
  `limit.context` en `opencode.v2.jsonc` y `opencode.v1.jsonc` (y vuelve a activar el modo).
- El primer prompt de una sesion puede tardar: el prefill va a ~195 t/s en contexto largo.
- `limit.output` es 16384. Para esta prueba el proxy limita `max_tokens` y `max_completion_tokens`
  a 16384, y llama.cpp permite hasta 8192 tokens de razonamiento con esfuerzo alto. Ambos son
  máximos: si se usan los 8192 tokens pensando, quedarán como máximo otros 8192 para la respuesta.
  El razonamiento se conserva entre turnos.
- `streamUsage` esta activado: OpenCode usa el bloque de uso final cuando el servidor lo manda.
  Si usas un build que no lo haga, ponlo en `false` en `opencode.v2.jsonc` y en el config global.
- La config declara entrada de imagen: puedes adjuntar capturas en OpenCode si arrancaste el servidor
  con `-Mmproj`. Sin mmproj, quita `"image"` de `capabilities.input` o no adjuntes imágenes.
- La app de escritorio y el CLI V1 no pueden usar el modelo a la vez con la misma config activa;
  cambia de modo antes de arrancar el que vayas a usar.

## Llama Chat (la pagina web del servidor)

`http://127.0.0.1:8080` sirve **Llama Chat**, el chat con interfaz grafica. Por defecto es solo
conversacion: **no tiene herramientas**, asi que si le pides el clima o buscar en internet contesta
que no tiene acceso. En esa pantalla es cierto: no las tiene.

Para darselas, arranca con `-WebTools`:

```powershell
.\run_server.ps1 -Ctx 131072 -MoeCache 1024 -Ctk q4_0 -Ctv q4_0 -WebTools
```

Eso pasa `--tools all` y habilita `read_file`, `file_glob_search`, `grep_search`,
`exec_shell_command`, `write_file`, `edit_file`, `get_info` y `background_task`. Con
`exec_shell_command` puede usar `curl`/`Invoke-RestMethod` para consultar APIs, clima o cualquier
web.

La primera vez aparece un dialogo **"Allow use of exec_shell_command?"**. Si lo deniegas (o lo
cierras), el modelo concluye "no tengo internet" porque le acaban de bloquear la herramienta. Las
opciones:

- `Allow once`: solo esa llamada.
- Flecha junto a `Allow once`: **Always allow exec_shell_command** (recomendado) o **Always allow
  all tools from Server Tools**.
- Menu `Auto` (abajo, junto al modelo): `Bypass permissions` ejecuta todo sin preguntar.

Seguridad: `--tools all` ejecuta comandos **en este PC**, y `Bypass` acepta cualquier llamada. Un
texto malicioso en una web consultada podria intentar colar comandos. Manten el servidor en
`127.0.0.1` (asi esta por defecto), usa `Always allow` en vez de `Bypass` si te vale, y no visites
paginas desconocidas con Bypass activo.

Verificado: con `-WebTools` y "Always allow exec_shell_command", la pregunta "cuanto marca el
termometro en Bogota" respondio "13 C con lluvias" usando `curl https://wttr.in/Bogota?format=j1`.

## Donde esta alojada la web y donde se guardan los chats

`http://127.0.0.1:8080` **no es un proyecto aparte**: lo sirve el propio `llama-server`. La interfaz
"Llama Chat" va compilada dentro del binario; no existe ninguna carpeta `webui` en disco.

| Que | Ruta |
|---|---|
| Servidor que responde en `8080` | `C:\llm\llama.cpp\b13146\llama-server.exe` (~10 KB, solo lanzador) |
| Codigo real + web incrustada | `C:\llm\llama.cpp\b13146\llama-server-impl.dll` (~10 MB) |
| Codigo fuente de la web | repo `llama.cpp`, carpeta `tools/server/webui` (SvelteKit) |
| Scripts de este laboratorio | `F:\IA en local\qwen4-lab\` (no contiene HTML/JS de la web) |
| Modelo y mmproj | `C:\llm\models\qwen4\` |

Comprobado buscando cadenas en el binario: `llama-server-impl.dll` contiene `index.html`,
`_app/immutable/...` y `Llama Chat`. Para modificarla habria que recompilar `llama.cpp`; aqui no hace
falta.

Los chats (`#/chat/<uuid>`) **se guardan en el navegador**, no en el servidor:

- Origen: `http://127.0.0.1:8080`
- IndexedDB: `LlamaUi`
- Claves en `localStorage`: `LlamaUi.conversationTabs`, `LlamaUi.config`, `LlamaUi.userOverrides`

Consecuencias:

- El historial pertenece al navegador que abrio la conversacion. Abrir la misma URL en otro navegador
  no muestra esos chats.
- Borrar los datos del sitio o usar modo incognito elimina el historial.
- El servidor no expone un endpoint `/conversations`: los chats no estan en `C:\llm`.
- El UUID de la URL identifica la conversacion dentro de ese navegador; no es un archivo.

## Que significan los flags

| Flag | Para que sirve |
|---|---|
| `-ngl 99` | todas las capas no-MoE a la GPU |
| `-cmoe` | todos los expertos a RAM |
| `--moe-cache-mib N` | cache en VRAM de los expertos mas usados (la palanca grande) |
| `--moe-cache-cpu-share 0.99` | los fallos de cache se calculan en CPU (mejor en PCIe x16) |
| `-ot per_layer_token_embd=CPU` | el Engram no ocupa VRAM |
| `--lazy-mode auto` | el Engram se lee del NVMe bajo demanda |
| `--fit off` | evita que el autofit llene la VRAM y congele el escritorio |
| `-c 32768 -ctk q8_0 -ctv q8_0` | contexto 32k con KV de 8 bits (~340MB) |
| `--spec-type draft-mtp --spec-draft-n-max 2` | speculative decoding con la cabeza MTP incluida |
| `-t 6 -tb 6` | 6 nucleos fisicos del Ryzen 3600 |

## Notas de medida

- **La RAM "En uso" no sube al cargar el modelo.** Con `--load-mode mmap` los pesos son paginas mapeadas
  del fichero: Windows las cuenta como *standby*/cache, no como memoria privada. Es lo esperado y lo
  deseable con 32 GB. Lo que si sube es la VRAM y el WorkingSet del proceso.
- Carga medida en esta maquina: **~2 min** (12.06 GiB mapeados, cache de expertos reservada).
- Presupuesto real de VRAM: el escritorio ocupa ~1450-1470 MB, asi que quedan ~4.6 GB para llama.cpp.
  Cada MB de `--moe-cache-mib` se suma directamente: 1024 MB de cache dejaron el proceso en ~4630 MB.
- Aviso del motor: `tensor overrides to CPU are used with mmap enabled - consider --load-mode none`.
  Merece compararse, pero `--load-mode none` carga el Engram en RAM (no hay 12 GB libres) -> usar con cuidado.

## Smoke test inicial (ctx 8k, cache 1024)

RTX 2060 6GB, b13146 CUDA 12.4, UD-IQ2_XS, `-c 8192`, `--moe-cache-mib 1024`, MTP n-max 2, `-t 6`.
3 runs por caso, mediana del decode:

| caso | TTFT | prefill | decode | out tok | VRAM |
|---|---|---|---|---|---|
| chat_es | 1.01 s | 63 t/s | **27.4 t/s** | 133 | 4667 MB |
| codigo | 1.23 s | 67 t/s | **36.5 t/s** | 400 | 4666 MB |
| tool_call | 1.29 s | 71 t/s | **40.1 t/s** | 31 | 4653 MB |
| razonamiento | 1.10 s | 76 t/s | **38.9 t/s** | 293 | 4653 MB |
| contexto_8k | 16.28 s | **381 t/s** | 27.9 t/s | 9 | 4686 MB |
| resumen | 1.38 s | 137 t/s | **39.5 t/s** | 250 | 4697 MB |

Ya en el primer intento se supera el objetivo de 20-30 t/s. Dos observaciones:

- El prefill de prompts cortos (~60 t/s) esta dominado por el coste fijo por peticion; con 6k tokens
  reales sube a **~380 t/s**.
- El speculative decoding con la cabeza MTP funciona muy bien: aceptacion 0.66-1.00, longitud media
  2.3-3.0 tokens. Es lo que empuja el decode de ~16 t/s a ~40 t/s.

## Resultado final a 32k (maxima velocidad)

`-c 32768`, `--moe-cache-mib 1536`, `--moe-cache-cpu-share 0.99`, MTP `n-max 2`, `-t 6`, `-fa on`.
3 runs por caso, mediana del decode:

| caso | TTFT | prefill | decode | out tok | VRAM |
|---|---|---|---|---|---|
| chat_es | 1.32 s | 70 t/s | 25.9 t/s | 133 | 5358 MB |
| codigo | 1.10 s | 78 t/s | **42.8 t/s** | 400 | 5297 MB |
| tool_call | 1.26 s | 73 t/s | 39.1 t/s | 31 | 5282 MB |
| razonamiento | 1.03 s | 82 t/s | **42.2 t/s** | 486 | 5300 MB |
| contexto_8k | 16.01 s | **385 t/s** | 29.6 t/s | 9 | 5306 MB |
| resumen | 1.40 s | 145 t/s | **42.4 t/s** | 250 | 5306 MB |

VRAM pico 5358 MB de 6144 (escritorio incluido) -> ~780 MB de margen.

### Comparativa del barrido (media de 3 runs / run caliente)

| Configuracion | decode medio | run 3 | prefill | VRAM |
|---|---|---|---|---|
| `-n-cpu-moe 36` (split estatico) | 24.8 t/s | 25.1 | 59 t/s | 5426 MB |
| cache 1280 | 34.3 t/s | 42.1 | 64 t/s | 5486 MB |
| **cache 1536** | 37.3 t/s | 41.8 | 73 t/s | 5700 MB |
| cache 1792 | 39.0 t/s | 42.5 | 77 t/s | 5809 MB |
| cache 2048, MTP off | 31.0 t/s | 34.0 | 83 t/s | 5613 MB |
| cache 2048, MTP 1 | 33.7 t/s | 37.5 | 72 t/s | 5815 MB |
| cache 2048, MTP 2 | 36.3 t/s | 39.1 | 73 t/s | 5753 MB |

Lecciones:

- La cache dinamica de expertos (`-cmoe --moe-cache-mib`) da **~1.7x** frente al split estatico.
- Por encima de 1280 MB no hay ganancia medible (todo ~42 t/s en caliente); 1536 deja mas margen de VRAM.
- MTP aporta **~+15% de decode** y cuesta ~10 t/s de prefill. Merece la pena en chat.
- El run 1 de cada arranque es mas lento: la cache de expertos tarda en llenarse. `tune.py` ya calienta
  con dos pasadas antes de medir.

## Escalado de contexto (medido)

Misma configuracion (`-cmoe`, MTP 2, `-t 6`), cambiando solo `-c`, el KV y la cache.
Decode "corto" = prompt pequeno (no depende de la ventana); "profundidad" = con el contexto lleno.

| Ventana | KV | Cache | Decode corto (codigo) | Decode a profundidad | Prefill prof. | VRAM pico | Libre |
|---|---|---|---|---|---|---|---|
| 32k | q8_0 | 1536 | 42.8 t/s | 29.6 @ 6k | 385 t/s | 5358 MB | 786 MB |
| 64k | q8_0 | 1536 | 36.9 | 22.7 @ 32k | 325 t/s | 5800 MB | 344 MB |
| **128k** | **q4_0** | **1024** | **36.9** | 18.7 @ 64k | 193 t/s | **5731 MB** | **413 MB** |
| 128k | q4_0 | 1536 | 31.4 | 18.7 @ 64k | 193 t/s | 5925 MB | 219 MB |
| 200k | q4_0 | 1024 | 34.9 | 19.7 @ 100k | 199 t/s | 5900 MB | 244 MB |
| 200k | q4_0 | 768 | 31.7 | -- | -- | 5876 MB | 268 MB |
| 256k | q4_0 | 512 | 29.3 | -- | -- | 5902 MB | 242 MB |

Conclusiones:

- **La ventana no cuesta velocidad, cuesta VRAM.** Con 200k reservados y un prompt corto se generan
  34.9 t/s, igual que con 64k. Lo que baja la velocidad son los tokens que hay dentro: de 29.6 t/s
  a 6k hasta ~19 t/s a 100k.
- El coste real del contexto largo es el **prefill**: 385 t/s a 6k, ~195 t/s a 64k-100k. Un prompt de
  100k tarda ~8,5 min en procesarse.
- A partir de 64k la VRAM se estabiliza en ~5,9 GB: bajar la cache de 1024 a 768 no libera memoria
  (solo cuesta velocidad). Los buffers que crecen con el contexto se comen el ahorro.
- **OpenCode queda configurado a 128k + KV q4_0 + cache 1024** -> el doble de ventana para
  sesiones largas; a cambio, usa KV de menor precision y pierde ~5% de decode en prompts cortos.
- Si priorizas velocidad y sesiones cortas, **64k + KV q8_0 + cache 1536** es mas rapido con
  prompts profundos y deja mas margen de VRAM (`-Profile work` y `limit.context` 65536).
- 256k solo tiene sentido si de verdad lo necesitas: exige cache 512 y cae a 29.3 t/s.

Perfiles listos para usar:

```powershell
# Perfil work (mas rapido en sesiones cortas): 64k, KV q8_0, cache 1536
.\run_server.ps1 -Profile work

# Mas contexto: perfil long (128k, KV q4_0/q4_0, cache 1024)
.\run_server.ps1 -Profile long

# Maxima velocidad: perfil fast (32k, KV q8_0, cache 1536)
.\run_server.ps1 -Profile fast

# Maximo contexto util: 200k, ~35 t/s, 244 MB libres
.\run_server.ps1 -Ctx 204800 -MoeCache 1024 -Ctk q4_0 -Ctv q4_0

# 256k (solo si hace falta): ~29 t/s, 242 MB libres
.\run_server.ps1 -Ctx 262144 -MoeCache 512 -Ctk q4_0 -Ctv q4_0

# Con vision (mmproj en CPU: misma VRAM)
.\run_server.ps1 -Profile long -Vision
```

> `-Profile long` usa 128k con KV q4_0/q4_0 y cache 1024, la configuracion de la fila 128k de la
> tabla. Medido el 2026-12-11 (sin vision): 39.6 t/s en codigo, 26.5 t/s a 6k y 380.7 t/s de prefill.
> Si prefieres K q8_0, pasalo explicitamente (`-Ctk q8_0`): gasta mas VRAM y pierde ~10-14% de decode.

## Vision

El modelo es multimodal, pero el codificador de imagen va aparte: sin `mmproj` no ve nada.

```
C:\llm\models\qwen4\mmproj\mmproj-Qwen4-35B-A3B-Q8_0.gguf   614 MB
```

`run_server.ps1` lo activa **por defecto** si el archivo existe (con `-NoVision` se desactiva) y lo deja
en **CPU** (`--no-mmproj-offload`) para no romper el presupuesto de VRAM: 614 MB en GPU no caben junto a
la cache de 1024. Medido con vision activa: **5734 MB de VRAM**, igual que sin ella; solo tarda algo
mas en codificar la imagen (una vez por imagen).

Si al enviar una imagen recibes **HTTP 500**, el servidor esta arrancado sin vision. Comprueba:

```powershell
(Invoke-WebRequest http://127.0.0.1:8080/props -UseBasicParsing).Content |
  ConvertFrom-Json | Select-Object mmproj_path,modalities
```

`vision` debe ser `True` y `mmproj_path` apuntar al `.gguf`. El aviso `No existe el mmproj ... arranco
SIN vision` en el log tambien lo delata.

Prueba objetiva incluida (genera un PNG con franjas rojo/verde/azul, sin dependencias):

```powershell
python vision_test.py
python vision_test.py --image "C:\ruta\foto.jpg"
```

Resultado real con IQ2_XS: identifica las tres franjas y su orden. Tambien sirve para leer texto de
capturas o describir fotos, que es el uso practico en un agente.

Con el servidor arrancado con vision puedes enviar imagenes desde los tres clientes:

```powershell
python chat.py --image "C:\ruta\captura.png"     # o /img dentro del chat
python agent.py --image "C:\ruta\captura.png"    # o /img dentro del agente
opencode run -f "C:\ruta\captura.png" "describe esto"
```

## Fiabilidad de tool calling (toolbench)

`toolbench.py` manda 8 peticiones con esquema de herramientas y valida **nombre, JSON, tipos y
valores** (no ejecuta nada). Casos: leer, crear en subcarpeta, anexar, rango de lineas, git status,
buscar en internet, no usar herramienta y ruta relativa.

```powershell
python toolbench.py --label "IQ2_XS" --runs 2
```

| Quant | Tool calling | Decode (codigo 400 tok) | VRAM |
|---|---|---|---|
| **UD-IQ2_XS** | **16/16 (100%)** | **36.9 t/s** | 5789 MB |
| UD-IQ3_XXS | 16/16 (100%) | 30.0 t/s | 5805 MB |

Conclusion: el IQ3 no mejora la fiabilidad de tool calling en estos esquemas, y cuesta ~20% de
velocidad: el primer shard (sin el Engram compartido) pasa de 12,95 GB a 17,2 GB; los totales son
22,8 GiB frente a 26,8 GiB. Para agentes, IQ2_XS es la eleccion; IQ3 solo si priorizas calidad de
redaccion/razonamiento sobre velocidad.

El resultado corrige la impresion inicial: con esquemas claros, el quant de 2 bits elige bien la
herramienta y rellena los argumentos. Los dos primeros "fallos" eran del test (no aceptaba
`Add-Content` como forma valida de anexar, y exigia `notas.txt` en el caso de `README.md`).


> Nota: KV q4_0 reduce precision del cache de atencion. Para 32k/64k se puede mantener q8_0 sin coste
> de memoria apreciable; a partir de 128k q4_0 es la unica forma de que quepa con cache razonable.

## Pruebas

Las pruebas no necesitan GPU ni `llama-server` (usan un backend falso para el proxy):

```powershell
cd "F:\IA en local\qwen4-lab"
python -B -m unittest test_opencode_proxy test_lab_tools -v
```

`test_opencode_proxy.py` cubre el proxy: arranque bajo demanda, apagado por
inactividad, vision automatica, streaming y handoff. `test_lab_tools.py` cubre
utilidades sin red: recorte de historial, casos y metricas de bench, herramientas
del agente (lectura, grep, escritura con permiso) y el PNG de `vision_test.py`.
El script `check_all.ps1` de la raiz ejecuta automaticamente las pruebas de
`qwen4-lab` junto con las del resto del monorepo.

## Criterios de exito

- decode >= 20 t/s en prompt corto (reasoning off)
- decode >= 15 t/s a 32k de contexto
- prefill >= 150 t/s
- VRAM pico < 5600 MB en 32k, < 6000 MB en 64k y ~5900 MB en 128k (deja margen al escritorio)
- sin OOM, sin swap y sin errores Xid

## Problemas conocidos

| Sintoma | Causa / solucion |
|---|---|
| Primer request muy lento (20-30s) | JIT de PTX en sm_75. Se descarta el primer run. |
| Crash al cargar en sm_75 | Bug de kernels Turing en builds recientes: probar build anterior, `-fa off` o binario Vulkan. |
| `CUDA out of memory` | bajar `--moe-cache-mib` (1536/1024), bajar `-c` a 16384, cerrar apps con GPU. |
| Tirones y velocidad muy baja | el modelo o el Engram estan en un HDD; moverlos al NVMe. |
| `unknown argument: --fit` | build antiguo: quitar `--fit` y ajustar `-ngl`/`-ot` a mano. |
| Respuestas truncadas en razonamiento | subir `max_tokens` del caso o usar `/effort low`. |
| Llama Chat dice "no tengo internet" | arrancado sin `-WebTools`, o el dialogo de permiso quedo en Deny. Ver seccion Llama Chat. |
| Llama Chat no encuentra la carpeta | boton `Set working directory`: las herramientas usan el cwd del servidor. |
| El servidor muere al cerrar la terminal | usar `-Detach` (proceso creado por WMI, independiente del shell). |
| `local/qwen4` no aparece al cambiar de proyecto/chat | el bloque `providers` estaba solo en el config del proyecto; moverlo al global `%USERPROFILE%\.config\opencode\opencode.jsonc`. |
| Qwen devuelve 503 "reservado para Chatterbox" | quedó un handoff de TTS sin cerrar; ejecuta `Invoke-RestMethod -Method Post http://127.0.0.1:8082/_release` o espera a que caduque la reserva (6 h). |

## Referencias

- Modelo: https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF (Apache 2.0)
- GGUFs oficiales: https://huggingface.co/ggml-org/Qwen4-35B-A3B-GGUF
- Soporte Qwen4 en llama.cpp: PR #33626
- Reporte 6GB Turing (1660 Super, 42 t/s con cache): gist `Cavemanmining/1660-super-hot-expert-cache-qwen4-35b-a3b`
