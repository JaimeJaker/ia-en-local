import type { FC } from "react";
import { Audio, staticFile, useVideoConfig } from "remotion";

type Props = {
  /** Archivo dentro de public/videos/<slug>/musica/ (o ruta relativa a public/). */
  archivo: string;
  /** Volumen 0-1. Recomendado: 0.10-0.16 con voz, 0.18-0.24 sin voz. */
  volumen?: number;
  /** Segundos de fundido de entrada. */
  entrada?: number;
  /** Segundos de fundido de salida. */
  salida?: number;
  /** Repetir hasta el final de la composición. */
  bucle?: boolean;
};

/**
 * Música de fondo opcional para composiciones 2D a medida.
 * Copia antes la pista desde F:\IA en local\musica-fondo\pistas\ a
 * public/videos/<slug>/musica/ y monta:
 *   <MusicaFondo archivo="videos/<slug>/musica/tema.mp3" volumen={0.14} />
 */
export const MusicaFondo: FC<Props> = ({
  archivo,
  volumen = 0.14,
  entrada = 0.5,
  salida = 0.75,
  bucle = true,
}) => {
  const { fps, durationInFrames } = useVideoConfig();
  const vol = Math.max(0, Math.min(1, volumen));
  const entradaFrames = Math.max(0, Math.round(Math.max(0, entrada) * fps));
  const salidaFrames = Math.max(0, Math.round(Math.max(0, salida) * fps));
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
    return Math.max(0, Math.min(1, vol * factor));
  };
  return (
    <Audio
      src={staticFile(archivo)}
      loop={bucle}
      loopVolumeCurveBehavior="extend"
      volume={curva}
    />
  );
};
