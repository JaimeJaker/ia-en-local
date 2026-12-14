# Comparación: llama.cpp vs Strata con Qwen4-35B-A3B

Fecha: 2026-12-13/14. Hardware: RTX 2060 6 GB (sm_75), Ryzen 5 3600, 32 GB
RAM, Windows 11. Todos los datos de este documento son medidas reales de este
equipo; lo que no se pudo medir se dice explícitamente.

> **Estado actual (2026-12-14):** tras esta comparación se **desinstaló Strata**
> y se borraron sus datos; el equipo se quedó con **llama.cpp**. Este documento
> se conserva como referencia de lo medido. Los apartados 1–2, 4.1 y 6
> describen una instalación de Strata que ya no está presente.

## 1. Qué se instaló y qué se conservó

| Elemento | llama.cpp (existente) | Strata (nuevo) |
|---|---|---|
| Versión | b13146 (CUDA) | Terminal 0.2.30, motor 0.1.79 (cuda13) |
| Ruta | `C:\llm\llama.cpp\b13146` | `%LOCALAPPDATA%\Strata` |
| Pesos | `C:\llm\models\qwen4\UD-IQ2_XS` (24,5 GB) | `...\Strata\Strata-data\models\qwen4-35b-a3b` |
| Cuantización | UD-IQ2_XS (~2 bits, Unsloth) | UD-IQ3_XXS (~3 bits, Unsloth) |
| Tabla PLE / shard 2 | 11,52 GB propios | **reutiliza el mismo archivo** (SHA-256 idéntico) |
| Visión | mmproj Q8_0, apagada en perfil `long` | apagada (se descargó su lector, 0,90 GB) |
| Contexto | 131 072, KV q4_0 | 131 072, KV q4_0 |
| Servidor | 8080 (llama-server) tras proxy 8082 | 8080 directo |

Nada de la instalación de llama.cpp se modificó: ni binarios, ni GGUF, ni
scripts. Strata se instaló por usuario (sin admin) en su propia carpeta.

### Por qué no se usó el mismo archivo de pesos

Strata rechaza oficialmente `UD-IQ2_XS` para Qwen4:

```
strata launch --model-path "C:\llm\models\qwen4\UD-IQ2_XS"
→ These files cannot be used as they are (this is not a model size Strata knows)
```

El catálogo de huellas de Strata identifica GGUF por número y tipos de tensor
(1224 tensores para sus modelos; este Qwen4 tiene 911) y para la familia
`qwen4-35b-a3b` solo admite sus builds publicados: Compact/Balanced/Ultra
(`.strata`), UD-Q4_K_XL, UD-IQ4_XS, UD-IQ3_XXS, UD-Q5/Q6/Q8_K_XL y GSQ-RCO.
No existe opción de forzar una cuantización ajena.

Se eligió **UD-IQ3_XXS** porque:
- es el GGUF oficial más pequeño que Strata acepta (shard 1: 17,2 GB),
- su tabla PLE (shard 2, IQ4_NL, 11 520 258 240 B, SHA-256 `419b9385…c4b4`)
  es **byte a byte la misma** que la del UD-IQ2_XS ya presente, así que se
  reutilizó por hardlink sin volver a descargarla,
- no exige descargar MTP (apagado); el lector de imágenes se descargó igual
  (0,90 GB) aunque la visión quede apagada.

Descarga real de Strata: ≈ 18,1 GB (shard 1 de 17,21 GB + lector de 0,90 GB)
más 0,76 GB del motor CUDA. Frente a los 26,8 GB del pack Compact o los
24,7 GB del shard 1 del UD-Q4_K_XL.

## 2. Configuración efectiva

Línea real del motor (tomada de `...\Strata\launch\ud-iq3_xxs-128k.engine.log`):

```
strata.exe --serve
  --pack        ...\Strata-data\packs\qwen4-35b-a3b-ud-iq3_xxs
  --native      ...\models\qwen4-35b-a3b\trunk40-UD-IQ3_XXS.gguf
  --native-dense-gguf ...\trunk40-UD-IQ3_XXS.gguf
  --ple-gguf    ...\models\qwen4-35b-a3b\Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf   (shard 2 reutilizado)
  --expert-profile ...\expert-profile-40x256.bin
  --expert-cache auto --prefill 4096 --vram-reserve-mib 640
  --kv q4_0 --spec 2 --max-context 131072 --kv-resident 8192
  --conversation-cache-min-free-mib 7168
```

