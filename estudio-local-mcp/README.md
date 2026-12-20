# estudio-local-mcp

Servidor MCP local `estudio-local` para OpenCode. Expone como herramientas
estructuradas las operaciones de solo lectura de `estudio_local.py`, para que
Qwen pueda consultar el estado local, validar manifiestos y lanzar QA u OCR sin
pasar por `shell` ni pedir confirmaciones.

No arranca ni detiene modelos (Qwen, Chatterbox, llama-server o Gradio), no
renderiza y no ejecuta el pipeline `run`. No usa servicios externos.

## Herramientas

| Tool | Entrada | Resultado |
|---|---|---|
| `diagnose` | ninguna | FFmpeg/FFprobe, GPU, procesos, disco, Tesseract y recursos (`compartido.coordinator.diagnose`). |
| `validate` | `path` (manifiesto `proyecto.local.json` o carpeta) | Manifiesto validado en JSON (`local-media-project/v1`). |
| `status` | `path` (manifiesto o carpeta) | `ok`, estado, etapas, etapas fallidas y vigencia de artefactos (`current`, `missing`, `changed`, `unverified`). |
| `qa` | `path` y opcionalmente `width`, `height`, `fps`, `no_audio`, `deep`, `black_min`, `freeze_min`, `silence_min`, `revision_visual`, `sin_mcp` | `passed`, metadatos FFprobe, hallazgos, avisos y resumen de la revisión visual si se pidió. Un QA con hallazgos no es error de la tool: devuelve `passed: false`. |
| `ocr` | `path` (imagen) y `language` opcional (por defecto `spa`) | Texto OCR local con Tesseract y aviso de posibles errores. |

OpenCode prefija los nombres con el servidor (`estudio-local_diagnose`,
`estudio-local_validate`, `estudio-local_status`, `estudio-local_qa`,
`estudio-local_ocr`) igual que `video-vision_video_configure`.

Notas:

- `validate`, `status`, `diagnose` y `ocr` no escriben archivos.
- `qa` con `revision_visual=true` guarda, como el comando CLI equivalente, un
  informe `*_revision_visual.json` y hojas de contacto junto al vídeo revisado.
- `sin_mcp=true` hace que la revisión visual use FFmpeg en lugar de
  `video_detail`; por defecto intenta `video_detail` y cae a FFmpeg si falla.
- Los errores de argumentos, rutas inexistentes o herramientas ausentes se
  devuelven como resultado MCP con `isError: true` y texto legible.

## Activar el servidor en OpenCode

Añade este bloque dentro de `mcp.servers` en `opencode.jsonc` y en
`opencode.v2.jsonc` (el agente no puede editar esas configuraciones por las
reglas `edit: deny`; aplícalo a mano):

```jsonc
"estudio-local": {
  "type": "local",
  "cwd": ".",
  "command": [
    "powershell.exe",
    "-NoProfile",
    "-ExecutionPolicy",
    "Bypass",
    "-File",
    "estudio-local-mcp/run_mcp.ps1"
  ],
  "protocol": "legacy",
  "codemode": false
}
```

Los argumentos de las tools no necesitan reglas de permisos adicionales: al ser
tools MCP no pasan por `shell`.

## Lanzador y entorno

`run_mcp.ps1` lee `paths.ps1`/`paths.local.json`, usa el Python de
`venv_video_vision` si existe (si no, `python` del PATH) y exporta
`VIDEO_FFMPEG`/`VIDEO_FFPROBE` para FFmpeg. El servidor solo requiere la
biblioteca estándar de Python; Tesseract es opcional para `ocr` y FFmpeg/FFprobe
para `qa`.

## Pruebas offline

```powershell
python -B -m unittest -v estudio-local-mcp\tests\test_estudio_local_mcp_server.py
```

Las pruebas simulan FFmpeg, Tesseract y la revisión visual; no cargan modelos ni
escriben fuera de carpetas temporales.
