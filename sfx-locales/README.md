# Efectos de sonido locales (SFX)

Biblioteca local de **69 efectos WAV** (48 kHz, 16 bits, mono) lista para
vídeos Remotion: interfaz, transiciones, impactos, objetos, pasos, ciencia
ficción y jingles. Todo funciona sin red en tiempo de render; los archivos ya
están descargados/generados en este equipo.

## Contenido

```
sfx-locales\
  generar_sfx.py           genera/repara los 11 efectos sintéticos (Python estándar)
  catalogo.json            archivo, duración, uso, volumen sugerido, origen y licencia
  wav\                     los 69 WAV (48 kHz, 16 bits, mono)
  integracion\
    SfxTrack.tsx           componente genérico para proyectos Remotion propios
    sfx_cues.ejemplo.json  ejemplo de cue sheet
```

## Origen y licencias

| Grupo | Cantidad | Licencia | Origen |
|---|---:|---|---|
| Sintéticos locales | 11 | CC0 1.0 | `generar_sfx.py` (Python local, determinista) |
| Kenney (Interface, Impact, RPG, Sci-Fi, Music Jingles) | 50 | CC0 1.0 | [kapishdima/soundcn](https://github.com/kapishdima/soundcn) (packs Kenney) |
| Remotion media (demos de documentación) | 8 | Remotion media, **sin licencia explícita** | `https://remotion.media/` (lista de la skill oficial `remotion-markup`) |

> **Nota de licencia:** los efectos de Kenney y los sintéticos son CC0 1.0
> (uso libre, sin atribución obligatoria). Los 8 archivos `remotion_*.wav` son
> ejemplos públicos de la documentación de Remotion (`remotion.media`); úsalos
> con criterio y revisa su licencia antes de un uso comercial masivo. Si
> necesitas una biblioteca 100 % CC0, usa los demás.

Cada entrada de `catalogo.json` guarda `archivo`, `duracion_s`, `uso`,
`volumen_sugerido`, `categoria`, `origen`, `licencia` y `fuente` (URL de
origen).

## Guía rápida por situación

| Situación | Efectos recomendados |
|---|---|
| Clic o interacción de interfaz | `ui_click_001.wav`, `ui_select_001.wav`, `click.wav`, `remotion_mouse_click.wav` |
| Confirmación o acierto | `ui_confirm_001.wav`, `ui_toggle_001.wav`, `ui_tick_001.wav`, `ui_drop_001.wav` |
| Error o fallo digital | `ui_error_001.wav`, `ui_glitch_001.wav`, `glitch.wav` |
| Apertura/cierre de paneles | `ui_open_001.wav`, `ui_close_001.wav`, `ui_maximize_001.wav`, `ui_minimize_001.wav`, `ui_switch_001.wav` |
| Transición o barrido | `whoosh.wav`, `whoosh_corto.wav`, `remotion_whoosh.wav`, `remotion_whip.wav`, `remotion_page_turn.wav` |
| Tensión antes de un corte | `riser.wav`, `sub_drop.wav`, `rpg_creak_001.wav` |
| Impacto o aparición fuerte | `impacto.wav`, `impact_punch_001.wav`, `impact_bell_001.wav`, `impact_wood_001.wav`, `impact_glass_001.wav` |
| Objetos, puertas y libros | `rpg_door_open_001.wav`, `rpg_door_close_001.wav`, `rpg_book_open_001.wav`, `rpg_book_flip_001.wav`, `rpg_coins_001.wav` |
| Pasos | `footstep_concrete_001.wav`, `footstep_wood_001.wav`, `footstep_carpet_001.wav` |
| Ciencia ficción / espacio | `sci_laser_retro_001.wav`, `sci_forcefield_001.wav`, `sci_explosion_001.wav`, `sci_engine_low_001.wav`, `sci_computer_001.wav` |
| Aviso o notificación | `notificacion.wav`, `beep.wav`, `remotion_ding.wav`, `ui_question_001.wav` |
| Cámara / foto | `remotion_shutter_modern.wav`, `remotion_shutter_old.wav` |
| Jingle breve de cierre | `jingle_8bit_001.wav`, `jingle_pizzicato_001.wav`, `jingle_hit_001.wav` |

## Catálogo completo por categoría

### Sintéticos locales (11, CC0)

| Archivo | Duración | Uso | Volumen sugerido |
|---|---:|---|---:|
| `click.wav` | 0,045 s | Clic seco de interfaz o confirmacion | 0.25 |
| `beep.wav` | 0,12 s | Aviso corto tipo sistema | 0.20 |
| `pop.wav` | 0,14 s | Aparicion de un elemento | 0.25 |
| `whoosh.wav` | 0,7 s | Transicion o barrido largo | 0.30 |
| `whoosh_corto.wav` | 0,35 s | Transicion rapida | 0.30 |
| `riser.wav` | 1,4 s | Tension creciente antes de un corte | 0.28 |
| `impacto.wav` | 0,55 s | Golpe o aparicion fuerte | 0.35 |
| `sub_drop.wav` | 0,8 s | Caida grave para dramatismo | 0.30 |
| `notificacion.wav` | 0,42 s | Dos notas de aviso | 0.25 |
| `glitch.wav` | 0,28 s | Error o fallo digital | 0.20 |
| `tecleo.wav` | 0,6 s | Teclas rapidas | 0.20 |

### Interfaz y clics (Kenney Interface Sounds + 8 demos de remotion.media)

| Archivo | Duración | Uso | Volumen sugerido |
|---|---:|---|---:|
| `ui_click_001.wav` | 0,097 s | Clic de interfaz (variante 1) | 0.22 |
| `ui_click_002.wav` | 0,007 s | Clic de interfaz (variante 2) | 0.22 |
| `ui_confirm_001.wav` | 0,29 s | Confirmacion positiva | 0.25 |
| `ui_confirm_002.wav` | 0,539 s | Confirmacion positiva (variante) | 0.25 |
| `ui_error_001.wav` | 0,165 s | Error de interfaz | 0.22 |
| `ui_error_002.wav` | 0,104 s | Error de interfaz (variante) | 0.22 |
| `ui_back_001.wav` | 0,061 s | Retroceder o volver | 0.22 |
| `ui_open_001.wav` | 0,148 s | Abrir panel o menu | 0.22 |
| `ui_close_001.wav` | 0,148 s | Cerrar panel o menu | 0.22 |
| `ui_drop_001.wav` | 0,132 s | Soltar o colocar un elemento | 0.25 |
| `ui_select_001.wav` | 0,04 s | Seleccionar elemento | 0.22 |
| `ui_switch_001.wav` | 0,615 s | Cambiar de pestana o interruptor | 0.22 |
| `ui_toggle_001.wav` | 0,136 s | Alternar una opcion | 0.22 |
| `ui_tick_001.wav` | 0,045 s | Marca o check | 0.20 |
| `ui_scroll_001.wav` | 1 s | Desplazamiento o scroll | 0.20 |
| `ui_question_001.wav` | 0,491 s | Duda o pregunta | 0.22 |
| `ui_glitch_001.wav` | 0,017 s | Fallo digital suave | 0.20 |
| `ui_maximize_001.wav` | 0,258 s | Maximizar ventana | 0.22 |
| `ui_minimize_001.wav` | 0,258 s | Minimizar ventana | 0.22 |
| `remotion_page_turn.wav` | 0,4 s | Pasar pagina (Remotion media) | 0.24 |
| `remotion_switch.wav` | 0,33 s | Interruptor (Remotion media) | 0.22 |
| `remotion_mouse_click.wav` | 0,397 s | Clic de raton (Remotion media) | 0.22 |
| `remotion_shutter_modern.wav` | 0,489 s | Obturador moderno (Remotion media) | 0.24 |
| `remotion_shutter_old.wav` | 0,314 s | Obturador antiguo (Remotion media) | 0.24 |
| `remotion_ding.wav` | 1,4 s | Campanilla o aviso (Remotion media) | 0.24 |

### Impactos (Kenney Impact Sounds)

| Archivo | Duración | Uso | Volumen sugerido |
|---|---:|---|---:|
| `impact_soft_001.wav` | 0,115 s | Golpe suave | 0.28 |
| `impact_soft_002.wav` | 0,18 s | Golpe suave (variante) | 0.28 |
| `impact_wood_001.wav` | 0,33 s | Golpe de madera | 0.30 |
| `impact_metal_001.wav` | 0,269 s | Golpe metalico | 0.30 |
| `impact_glass_001.wav` | 0,54 s | Golpe de cristal | 0.28 |
| `impact_punch_001.wav` | 0,431 s | Golpe seco o punetazo | 0.32 |
| `impact_bell_001.wav` | 1,48 s | Campana o golpe resonante | 0.30 |
| `impact_plate_001.wav` | 0,609 s | Golpe de placa | 0.28 |

### Objetos, puertas y libros (Kenney RPG Audio)

| Archivo | Duración | Uso | Volumen sugerido |
|---|---:|---|---:|
| `rpg_coins_001.wav` | 0,846 s | Monedas o recompensa | 0.25 |
| `rpg_coins_002.wav` | 0,338 s | Monedas (variante) | 0.25 |
| `rpg_door_open_001.wav` | 0,919 s | Puerta que se abre | 0.25 |
| `rpg_door_close_001.wav` | 0,675 s | Puerta que se cierra | 0.25 |
| `rpg_book_flip_001.wav` | 0,769 s | Pasar pagina de libro | 0.22 |
| `rpg_book_open_001.wav` | 0,151 s | Abrir libro | 0.22 |
| `rpg_creak_001.wav` | 0,661 s | Crujido o tension | 0.22 |
| `rpg_metal_click_001.wav` | 0,446 s | Clic metalico | 0.22 |
| `rpg_metal_latch_001.wav` | 0,261 s | Pestillo metalico | 0.22 |

### Pasos (Kenney Impact Sounds)

| Archivo | Duración | Uso | Volumen sugerido |
|---|---:|---|---:|
| `footstep_concrete_001.wav` | 0,103 s | Paso sobre hormigon | 0.22 |
| `footstep_wood_001.wav` | 0,271 s | Paso sobre madera | 0.22 |
| `footstep_carpet_001.wav` | 0,167 s | Paso sobre alfombra | 0.20 |

### Ciencia ficción (Kenney Sci-Fi Sounds)

| Archivo | Duración | Uso | Volumen sugerido |
|---|---:|---|---:|
| `sci_explosion_001.wav` | 0,777 s | Explosion | 0.32 |
| `sci_low_explosion_001.wav` | 2 s | Explosion grave | 0.32 |
| `sci_impact_metal_001.wav` | 0,635 s | Impacto metalico sci-fi | 0.30 |
| `sci_computer_001.wav` | 5 s | Ruido de computadora o datos | 0.20 |
| `sci_forcefield_001.wav` | 0,954 s | Campo de fuerza | 0.24 |
| `sci_laser_retro_001.wav` | 0,235 s | Laser retro | 0.25 |
| `sci_engine_low_001.wav` | 5 s | Motor espacial grave o ambiente | 0.18 |
| `sci_door_open_001.wav` | 0,532 s | Puerta automatica sci-fi | 0.24 |

### Jingles breves (Kenney Music Jingles)

| Archivo | Duración | Uso | Volumen sugerido |
|---|---:|---|---:|
| `jingle_8bit_001.wav` | 1,758 s | Jingle retro breve | 0.25 |
| `jingle_pizzicato_001.wav` | 0,494 s | Jingle de cuerdas pizzicato breve | 0.25 |
| `jingle_hit_001.wav` | 0,284 s | Jingle de percusion breve | 0.25 |

### Transiciones extra (remotion.media)

| Archivo | Duración | Uso | Volumen sugerido |
|---|---:|---|---:|
| `remotion_whoosh.wav` | 0,154 s | Barrido de Remotion (whoosh) | 0.28 |
| `remotion_whip.wav` | 0,173 s | Latigo rapido de Remotion (whip) | 0.28 |

## Uso en `Historia` y `Timeline` (puente incluido)

`historia.json` y `timeline.json` aceptan una lista opcional `sfx` (tiempos en
segundos con `en`, o directamente `frame`). El puente copia los WAV a
`public/jobs/<job>/` y los reproduce con `SfxTrack`. Si omites `volumen`, usa
el `volumen_sugerido` del catálogo.

```json
"sfx": [
  { "en": 0.2, "archivo": "remotion_whoosh.wav" },
  { "en": 2.4, "archivo": "ui_confirm_001.wav", "volumen": 0.22 },
  { "frame": 150, "archivo": "impact_soft_001.wav" }
]
```

- `archivo` puede ser un nombre de `sfx-locales\wav\`, una ruta relativa al JSON
  o una ruta absoluta local.
- Volúmenes recomendados: 0,20–0,35; baja a 0,12–0,18 si coincide con voz.
- Un efecto por transición suele bastar; si falta un archivo se avisa y se omite.
- `--sin-audio` solo desactiva la narración: los SFX y la música del JSON siguen.
  El QA exige pista de audio si hay narración, SFX o música.

## Uso en animaciones 2D o proyectos Remotion propios

1. Copia solo los WAV necesarios a `public\sfx\` (o `public\videos\<slug>\sfx\`):
   ```powershell
   Copy-Item "F:\IA en local\sfx-locales\wav\whoosh.wav" "<proyecto>\public\sfx\"
   ```
2. Crea un cue sheet JSON (los `frame` son `segundos x fps`).
3. Usa `integracion\SfxTrack.tsx` o monta cada efecto con:
   ```tsx
   <Sequence from={90}>
     <Audio src={staticFile("sfx/remotion_whoosh.wav")} volume={0.24} />
   </Sequence>
   ```
   En `estudio-remotion` también existe `src/audio/SfxTrack.tsx` (recibe rutas
   relativas a `public/`).

## Regenerar los sintéticos

```powershell
python "F:\IA en local\sfx-locales\generar_sfx.py"
```

Es determinista y **conserva** los efectos de Kenney/Remotion ya presentes en
`catalogo.json`: solo regenera los 11 WAV sintéticos y sus entradas.

## Nota sobre foley orgánico

Los sintéticos son tonos y ruidos filtrados; los packs Kenney aportan golpes,
pasos, puertas y objetos, pero no voces, animales, lluvia real ni ambientes
complejos. Para esos casos pide al usuario archivos locales con licencia clara
(por ejemplo CC0); el agente no descarga SFX nuevos por su cuenta.
