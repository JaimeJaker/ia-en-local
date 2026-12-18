import { Audio, staticFile, useVideoConfig } from "remotion";
import type { MusicaFondoCue } from "../tipos";

type Props = {
  musica?: MusicaFondoCue | null;
};

/**
 * Musica de fondo local con fundido de entrada y salida y bucle opcional.
 * `archivo` es una ruta relativa a `public/` (por ejemplo `jobs/demo/tema.mp3`).
 */
export const MusicaFondo: React.FC<Props> = ({ musica }) => {
  const { fps, durationInFrames } = useVideoConfig();
  if (!musica || !musica.archivo) {
    return null;
  }

  const volumen = Number.isFinite(musica.volumen)
    ? Math.max(0, Math.min(1, musica.volumen))
    : 0.14;
  const entradaSeg = Number.isFinite(musica.entrada)
    ? Math.max(0, musica.entrada)
    : 0;
  const salidaSeg = Number.isFinite(musica.salida)
    ? Math.max(0, musica.salida)
    : 0;
  const entradaFrames = Math.max(0, Math.round(entradaSeg * fps));
  const salidaFrames = Math.max(0, Math.round(salidaSeg * fps));
  const inicioSalida = durationInFrames - salidaFrames;

  const curva = (frame: number): number => {
    let factor = 1;
    if (entradaFrames > 0 && frame < entradaFrames) {
      factor = Math.min(factor, frame / entradaFrames);
    }
    if (salidaFrames > 0 && frame > inicioSalida) {
      const restante = Math.max(0, durationInFrames - frame);
      factor = Math.min(
        factor,
        restante / Math.max(1, durationInFrames - inicioSalida),
      );
    }
    return Math.max(0, Math.min(1, volumen * factor));
  };

  return (
    <Audio
      src={staticFile(musica.archivo)}
      loop={musica.bucle !== false}
      loopVolumeCurveBehavior="extend"
      volume={curva}
    />
  );
};
