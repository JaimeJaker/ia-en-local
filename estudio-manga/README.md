# Estudio Manga

Toolkit local para convertir páginas de manga/manhwa en guiones, narración y
vídeos con paneles. Todo el flujo puede ejecutarse sin servicios externos.

## Scripts

| Script | Función |
|---|---|
| `herramientas/nuevo_proyecto.py` | Crea la estructura y `proyecto.json`. |
| `herramientas/cortar.py` | Divide páginas o tiras en recortes. |
| `herramientas/paneles.py` | Numera paneles y crea hojas de contacto. |
| `herramientas/guion_lotes.py` | Genera lotes de guion con Qwen4 y valida IDs existentes. |
| `herramientas/fusionar_guion.py` | Fusiona lotes en `guion.json`. |
| `herramientas/audio.py` | Construye `narracion.wav` y `build/timeline.json`; soporta Edge, líneas y Chatterbox. |
| `pipeline/assets.py` | Crea fondos y primeros planos. |
| `pipeline/render.py` | Renderiza el borrador/final con Ken Burns, subtítulos y música opcional con ducking. |
| `herramientas/verificar_mp4.py` | Comprueba resolución, FPS, duración y pista de audio. |

## Ejecución típica

```powershell
python .\herramientas\nuevo_proyecto.py --destino "F:\proyectos\ejemplo"
python .\herramientas\paneles.py --proyecto "F:\proyectos\ejemplo"
python .\herramientas\guion_lotes.py --proyecto "F:\proyectos\ejemplo"
python .\herramientas\fusionar_guion.py --proyecto "F:\proyectos\ejemplo"
python .\herramientas\audio.py --proyecto "F:\proyectos\ejemplo" --modo chatterbox
python .\pipeline\assets.py --proyecto "F:\proyectos\ejemplo"
python .\pipeline\render.py --proyecto "F:\proyectos\ejemplo" --escala 0.5
```

## Voz Chatterbox

`proyecto.json` admite las claves opcionales:

```json
{
  "voz_chatterbox": "Voz integrada",
  "perfil_voz": "Neutral",
  "usar_director": false,
  "musica": "musica/bgm.mp3",
  "musica_db": -22
}
```
