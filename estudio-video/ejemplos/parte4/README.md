# Parte 4 — Explicaciones de lo visto y conclusiones (Torre de densidades)

Video de la **parte 4** del trabajo de laboratorio *Estratificación de fluidos y
equilibrio hidrostático* (Grupo Lambda – Ingeniería Aplicada), hecho en **Manim**
y sincronizado con la narración real grabada por el estudiante.

## Resultado

- Video final: `Parte 4.mp4` (en la raíz de esta carpeta).
- **1920×1080, 30 fps, H.264 + AAC**, 16:9 (igual que las partes 1–3).
- Duración: **≈ 2:18** (la voz dura 135.7 s y la tarjeta final agrega un cierre).

## Estructura

```
video 3/
├── Guion.txt                  # guion escrito (no se toca)
├── guion.wav                  # narración original (no se toca)
├── Experimento.jpeg           # imagen del esquema (se inserta en el video)
├── audios/
│   ├── 04_conclusiones.wav     # copia recortada del audio (silencio inicial)
│   └── alineacion.json         # transcripción con tiempos (Whisper)
├── transcribir.py              # recorta el audio y genera alineacion.json
├── parte4.py                   # escena de Manim
├── manim.cfg                   # render.ps1 añade el ffmpeg portable
├── render.ps1                  # script de render
└── media/                      # salidas intermedias de Manim
```

## Cómo renderizar

```powershell
powershell -ExecutionPolicy Bypass -File .\render.ps1        # 1080p30
powershell -ExecutionPolicy Bypass -File .\render.ps1 l      # prueba rápida 480p15
powershell -ExecutionPolicy Bypass -File .\render.ps1 m      # 720p30
```

El script reutiliza el entorno de `..\videos\.pytools` (Python 3.13 + Manim 0.22
+ ffmpeg) y **no instala nada**. Si falta `audios/04_conclusiones.wav`, ejecuta
`transcribir.py` automáticamente antes de renderizar.

## Sincronización

1. `guion.wav` tiene **1.9 s de silencio al inicio**: `transcribir.py` recorta
   1.6 s, deja 0.3 s de aire y agrega 0.6 s al final.
2. La transcripción se hace con **faster-whisper** (`small`, español, timestamps
   por palabra) y se guarda en `audios/alineacion.json`.
3. En `parte4.py`, las constantes `C_*` son los segundos reales de cada idea:

| Constante | Tiempo | Narración |
|-----------|-------:|-----------|
| `C_ESQUEMA` | 4.6 | «Si miramos el esquema de la torre…» |
| `C_CAPAS` | 12.3 | «Miel, jabón líquido verde, agua teñida…» |
| `C_POLAR` | 18.9 | «Esto funciona porque el agua y el alcohol…» |
| `C_BARRERA` | 23.0 | «…el aceite, al ser apolar, actúa como barrera» |
| `C_TEMPORAL` | 30.4 | «Sin embargo, con el tiempo, por difusión…» |
| `C_INTERFASES` | 36.5 | «…no son permanentes» |
| `C_VISCOSIDAD` | 40.4 | «También vimos que la viscosidad…» |
| `C_SUAVE` | 45.6 | «…despacio y con apoyo» |
| `C_RECIPIENTE` | 50.1 | «Además, el recipiente marcó la diferencia…» |
| `C_VIDRIO` | 54.5 | «…el frasco de vidrio transparente…» |
| `C_VASO` | 63.5 | «…el vaso plástico translúcido…» |
| `C_HALO` | 69.7 | «…un tono rosado arriba» |
| `C_SOLIDOS` | 74.7 | «En cuanto a los sólidos…» |
| `C_TORNILLO` | 79.9 | «El tornillo metálico…» |
| `C_ALMENDRA` | 84.6 | «La almendra queda en una posición intermedia…» |
| `C_BOLA` | 93.1 | «La bola plástica se estabiliza…» |
| `C_TAPA` | 98.1 | «La tapa plástica, al atrapar aire…» |
| `C_CONCLUSION` | 104.5 | «Como conclusión, comprobamos…» |
| `C_ORDEN` | 108.6 | «…respetando el orden de densidades» |
| `C_APOLAR` | 113.5 | «…vertiendo suavemente y usando una capa apolar» |
| `C_TIEMPO` | 117.4 | «…tiempo, miscibilidad y envase» |
| `C_MEJORAS` | 122.7 | «Para mejorar las futuras pruebas…» |
| `C_GRADUADOS` | 127.1 | «…recipientes graduados, pipeta…» |
| `C_DENSIDADES` | 130.0 | «…calcular densidades reales» |

Si se vuelve a grabar la voz: se reemplaza `guion.wav`, se borra
`audios/04_conclusiones.wav` y se corre `transcribir.py`; después se ajustan los
`C_*` con los nuevos tiempos.

## Guion visual

| Bloque | Qué se ve |
|--------|-----------|
| Título | «Explicaciones y conclusiones», Parte 4 · Torre de densidades |
| Esquema | Torre vectorial de 5 capas + foto real; etiquetas con densidades (1.42 / 1.06 / 1.00 / 0.92 / 0.86 g/cm³) apareciendo de abajo hacia arriba |
| Polaridad | Agua y alcohol (polares, miscibles) → el aceite entra como barrera apolar → sello **TEMPORAL** por difusión y tensoactivos |
| Vertido | Dos frascos: vertido brusco (turbulencia, ✗) vs. suave por la pared (capas nítidas, ✓) |
| Recipiente | Frasco de vidrio (nítido) vs. vaso plástico estrecho (difuso + halo rosado) |
| Sólidos | Tornillo al fondo, almendra suspendida jabón/agua, bola en aceite/alcohol, tapa flotando (densidad aparente) |
| Cierre | 5 checks de conclusiones, panel «Para mejorar» y tarjeta final «Gracias» |

## Notas técnicas

1. **Manim 0.22** con `ImageMobject` para la foto y `Text` (Pango/Arial) para
   todo el texto: sin LaTeX, así que no depende de TinyTeX.
2. Sincronización con `self.renderer.time` + `wait_until`, igual que en los
   proyectos `videos/` y `videos 2/`.
3. Los tiempos nunca se adelantan: si una animación se pasa, el siguiente
   `wait_until` no espera y todo el bloque se corre; por eso las animaciones son
   cortas (0.3–0.5 s).
4. El audio se agrega con `add_sound`; Manim mezcla el WAV con el video
   directamente (AAC 48 kHz).
