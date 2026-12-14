# Informe base: llama.cpp + Qwen4 (estado antes de Strata)

Fecha: 2026-12-13. Este documento es una foto del estado real de la instalación
existente. Se guarda como referencia para comparar con Strata. **No se ha
modificado nada de llama.cpp para escribirlo.**

## 1. Hardware y sistema

| Elemento | Valor |
|---|---|
| GPU | NVIDIA GeForce RTX 2060, 6144 MiB (sm_75, Turing), driver 621.14 |
| VRAM libre en reposo | ~5237 MiB |
| CPU | AMD Ryzen 5 3600 (6 núcleos / 12 hilos) |
| RAM | 31.9 GB (32 GB DDR4 3200) |
| Disco C: | 121.3 GB libres |
| SO | Windows 11 |

## 2. Motor actual: llama.cpp

| Elemento | Valor real |
|---|---|
| Binario | `C:\llm\llama.cpp\b13146\llama-server.exe` |
| Versión/build | b13146 (incluye `llama-server-impl.dll`, `ggml-cuda.dll`, CUDA 12) |
| Lanzador | `F:\IA en local\Cargar Qwen4.bat` → `qwen4-lab\start_qwen_console.ps1` → `qwen4-lab\opencode_proxy.py` + `qwen4-lab\run_server.ps1` |
| Proxy | `127.0.0.1:8082` (OpenAI-compatible, carga bajo demanda) |
| Backend | `127.0.0.1:8080` (llama-server) |
| Perfil | `long` (128k, KV q4_0, MoE cache 1024 MiB, sin visión) |

## 3. Modelo y pesos

| Elemento | Valor real |
|---|---|
| Modelo | Qwen4-35B-A3B (MoE 35B totales, ~3B activos) |
| Formato | GGUF, 2 shards + mmproj |
| Cuantización | **UD-IQ2_XS** (Unsloth Dynamic, ~2 bits con tensores selectivos en más bits) |
| Shard 1 | `C:\llm\models\qwen4\UD-IQ2_XS\Qwen4-35B-A3B-UD-IQ2_XS-00001-of-00002.gguf` — 12 954 108 000 B |
| Shard 2 | `...-00002-of-00002.gguf` — 11 520 258 240 B (tabla PLE / n-gram) |
| Visión | `mmproj-Qwen4-35B-A3B-Q8_0.gguf` — 614 194 208 B |
| Total en disco | ≈ 25.1 GB |
| Plantilla de chat | La del GGUF con `--jinja` (thinking/reasoning nativo de Qwen4) |

Nota verificada: el tamaño del shard 2 coincide exactamente con el que la
documentación de Strata declara como tabla PLE compartida por todas las
cuantizaciones Unsloth (11 520 258 240 B), lo que abre la puerta a reutilizarlo.

## 4. Parámetros de ejecución de llama-server

Comando efectivo (`run_server.ps1`, perfil `long`):

```
-m <shard1> -ngl 99 -ot per_layer_token_embd=CPU --load-mode mmap --lazy-mode auto
-fa on --jinja -np 1 -c 131072 -ctk q4_0 -ctv q4_0
-b 1024 -ub 512 -t 6 -tb 6
--alias qwen4 --host 127.0.0.1 --port 8080
--temp 1.0 --top-p 0.95 --top-k 20 --min-p 0.0
--reasoning on --reasoning-effort high --reasoning-preserve
--reasoning-budget 8192 --reasoning-budget-message "..."
-cmoe --moe-cache-mib 1024 --moe-cache-cpu-share 0.99
--spec-type draft-mtp --spec-draft-n-max 2
--cache-reuse 256          (se desactiva con mmproj/visión)
--fit off
```

| Parámetro | Valor |
|---|---|
| Contexto | 131 072 tokens |
| KV cache | q4_0 / q4_0 |
| Batch / ubatch | 1024 / 512 |
| Hilos | 6 |
| Offload GPU | 99 capas; `per_layer_token_embd` forzado a CPU |
| Caché MoE | 1024 MiB, 99 % en CPU |
| MTP (draft) | activo, 2 drafts |
| Temperature | 1.0 |
| Top P | 0.95 |
| Top K | 20 |
| Min P | 0.0 |
| Repeat penalty | 1.0 (por defecto; sin penalización) |
| Presence penalty | 0.0 |
| Max tokens salida | 16 384 (lo impone el proxy y el límite de OpenCode) |
| Reasoning | on, effort high, presupuesto 8192, preservar thinking |

