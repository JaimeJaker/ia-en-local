# Plan de mejoras del agente local (OpenCode + Qwen4)

Fecha: 19-12-2026
Estado: **Fases 1–3 implementadas**; la Fase 3 requiere añadir el MCP nuevo
a la configuración a mano.

Este archivo guarda el plan completo para que no se pierda aunque se cierre la
sesión. Está versionado en Git dentro de `.opencode\`.

## Situación de partida (inventario verificado)

| Pieza | Antes de este plan |
|---|---|
| MCP | 1 servidor local (`video-vision`) con 8 tools: `video_info`, `video_transcribe`, `video_analyze`, `video_detail`, `video_frame`, `video_ocr`, `video_configure`, `video_setup` |
| Skills | 1 de proyecto (`video-perception`), 1 global (`video-manim`), 3 integradas (`browser`, `opencode`, `report`) y 14 oficiales de Remotion en `estudio-remotion\.agents\skills\` (solo referencia) |
| Comandos | 8 de proyecto + 2 globales |
| Subagentes propios | Ninguno (solo `explore` y `general` integrados) |
| Plugins | Ninguno |
| Permisos shell | Solo lectura muy básica permitida sin preguntar; el resto pide confirmación |

`qwen4-lab\agent.py` (8 tools) y Llama Chat (`--tools all`) son interfaces
aparte, no forman parte de OpenCode. Chatterbox/voz-tts tiene 0 tools, 0 skills
y 0 MCP: es un modelo TTS, no un agente.

## Criterios generales

- Todo local: sin servicios externos, Edge TTS, Remotion Lambda ni descargas.
- No instalar paquetes npm/pip nuevos sin permiso.
- No ejecutar Qwen y Chatterbox a la vez; los lanzadores y `guard_model.ps1`
  bloquean el arranque. El agente no arranca modelos de voz ni de texto.
- No sobrescribir ni borrar archivos del usuario.
- `opencode.jsonc`, `opencode.v2.jsonc` y la config global tienen reglas
  `edit: deny` para el agente: cualquier cambio de permisos lo aplica el usuario
  a mano (o lo autoriza expresamente). Las skills y comandos nuevos no
  necesitan tocar la configuración.
- Responder en español; cambios verificados con tests offline y `ruff`.

## Fase 1 — Skills y comandos de proyecto (implementada)

Objetivo: empaquetar como skills y comandos el conocimiento que ya existe en
los README, sin tocar código de las aplicaciones.

Archivos creados:

1. `.opencode\skills\voz-tts-local\SKILL.md`
   - Flujo en dos sesiones Qwen/Chatterbox, guardas, `batch_tts.py`,
     formatos de guion JSON/TXT, `--director`/`--reanudar`, tests offline.
2. `.opencode\skills\estudio-manga\SKILL.md`
   - Pipeline (CBZ → páginas → paneles → guion → WAV → timeline → assets →
     borrador), formato de `guion.json` y `proyecto.json`, QA y revisión visual.
3. `.opencode\skills\estudio-local-qa\SKILL.md`
   - Uso de `estudio_local.py` (`diagnose`, `status-runtime`, `guard`,
     `validate`, `run`, `qa`, `revision-visual`, `qa-project`, `ocr`), umbrales
     de `--deep` y cómo interpretar hallazgos.
4. `.opencode\skills\audio-local\SKILL.md`
   - Catálogos `sfx-locales` y `musica-fondo`, volúmenes, licencias, claves
     `sfx`/`musica` en `historia.json` y `timeline.json`, componentes Remotion.
5. `.opencode\commands\crear-voz.md` (`/crear-voz`)
   - Prepara `guion_chatterbox.json`/`.txt` y explica los pasos manuales sin
     arrancar Chatterbox.
6. `.opencode\commands\estado-proyecto.md` (`/estado-proyecto`)
   - Diagnóstico local + `status-runtime` + estado del manifiesto, solo lectura.

Documentación actualizada: `AGENTS.md`, `README.md`, `FLUJO_USUARIO.md`.

Pruebas: revisión de frontmatter/UTF-8 de los `.md` nuevos, tests existentes y
`ruff` (no hay cambios de código funcional).

## Fase 2 — Subagente y pulido de comandos (implementada, salvo permisos)

7. **Subagente `qa-local`** de solo lectura: ejecuta tests offline, `ruff` y QA
   de vídeo y devuelve un informe, para no ensuciar el contexto principal.
   - Archivo: `.opencode\agent\qa-local.md` (OpenCode V2 lo descubre con el
     patrón `{agent,agents}/**/*.md`; verificado con
     `opencode-cli.exe debug agents`).
   - Permisos del subagente: lectura/glob/grep permitidos; `edit`, `write`,
     `webfetch`, `websearch` y anidar subagentes denegados; `shell` pide
     confirmación salvo tests, `ruff`, `git status/diff/log`, lectura y
     comandos de solo lectura de `estudio_local.py`.
   - No arranca ni detiene modelos, no renderiza y no lanza el pipeline `run`.
8. **Comandos revisados**: `crear-manga`, `revisar-render`, `watch-video`,
   `crear-video-remotion`, `mi-video-remotion`, `animacion-2d-remotion` y
   `sfx-remotion` ahora cargan la skill correspondiente (`estudio-manga`,
   `video-perception`, `estudio-local-qa`, `voz-tts-local`, `audio-local`) sin
   duplicar las instrucciones largas.
9. **Permisos de solo lectura (pendiente: los aplica el usuario a mano)** en
   `opencode.jsonc` y `opencode.v2.jsonc`, dentro de `permissions` y **fuera**
   del bloque generado `// INICIO reglas_navegacion_qwen`:

   ```jsonc
   { "action": "shell", "resource": "*python.exe *estudio_local.py diagnose*", "effect": "allow" },
   { "action": "shell", "resource": "*python.exe *estudio_local.py status-runtime*", "effect": "allow" },
   { "action": "shell", "resource": "*python.exe *estudio_local.py validate*", "effect": "allow" },
   { "action": "shell", "resource": "*python.exe *estudio_local.py status*", "effect": "allow" },
   { "action": "shell", "resource": "*python.exe -m unittest*", "effect": "allow" },
   { "action": "shell", "resource": "*python -B -m unittest*", "effect": "allow" },
   { "action": "shell", "resource": "*ruff* check*", "effect": "allow" }
   ```

   Nota: el agente no puede editar esas configuraciones por la regla `edit:
   deny`; es intencionado. El subagente `qa-local` ya trae sus propios permisos
   y funciona sin tocar la configuración global.