| Parámetro | Strata (real) | llama.cpp (real) |
|---|---|---|
| Contexto | 131 072 | 131 072 |
| KV | q4_0; 8 192 celdas en VRAM, el resto en RAM fijada | q4_0, en VRAM |
| Expertos | pack nativo + caché automática: 697 slots (0,90 GiB de VRAM); 5 workers de CPU | `--cmoe --moe-cache-mib 1024 --moe-cache-cpu-share 0.99` |
| Prefill | 4 096 (`--prefill`, con reparto a CPU) | `-b 1024 -ub 512` |
| Paralelo | 1 | `-np 1` |
| Sampling | 1.0 / 0.95 / 20 (lo declara `/props`) | `--temp 1.0 --top-p 0.95 --top-k 20 --min-p 0.0` |
| Razonamiento | effort high por defecto (se pidió high) | on, effort high, preserve, budget 8 192 |
| Borrador (MTP) | apagado (`--mtp off`) | `draft-mtp`, 2 drafts |
| Visión | apagada (aun así descargó el lector BF16, 0,90 GB) | apagada en perfil `long` |
| VRAM medida | 4 980–4 992 MB | 5 726–5 887 MB |
| RAM medida | 23,1 GB con 128k | 19,0–23,4 GB |

Espacio ocupado por Strata (datos reales en disco):

| Archivo | Tamaño |
|---|---:|
| shard 1 descargado (UD-IQ3_XXS) | 17,21 GB |
| lector de imágenes BF16 (descargado aunque la visión esté apagada) | 0,90 GB |
| vista trunk40 generada para el motor | 16,72 GB |
| pack de expertos generado | 0,80 GB |
| PLE (shard 2) | 0 GB nuevos: hardlink al archivo de llama.cpp |
| motor CUDA 0.1.79 | 0,76 GB |

Descarga nueva total: ≈ 18,1 GB de modelo + 0,76 GB de motor.

## 3. Las 8 pruebas

Arnés idéntico para los dos motores (`opencode run` V1, permisos `--auto`,
MCP `video-vision` conectado).

| # | Prueba | Strata | llama.cpp |
|---|---|---|---|
| 1 | Conexión | `/v1/models` 169 ms; chat 1,49 s (16 tok) | `/v1/models` 116 ms; chat 1,42 s (8 tok) |
| 2 | Generación | 29,6 t/s chat / 36,4 t/s código | 28,7 / 31,6–37,1 t/s |
| 3 | Lectura de archivo | correcto (`TORNADO-4821`), 37,4 s | correcto, 10,7 s |
| 4 | Modificación de archivo | diff correcto `10 → 25`, 86,7 s | diff correcto, 56,8 s |
| 5 | Terminal | `Python 3.15.0`, 29,5 s | `Python 3.15.0`, 12,3 s |
| 6 | Tool calling | 16/16 (100 %) | 16/16 (100 %) |
| 7 | Codificación autónoma | `es_primo` + `TODAS OK`, 43,1 s | `es_primo` + `TODAS OK`, 25,3 s |
| — | MCP `video-vision` | `video_setup` ejecutada, 49 s | `video_setup` ejecutada, 15,9 s |
| 8 | Contexto grande | needle ~6k correcto, TTFT 12,17 s | needle ~6k correcto, TTFT 19,23 s |

Detalle de las pruebas de agente en Strata (salida real en
`strata-lab/results/agent-strata.txt`; llama.cpp en `agent-llama.txt`):

- Lectura: los dos leyeron `datos.txt` y devolvieron solo `TORNADO-4821`.
- Modificación: los dos leyeron, editaron y verificaron; el archivo quedó con
  `"limite": 25` y nada más cambió.
- Terminal: los dos ejecutaron `python --version` y devolvieron
  `Python 3.15.0`.
- Codificación: los dos implementaron `es_primo` con divisores hasta √n, lo
  ejecutaron y la salida terminó en `TODAS OK` (8/8). Verificado también por
  fuera del agente.
- MCP: los dos llamaron a `video-vision_video_setup`; FFmpeg 9.1 y Whisper
  listos. Con Strata el informe avisa de que el modelo no declara visión (es
  correcto: se instaló con la visión apagada).

Tiempos de agente: con la cuantización de cada uno (IQ2_XS en llama.cpp frente
a IQ3_XXS en Strata), llama.cpp fue entre 1,8 y 3 veces más rápido en las
cuatro tareas con el mismo arnés. La sección 4.1 repite esto con pesos
idénticos para separar el efecto del motor del efecto de los bits.

## 4. Rendimiento medido (nivel motor)

Medido con `qwen4-lab/bench.py` contra cada servidor, mismos prompts y
`reasoning_effort=high` en ambos (llama.cpp lo fuerza su proxy; Strata lo
recibe en la petición).

