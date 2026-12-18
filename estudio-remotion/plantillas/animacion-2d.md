# ANIMACIÓN 2D: <TÍTULO>

- **Slug:** `<slug-kebab>` (carpeta del código: `estudio-remotion/src/videos/<slug>/`)
- **Composición:** `<NombrePascalCase>` (se registra en `src/Root.tsx`)
- **Duración:** `<N>` s (`<N*fps>` frames a `<fps>` fps)
- **Resolución:** 1920 × 1080
- **Salida:** `estudio-remotion/out/<slug>.mp4`
- **Modo:** `<revisar borrador antes del final | autónomo>`
- **Estilo visual:** `<animación 2D minimalista, paleta, trazo, sombras, transiciones>`
- **Personajes / componentes:** `<Stickman, Computer, Window, FileIcon, Button, Background...>`
- **Audio:** `<audio propio: ruta WAV/MP3 o carpeta | sin audio>` (el audio siempre lo prepara el usuario; el agente no carga Chatterbox)

## HISTORIA

### ESCENA 1 · <NOMBRE> (0-10 s)

<Qué se ve: escenario, personajes, objetos, acciones y cambios de estado.>

Animaciones: <parpadeo, escritura, ventana que aparece, zoom de cámara...>

Narración: "<texto exacto de la narración o vacío si no aplica>"

### ESCENA 2 · <NOMBRE> (10-22 s)

<Qué se ve.>

Animaciones: <...>

Narración: "<texto>"

### ESCENA 3 · <NOMBRE> (22-38 s)

<Qué se ve.>

Animaciones: <...>

Narración: "<texto>"

<!-- Añade tantas escenas como necesites. La suma de rangos debe ser la duración total. -->

## SESIONES DE AUDIO (opcional)

- Sesión 1 (Qwen): generar `voz/guion_chatterbox.json` y `voz/guion_chatterbox.txt`
  a partir de las narraciones de las escenas; no programar ni renderizar aún.
- El usuario cierra Qwen y genera `E01.wav`, `E02.wav`… con Generador de Voz.
- Sesión 2 (Qwen): continuar con los WAV en `public/videos/<slug>/`.

## NOTAS ADICIONALES

- <Cosas a evitar, prioridades, referencias, si se pueden reutilizar componentes de otros vídeos...>