## Fase 3 — MCP `estudio-local` (implementada; configuración pendiente del usuario)

10. **Servidor MCP `estudio-local`**: expone como tools estructuradas
    `diagnose`, `validate`, `status`, `qa` y `ocr` de `estudio_local.py`.
    - Solo lectura: no arranca ni detiene modelos, no renderiza ni ejecuta el
      pipeline `run`. `qa` con `revision_visual=true` guarda informe y hojas de
      contacto como el comando CLI equivalente.
    - Ventaja: Qwen llama a la tool sin pasar por `shell` y sin confirmaciones.
    - Archivos: `estudio-local-mcp\estudio_local_mcp_server.py` (JSON-RPC 2.0
      por stdin/stdout), `estudio-local-mcp\run_mcp.ps1` (usa
      `venv_video_vision` o `python` y exporta `VIDEO_FFMPEG`/`VIDEO_FFPROBE`),
      `estudio-local-mcp\README.md` y
      `estudio-local-mcp\tests\test_estudio_local_mcp_server.py`.
    - Se extrajo `resolve_manifest_path` a `compartido\workflow.py` y
      `estudio_local.py` lo reutiliza (sin cambiar su comportamiento CLI).
    - Pruebas: tests del MCP (protocolo, catálogo, validación de argumentos,
      `revision_visual`) y de `test_compartido.py`; `ruff check .` limpio.
    - **Pendiente del usuario**: añadir dentro de `mcp.servers` en
      `opencode.jsonc` y `opencode.v2.jsonc` (el agente no puede editarlos):

      ```jsonc
      "estudio-local": {
        "type": "local",
        "cwd": ".",
        "command": ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "estudio-local-mcp/run_mcp.ps1"],
        "protocol": "legacy",
        "codemode": false
      }
      ```

      Tools resultantes: `estudio-local_diagnose`, `estudio-local_validate`,
      `estudio-local_status`, `estudio-local_qa` y `estudio-local_ocr`.
11. No se recomiendan plugins npm nuevos: requieren permiso, añaden
    dependencias y mantenimiento; con MCP y skills es suficiente.

## Cómo retomar

- Leer este archivo y `AGENTS.md`.
- Las skills se cargan con la herramienta `skill` cuando la tarea coincide con
  su descripción; los comandos aparecen como `/crear-voz` y
  `/estado-proyecto`.
- Si se pierde el contexto de la sesión, pedir: «lee `.opencode\PLAN_MEJORAS.md`
  y seguimos en la fase pendiente».