| Caso | Motor | TTFT | Prefill | Decode | Tok salida | VRAM |
|---|---|---:|---:|---:|---:|---:|
| chat_es | Strata | 0,87 s | 75,8 t/s | **29,6 t/s** | 200 (tope) | 4 992 MB |
| chat_es | llama.cpp | 1,35 s | 61,5 t/s | **28,7 t/s** | 137 | 5 726–5 887 MB |
| codigo | Strata | 0,79 s | 67,1 t/s | **36,4 t/s** | 400 | 4 992 MB |
| codigo | llama.cpp | 1,33 s | 64,9–69,3 t/s | **31,6–37,1 t/s** | 400 | 5 887 MB |
| contexto_8k | Strata | 12,17 s | — | **39,0 t/s** | 40 | 4 980 MB |
| contexto_8k | llama.cpp | 19,23 s | 324 t/s | **24,6–27,6 t/s** | 9 | 5 887 MB |

Notas reales:
- En `chat_es` Strata agotó los 200 tokens (el razonamiento con effort high se
  los comió); llama.cpp terminó en 137. La velocidad de decode sigue siendo
  comparable, el texto no.
- En `contexto_8k` (needle de ~6 000 tokens) Strata respondió correctamente
  (`TORNADO-47-XY`) con TTFT de 12,17 s. Su campo `usage.prompt_tokens` decía
  `4`, así que el "prefill t/s" del banco no es calculable para Strata; el
  TTFT sí es real y es menor que el de llama.cpp pese a no tener MTP.
- Tool calling (`toolbench.py`, 8 casos × 2 pasadas, temp 0): **16/16 (100 %)**
  en Strata y **16/16 (100 %)** en llama.cpp.

### 4.1 Comparación con pesos idénticos

Para eliminar la variable de la cuantización, se sirvió **el mismo archivo
UD-IQ3_XXS** (el que descargó Strata) desde un segundo `llama-server` en el
puerto 8090, con el mismo perfil `long` y sin tocar la instalación original:
se crearon dos hardlinks con el nombre de split que llama.cpp espera
(`C:\llm\models\qwen4\UD-IQ3_XXS_PARIDAD`), sin copiar bytes.

| Caso | Strata (IQ3_XXS) | llama.cpp (IQ3_XXS) |
|---|---:|---:|
| chat_es — TTFT | 0,87 s | 1,82 s |
| chat_es — decode | **29,6 t/s** | 21,1 t/s |
| codigo — TTFT | 0,79 s | 1,78 s |
| codigo — decode | **36,4 t/s** | 21,3 t/s |
| contexto_8k — TTFT | **12,17 s** | 21,24 s |
| contexto_8k — decode | **39,0 t/s** | 24,8 t/s |
| tool calling | 16/16 | 16/16 |
| lectura de archivo | **37,4 s** | 58,1 s |
| modificación de archivo | 86,7 s | **22,8 s** |
| terminal | 29,5 s | **13,7 s** |
| codificación autónoma | 43,1 s | **30,7 s** |
| MCP `video-vision` | 49,0 s | **27,0 s** |
| VRAM | **4 980–4 992 MB** | 5 786–5 812 MB |

Con los mismos bits, la diferencia de decode ya no es “empate”: Strata es
entre 1,4 y 1,7 veces más rápido decodificando y tarda la mitad en el prompt
de ~6k. A cambio, su campo de uso de tokens en prompts largos no es fiable
(ver nota anterior).

En las tareas de agente, en cambio, llama.cpp sigue ganando 4 de 5 (edición,
terminal, autónoma y MCP) incluso con los mismos pesos; solo perdió la lectura
(58,1 s frente a 37,4 s). La causa probable es `--cache-reuse 256` y
razonamientos más cortos por turno. Son una sola pasada por prueba: la
varianza entre ejecuciones es alta, así que estas cifras de agente son
indicativas, no una media.

## 5. Uso en OpenCode

Los dos motores quedan como proveedores del mismo OpenCode, sin reescribir
nada al cambiar:

| Proveedor | Modelo | baseURL | Cuándo |
|---|---|---|---|
| `local` | `local/qwen4` | `http://127.0.0.1:8082/v1` (proxy bajo demanda) | por defecto del proyecto |
| `strata` | `strata/qwen4-35b-a3b-ud-iq3_xxs` | `http://127.0.0.1:8080/v1` (directo) | cuando Strata está sirviendo |

Qué se tocó:

- `C:\Users\JaimeJaker\.config\opencode\opencode.jsonc` (config global V2):
  se añadió el proveedor `strata` con `apiKey: "strata-local"`, límites
  131 072/16 384 y los mismos timeouts (900 s cabecera, 600 s chunk).
- `F:\IA en local\opencode.v1.jsonc` (plantilla CLI V1): se añadió el mismo
  proveedor en formato V1 (`provider`, `npm`, `tool_call`).
- No se cambió el modelo por defecto del proyecto (`local/qwen4`) ni los
  permisos ni el MCP.