El proxy `opencode_proxy.py` reescribe cada petición de chat para forzar:
`reasoning_effort="high"`, `preserve_thinking=true`, `enable_thinking=true` y
`max_tokens<=16384`. No toca temperature/top_p/top_k.

## 5. Configuración de OpenCode

| Elemento | Valor real |
|---|---|
| Versión CLI | opencode-ai 1.18.35 (V1) |
| App | OpenCode Desktop en modo **V2** (`opencode.jsonc` con `providers`) |
| Config global | `C:\Users\JaimeJaker\.config\opencode\opencode.jsonc` |
| Proveedor | `local` → `@opencode/ai/providers/openai-compatible` |
| baseURL | `http://127.0.0.1:8082/v1` (proxy → 8080) |
| Modelo | `local/qwen4` — "Qwen4-35B-A3B IQ2_XS (128k)" |
| Capacidades declaradas | tools=true, input text+image, output text |
| Límites | contexto 131 072, salida 16 384 |
| Compatibilidad | `maxTokensField: max_tokens`, `streamUsage: true` |
| Timeouts | header 900 000 ms, chunk 600 000 ms |
| Plantilla V1 | `opencode.v1.jsonc` → `http://127.0.0.1:8080/v1`, tool_call/reasoning/attachment |

### Herramientas (las aporta OpenCode, no el modelo)

- Shell/terminal con permisos `ask` (lectura `dir`, `where`, `type`, git status/diff/log y algunos python permitidos).
- Lectura, creación y edición de archivos.
- Búsqueda de archivos (glob) y de texto (grep).
- webfetch / búsqueda web.
- Subagentes (task/explore/general).
- MCP `video-vision` (tipo local, `protocol: legacy`, `codemode: false`) con
  timeout de ejecución 3 600 000 ms.

## 6. Rendimiento medido realmente (llama.cpp, IQ2_XS, 128k, KV q4_0)

De `qwen4-lab/results/bench-runs.csv` (runs del 2026-12-12, mismas condiciones):

| Caso | TTFT | Prefill tok/s | Decode tok/s | Prompt tok | Salida tok | VRAM MB | RAM GB |
|---|---:|---:|---:|---:|---:|---:|---:|
| chat_es | 1.35 s | 61.5 | 28.7 | 58 | 137 | 5 726–5 887 | 19.0–19.4 |
| código | 1.33 s | 64.9–69.3 | 31.6–37.1 | 76 | 400 | 5 887 | 21.4–22.6 |
| contexto_8k | 19.2 s | 324 | 24.6–27.6 | 6 159 | 9 | 5 887 | 23.4 |

Observaciones reales: el modelo ocupa ~5.9 GB de VRAM (casi toda la tarjeta) y
entre 19 y 23.4 GB de RAM con el contexto de 128k. El arranque se hace bajo
demanda desde el proxy y se apaga por inactividad.

## 7. Riesgos detectados para Strata (antes de instalar)

1. La RTX 2060 es sm_75: Strata la clasifica como "compiled" (motor compilado,
   no validado publicamente con este modelo), no "tested".
2. La cuantización UD-IQ2_XS **no** está en la lista de builds oficiales de
   Strata para Qwen4 (UD-Q4_K_XL, UD-IQ4_XS, UD-IQ3_XXS, UD-Q5/Q6/Q8_K_XL y
   GSQ-RCO). Habrá que probar `--model-path` (Strata acepta cuantizaciones
   propias de un modelo que soporta) y, si el intake la rechaza, decidir con el
   usuario antes de descargar otro pack.
3. Strata recomienda 64 GB de RAM para la ruta GGUF de Qwen4; este equipo tiene
   32 GB. Es un aviso, no un bloqueo, pero puede obligar a leer expertos del SSD.
4. El paquete oficial "Compact" (.strata, 11.49 GB) sí está pensado para 6 GiB
   de VRAM en CUDA, pero es otro formato/cuantización (no los mismos bytes).
