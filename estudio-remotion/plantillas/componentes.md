# Plantilla de componentes reutilizables (intro/outro, comparativas, gráficos)

Usa esta plantilla cuando necesites una pieza breve de motion graphics sin
partir de `historia.json` ni de un timeline de manga. Los componentes viven en
`src/componentes/` y las composiciones de ejemplo (`IntroOutro`, `Comparativa`,
`GraficoBarras`) en `src/Root.tsx`.

## 1. Elegir el componente

- **Intro/outro**: `TarjetaIntro` y `TarjetaOutro` (composición `IntroOutro`).
  `TarjetaIntro` muestra etiqueta, título, línea de acento y subtítulo;
  `TarjetaOutro` muestra mensaje final, siguiente vídeo opcional y llamada.
- **Comparativa A/B**: `Comparativa` (composición `Comparativa`). Dos paneles
  con puntos escalonados, insignia «VS» y veredicto opcional.
- **Gráfico animado**: `GraficoBarras` (composición `GraficoBarras`). Barras
  verticales con etiqueta, valor animado, unidad/sufijo y máximo opcional.

Todo es local y determinista: no hay fuentes, imágenes ni URLs externas.

## 2. Props de ejemplo

Guarda un JSON junto al proyecto (`props.json`) y pásalo con `--props`:

```json
{
  "fps": 30,
  "ancho": 1920,
  "alto": 1080,
  "duracion": 6,
  "titulo": "Tiempo ahorrado por tarea",
  "subtitulo": "Minutos recuperados frente al flujo manual",
  "unidad": "min",
  "datos": [
    { "etiqueta": "Transcribir", "valor": 24 },
    { "etiqueta": "Montar", "valor": 18, "color": "#FFD93D" },
    { "etiqueta": "Exportar", "valor": 9, "sufijo": " min" }
  ]
}
```

```powershell
cd "F:\IA en local\estudio-remotion"
cmd /c "npx remotion render GraficoBarras out\grafico.mp4 --props=props.json --scale=0.5"
```

## 3. Crear una composición propia

1. Crea `src/videos/<slug>/<Nombre>.tsx` e importa los componentes:

   ```tsx
   import { AbsoluteFill, Sequence } from "remotion";
   import { TarjetaIntro, Comparativa, TarjetaOutro } from "../../componentes";

   export const MiPieza: React.FC = () => (
     <AbsoluteFill>
       <Sequence durationInFrames={75} name="Intro">
         <TarjetaIntro titulo="Mi pieza" subtitulo="Todo local" />
       </Sequence>
       <Sequence from={75} durationInFrames={150} name="Comparativa">
         <Comparativa
           cabecera="Antes y después"
           izquierda={{ titulo: "Antes", puntos: ["Manual", "Lento"] }}
           derecha={{ titulo: "Ahora", puntos: ["Local", "Rápido"] }}
           veredicto="Mismo control, menos trabajo"
         />
       </Sequence>
       <Sequence from={225} durationInFrames={75} name="Outro">
         <TarjetaOutro siguiente="Parte 2" />
       </Sequence>
     </AbsoluteFill>
   );
   ```

2. Regístrala en `src/Root.tsx` con `calculateMetadata` para `fps`, `ancho`,
   `alto` y `duracion` si quieres props ajustables (como en las plantillas).
3. Ejecuta `cmd /c "npm run lint"`, renderiza un borrador con `--scale=0.5`,
   revisa fotogramas y QA con `estudio_local.py qa ... --deep`.
4. No modifiques `Prueba`, `Historia` ni `Timeline` salvo petición expresa.

## 4. Reglas

- Sin paquetes npm nuevos sin permiso.
- Si añades audio, usa solo archivos locales con licencia clara montados con
  `<Audio>`; no uses URLs externas.
- Mantén los textos en español y los colores en la paleta de `src/paleta.ts`
  (`FONDO`, `BLANCO`, `GRIS`, `AZUL_CLARO`, `AMARILLO`, `VERDE`, `ROJO`).