Cómo se elige: `/models` en la app/CLI, o `-m strata/...` / `-m local/qwen4`
en `opencode run`. Strata no sustituye a llama.cpp: conviven, y el puerto 8080
lo usa uno u otro motor, nunca los dos a la vez en esta tarjeta de 6 GB.

Comprobación oficial: `strata connect opencode --check` reconoce el servidor y
propone exactamente ese bloque (modelo `strata/qwen4-35b-a3b-ud-iq3_xxs`,
`baseURL 127.0.0.1:8080/v1`, `apiKey strata-local`).

Herramientas y MCP: idénticos en las dos rutas (mismo binario de OpenCode,
mismos permisos, mismo servidor `video-vision`). La prueba MCP llamó a
`video_setup` con Strata y respondió correctamente.

## 6. Cómo arrancar cada motor

llama.cpp (lo de siempre):

```
F:\IA en local\Cargar Qwen4.bat
```

OpenCode usa `local/qwen4` (proxy 8082, carga bajo demanda).

Para repetir la comparación con pesos idénticos (ya montada, sin duplicar
bytes: dos hardlinks al mismo GGUF de Strata):

```
powershell -File "F:\IA en local\qwen4-lab\run_server.ps1" `
  -ModelDir C:\llm\models\qwen4\UD-IQ3_XXS_PARIDAD -Port 8090 -Profile long -Detach
```

OpenCode la usa como `parity/qwen4` (declarada solo en el arnés de pruebas,
no en la config global).

Strata:

```
strata launch --model ud-iq3_xxs --family qwen4-35b-a3b --context 128k \
  --kv q4_0 --vision off --mtp off --parallel 1 --effort high \
  --tune skip --access local --port 8080 --no-tui --yes
strata launch --stop        # para detenerlo
```

OpenCode usa `strata/qwen4-35b-a3b-ud-iq3_xxs`.

Los dos ocupan el puerto 8080 y casi toda la VRAM: en esta tarjeta se usa uno
u otro, no a la vez. Nada de llama.cpp se modificó ni se desinstaló.

## 7. Conclusiones

1. **Strata funciona en este equipo**: RTX 2060 de 6 GB, 32 GB de RAM,
   Windows 11. Arranca, sirve 128k, ejecuta herramientas, MCP y codificación
   autónoma. Las 8 pruebas pasan en los dos motores.
2. **No se pudo usar el mismo archivo de pesos**: Strata rechaza oficialmente
   `UD-IQ2_XS`. Se instaló `UD-IQ3_XXS` (misma familia Qwen4-35B-A3B, ~3 bits
   frente a ~2), que además tiene algo más de calidad. Se reutilizaron los
   11,52 GB de la tabla PLE (SHA-256 idéntico) y no se duplicó nada de
   llama.cpp.
3. **Efecto de la cuantización**: con IQ2_XS en llama.cpp el decode parecía
   empatado (28,7–37,1 t/s). Al servir el mismo IQ3_XXS en llama.cpp, este
   baja a 21,1–21,3 t/s; o sea, la primera comparación mezclaba motor y bits.
4. **Con pesos idénticos**: Strata decodifica 1,4–1,7 veces más rápido
   (29,6–39,0 vs 21,1–24,8 t/s), tarda la mitad en el prompt de ~6k
   (12,2 vs 21,2 s) y usa menos VRAM (4,98 vs 5,79 GB). llama.cpp, en cambio,
   sigue siendo más rápido en 4 de 5 tareas de agente (edición 22,8 vs 86,7 s,
   terminal 13,7 vs 29,5 s, autónoma 30,7 vs 43,1 s, MCP 27 vs 49 s), gracias
   a `--cache-reuse` y razonamientos más cortos por turno. Una sola pasada por
   prueba: cifras indicativas, con varianza alta.
5. **Memoria**: Strata usa 4,98 GB de VRAM frente a 5,73–5,89 GB de
   llama.cpp con IQ2_XS y 5,79 GB con IQ3_XXS, con RAM similar.
6. **OpenCode**: los dos motores son proveedores seleccionables del mismo
   OpenCode, con las mismas herramientas, permisos y MCP. llama.cpp sigue
   siendo el predeterminado del proyecto por su ventaja en bucles de agente.
7. **Límites reales de esta instalación Strata**: visión apagada, MTP apagado,
   KV q4_0 con solo 8 192 celdas en VRAM (el resto en RAM), y el lector de
   imágenes se descargó (0,90 GB) aunque no se use.
8. **Dato a vigilar**: el servidor de Strata reporta `usage.prompt_tokens = 4`
   en peticiones largas, así que su "prefill t/s" no es calculable con el
   banco actual; el TTFT y el decode sí son fiables.
