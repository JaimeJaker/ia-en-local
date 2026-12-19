# estudio-remotion — vídeos con Remotion en local

Proyecto [Remotion](https://www.remotion.dev/) 4.0.550 + React 19 + TypeScript
integrado en el estudio local para que Qwen4/OpenCode puedan crear y renderizar
vídeos sin servicios externos.

## Estructura

```
estudio-remotion/
├── src/
│   ├── Root.tsx        registro de composiciones (Prueba, Historia, Timeline)
│   ├── Historia.tsx    composición que consume los props de historia.json
│   ├── bloques.tsx     render de los 10 tipos de bloque de historia.json
│   ├── Timeline.tsx    subtítulos + audio para timeline.json (local-timeline/v1)
│   ├── audio/
│   │   ├── SfxTrack.tsx      reproduce los `sfx` normalizados de Historia/Timeline
│   │   ├── MusicaFondo.tsx   música con fundido de entrada/salida y bucle
│   │   └── SfxCueSheet.tsx   componente genérico para proyectos propios (carpeta `public/sfx/`)
│   ├── tipos.ts        tipos TypeScript de los props (incluye `SfxCue` y `MusicaFondoCue`)
│   ├── paleta.ts       colores y fuentes comunes
│   └── Prueba.tsx      composición de prueba 1920x1080, 30 fps, 90 frames
├── puente.py           puente Python: JSON -> props.json -> render -> QA -> manifiesto
├── test_puente.py      pruebas unitarias del puente
├── remotion.config.ts  configuración del CLI (rspack, jpeg, overwrite)
├── .agents/skills/     14 skills oficiales de Remotion para agentes
├── public/             recursos estáticos; public/jobs/<job>/ copias de audio y fotos
└── out/                renders de salida (ignorado por git)
```

## Navegador

Remotion renderiza con su propio **Chrome Headless Shell**
(`158.0.8127.2-remotion-v3`), descargado en:

```
node_modules/.remotion/chrome-headless-shell/158.0.8127.2-remotion-v3/win64/chrome-headless-shell-win64/chrome-headless-shell.exe
```

No hace falta Chrome instalado en el sistema. Si se reinstala `node_modules`,
recupera el navegador con:

```powershell
cmd /c "npx remotion browser ensure"
```

Si falla con `getaddrinfo ENOTFOUND remotion.media`, fuerza IPv4:

```powershell
cmd /c "set NODE_OPTIONS=--dns-result-order=ipv4first&& npx remotion browser ensure"
```

## Comandos

En este equipo PowerShell bloquea `npm.ps1`/`npx.ps1` por política de
ejecución, así que los comandos npm se lanzan con `cmd /c` desde
`F:\IA en local\estudio-remotion`:

```powershell
cd "F:\IA en local\estudio-remotion"

# Remotion Studio (vista previa en http://localhost:3000)
cmd /c "npm run dev"

# Listar composiciones
cmd /c "npx remotion compositions"

# Renderizar (el id es el de src/Root.tsx)
cmd /c "npx remotion render Prueba out/prueba.mp4"

# Revisión de tipos y lint
cmd /c "npm run lint"

# Actualizar Remotion
cmd /c "npx remotion upgrade"
```

Comprobar el MP4 resultante con el orquestador local:

```powershell
python "F:\IA en local\estudio_local.py" qa "F:\IA en local\estudio-remotion\out\prueba.mp4" --width 1920 --height 1080 --fps 30
```

## Integración con Qwen4/OpenCode

Las skills oficiales (`remotion-create`, `remotion-markup`, `remotion-render`,
`remotion-captions`, `remotion-elements`, `remotion-best-practices`, etc.)
están en `.agents/skills/` y `.claude/skills/`. OpenCode las detecta al abrir
el proyecto y Qwen4 las usa para escribir composiciones siguiendo las buenas
prácticas de Remotion.

## Puente `puente.py`: historia.json / timeline.json -> Remotion

`puente.py` normaliza los JSON del estudio local, copia el audio y las fotos a
`public/jobs/<job>/` (sin tocar los originales), escribe `<salida>.props.json`,
lanza `npx remotion render <Composición> <salida> --props=...`, valida el MP4
con `compartido.qa.check_video`, guarda `<salida>_render_report.json` y, si se
indica, registra artefactos y etapas (`render`, `qa`) en `proyecto.local.json`.

| Entrada | Composición | Props |
|---|---|---|
| `historia.json` (estudio-video) | `Historia` | `fps`, `ancho`, `alto`, `duracion`, `audio`, `sfx`, `musica`, `titulo`, `bloques` |
| `build/timeline.json` (`local-timeline/v1`) | `Timeline` | `fps`, `ancho`, `alto`, `total`, `audio`, `sfx`, `musica`, `cues` |

`audio` es la narración (opcional). `sfx` y `musica` también son opcionales:

- `sfx`: lista de efectos `{ "en": segundos | "frame": N, "archivo": "whoosh.wav", "volumen"?: 0-1 }`.
  Si `archivo` es un nombre simple se busca en `F:\IA en local\sfx-locales\wav\`;
  también vale una ruta relativa al JSON o una ruta absoluta local. Si falta
  `volumen`, se usa el `volumen_sugerido` de `sfx-locales\catalogo.json`
  (0,20–0,35; baja a 0,12–0,18 si coincide con voz).
- `musica`: objeto `{ "archivo"?: "pista.mp3" | "situacion"?: "estudio", "volumen"?: 0-1,
  "entrada"?: segundos, "salida"?: segundos, "bucle"?: true }`. `archivo` se busca en
  `F:\IA en local\musica-fondo\pistas\`; `situacion` elige la primera pista del catálogo
  con esa etiqueta. Si falta `volumen`, usa `volumen_con_voz` con narración y
  `volumen_sin_voz` sin ella. Fundidos por defecto: 0,5 s de entrada y 0,75 s de salida.
- El puente copia los recursos usados a `public/jobs/<job>/`, avisa y omite los
  archivos ausentes o tiempos fuera de duración, y guarda los cues normalizados en
  `<salida>.props.json`. `--sin-audio` solo quita la narración; `sfx` y `musica`
  siguen sonando y el QA exige pista de audio si hay cualquiera de los tres.
- Detalles y catálogos: `sfx-locales\README.md` y `musica-fondo\README.md`.

Bloques de `Historia` soportados: `titulo`, `capas`, `dos_paneles`, `tarjetas`,
`checks`, `cierre`, `linea_tiempo`, `codigo`, `grafica` y `diagrama`, con las
mismas claves y marcas temporales (`inicio`, `en`, `etiquetas_en`, `nota_en`,
`etapas...`) que `estudio-video/generador`. La duración se toma de `--duracion`,
de `historia.json` (`duracion`), del WAV de audio o de los bloques (cierre +
`espera`). Si falta el audio o la foto se avisa y el vídeo se genera igualmente.

### Uso

```powershell
$puente = "F:\IA en local\estudio-remotion\puente.py"

# 1. Borrador 960x540 con manifiesto (recomendado antes del final)
python $puente render --historia "F:\proyecto\historia.json" `
    --salida "F:\proyecto\out\borrador.mp4" --escala 0.5 `
    --manifiesto "F:\proyecto\proyecto.local.json"

# 2. Final 1920x1080
python $puente render --historia "F:\proyecto\historia.json" `
    --salida "F:\proyecto\out\final.mp4" `
    --manifiesto "F:\proyecto\proyecto.local.json"

# 3. Timeline de manga (audio autodetectado en build/voice/narracion.wav)
python $puente render --timeline "F:\manga\build\timeline.json" `
    --salida "F:\manga\out\subtitulos.mp4" --escala 0.5 `
    --audio "F:\manga\build\voice\narracion.wav" `
    --manifiesto "F:\manga\proyecto.local.json"

# Solo generar props.json (sin renderizar)
python $puente props --historia "F:\proyecto\historia.json" --salida "F:\proyecto\props.json"
```

Opciones de `render`: `--audio RUTA` (anula el audio de la entrada),
`--job NOMBRE` (carpeta en `public/jobs/`), `--fps 30`, `--duracion SEG`,
`--sin-audio`, `--composicion ID`, `--crf N`, `--concurrencia N`,
`--props RUTA`, `--manifiesto RUTA`, `--sin-qa`, `--solo-props`.

El manifiesto debe existir antes (`python estudio_local.py init --type video
--source <historia.json> --output <carpeta>`). El puente no crea manifiestos ni
modifica las fuentes; el código de salida es `1` si falla el render o si el QA
rechaza el MP4 (por ejemplo, resolución, FPS, duración o audio ausente).

### Pruebas

```powershell
python -B -m unittest -v "F:\IA en local\estudio-remotion\test_puente.py"
```

### Uso desde OpenCode

El comando `/crear-video-remotion` (`.opencode/commands/crear-video-remotion.md`)
guía a Qwen4 para validar la entrada, lanzar el borrador con `puente.py`,
revisarlo con `/revisar-render` y renderizar el final.

`/mi-video-remotion` (`.opencode/commands/mi-video-remotion.md`) es la plantilla
guiada para pedirlo desde la app de escritorio:

```text
/mi-video-remotion C:\proyectos\video 5\historia.json "C:\proyectos\video 5" "Mi vídeo" "explicativo y limpio"
```

Antes de renderizar pregunta qué audio usar (siempre preparado por ti con
Generador de Voz o grabación propia; el agente no carga Chatterbox para no
coincidir con Qwen en CPU/GPU), o si prefieres ir sin audio. Después valida la
entrada, crea el manifiesto si falta, lanza el borrador 540p, muestra el QA y
fotogramas en el chat, espera tu aprobación y luego renderiza el final 1080p.

### Animaciones 2D a medida (sin JSON de bloques)

Para vídeos con escenas propias, personajes articulados y SVG (no una secuencia
de bloques de `historia.json`), usa `/animacion-2d-remotion` con un brief basado
en `plantillas/animacion-2d.md`:

```powershell
# Copia plantillas/animacion-2d.md a videos\<slug>\brief.md y rellénalo.
# Después, desde OpenCode:
/animacion-2d-remotion F:\IA en local\estudio-remotion\videos\mi-video\brief.md
```

El comando pregunta la ruta de tu audio (preparado con Generador de Voz o
grabación propia) o si va sin audio; no carga Chatterbox mientras Qwen está
activo. Crea
`src/videos/<slug>/` en `.tsx`, registra la composición en `src/Root.tsx`,
comprueba lint, renderiza borrador 540p con fotogramas y QA, y al aprobar el
final 1080p en `out\<slug>.mp4`. Para crear un vídeo nuevo solo cambias el
brief; el resto del flujo es reutilizable.

## Librería de componentes y plantillas

Además de las composiciones con JSON (`Historia`, `Timeline`), el proyecto
incluye componentes reutilizables en `src/componentes/` y composiciones de
ejemplo registradas en `src/Root.tsx`:

| Composición | Componente | Props principales |
|---|---|---|
| `IntroOutro` | `TarjetaIntro` + `TarjetaOutro` | `titulo`, `subtitulo`, `kicker`, `pie`, `cierreTitulo`, `cierreTexto`, `siguiente`, `llamada`, `acento`, `duracion` |
| `Comparativa` | `Comparativa` | `cabecera`, `izquierda`/`derecha` (`titulo`, `color`, `puntos[]`), `veredicto` |
| `GraficoBarras` | `GraficoBarras` | `titulo`, `subtitulo`, `datos[]` (`etiqueta`, `valor`, `color`, `sufijo`), `maximo`, `unidad` |

Todas usan `duracion`, `fps`, `ancho` y `alto` opcionales vía
`calculateMetadata` (por defecto 5 s a 1920×1080 y 30 fps) y se pueden
renderizar sin tocar las composiciones existentes:

```powershell
cd "F:\IA en local\estudio-remotion"
cmd /c "npx remotion render IntroOutro out/intro_outro.mp4"
cmd /c "npx remotion render Comparativa out/comparativa.mp4"
cmd /c "npx remotion render GraficoBarras out/grafico.mp4"

# Con props propias
cmd /c "npx remotion render GraficoBarras out/datos.mp4 --props=datos.json"
```

Para reutilizarlos en un vídeo propio:

```tsx
import {
  TarjetaIntro,
  TarjetaOutro,
  Comparativa,
  GraficoBarras,
} from "../componentes";
```

`FondoAnimado` aporta el fondo con halos y rejilla; todos los componentes son
locales y deterministas (usan `spring`/`interpolate` de Remotion, sin recursos
externos). Los tipos de props están en `src/tipos.ts` (`IntroOutroProps`,
`ComparativaDemoProps`, `GraficoDemoProps`). `IntroOutro` reparte la duración
entre intro y outro; `Comparativa` admite dos o más puntos por lado;
`GraficoBarras` admite valores 0 o positivos y muestra el valor animado con
`sufijo` o `unidad`. Ejemplos de props y uso combinado en
`plantillas/componentes.md`.

## Licencia

Remotion es gratuito para particulares y empresas de hasta 3 empleados; para
equipos mayores se necesita licencia comercial (<https://www.remotion.dev/pricing>).
