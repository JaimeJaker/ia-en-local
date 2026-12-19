---
name: estudio-manga
description: Usar cuando el usuario pida crear, editar, completar o renderizar un proyecto de manga con estudio-manga (CBZ, paneles, guion, audio, timeline, borrador o render final).
---

# Estudio manga local

Contexto: `F:\IA en local\estudio-manga\` (herramientas, pipeline, prompts y
pruebas). Documentación detallada en `estudio-manga\README.md`. Reglas
generales del repositorio en `AGENTS.md`.

## Orden correcto del pipeline

```text
CBZ/páginas → paneles → guion → WAV → timeline → assets → borrador → QA → final
```

Comandos manuales típicos (desde `F:\IA en local\estudio-manga`):

```powershell
python .\herramientas\nuevo_proyecto.py --destino "F:\proyectos\ejemplo" --cbz "F:\cbz\capitulo.cbz"
python .\herramientas\extraer_cbz.py --cbz "F:\manga\capitulo.cbz" --proyecto "F:\proyectos\ejemplo" --limpiar
python .\herramientas\cortar.py --proyecto "F:\proyectos\ejemplo"
python .\herramientas\paneles.py --proyecto "F:\proyectos\ejemplo"
python .\herramientas\guion_lotes.py --proyecto "F:\proyectos\ejemplo"
python .\herramientas\fusionar_guion.py --proyecto "F:\proyectos\ejemplo"
python .\herramientas\audio.py --proyecto "F:\proyectos\ejemplo" --modo chatterbox
python .\pipeline\assets.py --proyecto "F:\proyectos\ejemplo"
python .\pipeline\render.py --proyecto "F:\proyectos\ejemplo" --escala 0.5
```

- No uses `extraer_cbz.py --limpiar` ni sobrescribas nada sin confirmación del
  usuario; sin `--limpiar` se conservan las páginas existentes.
- `extraer_cbz.py` limita a 2 GiB y 10 000 páginas por defecto.
- Revisa `revision\cortes_*.png` antes de continuar. Para layouts irregulares,
  crea `paneles_manual.json` en el proyecto con cajas `[x0, y0, x1, y1]` por
  archivo (ejemplo en `estudio-manga\README.md`).
- La dirección de lectura por defecto es `rtl`; se cambia en `proyecto.json`
  (`"direccion_lectura": "ltr"`) o con `cortar.py --direccion-lectura ltr`.

## Guion y proyecto

- `proyecto.json` admite `voz_chatterbox`, `perfil_voz`, `usar_director`,
  `direccion_lectura`, `whisper_model_path`, `whisper_device`,
  `whisper_compute_type`, `sfx` y `musica` (ver skill `audio-local`).
- `guion.json`: cada línea admite `texto`, `paneles` (1 a 4 IDs existentes),
  `pausa` (0,2–0,8 s) y opcionalmente `rotulo` o `caption` con el nombre del
  personaje (texto u objeto `{"texto", "color", "posicion", "tamano"}`;
  posiciones: `inferior_izquierda`, `inferior_derecha`,
  `superior_izquierda`, `superior_derecha`).
- `guion_lotes.py` trabaja contra el servidor local compatible con OpenAI
  (Qwen4); el modelo solo puede usar IDs de panel existentes de cada hoja de
  contacto. `fusionar_guion.py` conserva `rotulo`.
- `audio.py --modo`: `lineas`, `chatterbox` o `narracion` (alineación con
  faster-whisper local y `whisper_model_path` ya descargado). `--modo edge`
  está retirado y termina con error: no se usa Edge TTS ni voz online.

## Voz y seguridad

- La voz la genera el usuario con Chatterbox cuando Qwen esté cerrado; el
  agente no arranca `voz-tts` con Qwen activo. Sigue la skill
  `voz-tts-local` para el flujo en dos sesiones y las guardas
  (`estudio_local.py status-runtime` / `guard`).
- Si el proyecto usa director automático, el proxy local `127.0.0.1:8082`
  debe estar disponible.

## Render, QA y revisión visual

- Borrador: `pipeline\render.py --escala 0.5`; después revisa con
  `/revisar-render` o la skill `estudio-local-qa`. No pases a render final sin
  revisar el borrador.
- `render.py` escribe `<slug>_render_report.json`; cualquier discrepancia de QA
  (resolución, FPS, audio o duración fuera de un fotograma) hace que termine
  con error.
- Tras el render ejecuta QA profundo (`blackdetect`, `freezedetect`,
  `silencedetect`, `ebur128`) y una revisión visual automática **solo de los
  tramos sospechosos** (no del vídeo completo), con `video_detail` del MCP
  `video-vision` o, si no está disponible, con FFmpeg (`origen: "ffmpeg"`).
  Guarda `<slug>_revision_visual.json` y carpetas `T01...` con fotogramas y
  `hoja_contacto.jpg`.
- `--burn` incrusta subtítulos si FFmpeg incluye libass; los `.srt` y `.ass` se
  generan siempre.
- QA manual: `python "F:\IA en local\estudio_local.py" qa "<mp4>" --width <w> --height <h> --fps <fps> [--deep] [--revision-visual]`.

## Reglas

- Todo local: sin APIs de pago, Edge TTS ni servicios externos. No uses
  `shell=True` desde Python; usa `shell=False` (y `npx.cmd`/`npm.cmd` si hace
  falta en Remotion).
- No borres originales, `paginas/`, `hojas/` ni WAV del usuario.
- Pruebas del módulo: `python -B -m unittest -v test_plan2.py` desde
  `estudio-manga`.
