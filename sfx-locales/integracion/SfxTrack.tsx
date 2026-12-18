import type { FC } from "react";
import { Audio, Sequence, staticFile } from "remotion";

export type SfxCue = {
  /** Fotograma en el que empieza el efecto (segundos x fps). */
  frame: number;
  /** Nombre del WAV dentro de la carpeta de efectos. */
  archivo: string;
  /** Volumen 0-1. Por defecto 0.3. */
  volumen?: number;
  /** Fotograma inicial dentro del propio audio (opcional). */
  startFrom?: number;
  /** Fotograma final dentro del propio audio (opcional). */
  endAt?: number;
};

type Props = {
  cues: SfxCue[];
  /** Carpeta dentro de public/. Por defecto "sfx". */
  carpeta?: string;
};

/**
 * Pista de efectos de sonido sincronizada con la composición.
 * Los WAV deben estar en public/<carpeta>/ (por ejemplo public/sfx/).
 */
export const SfxTrack: FC<Props> = ({ cues, carpeta = "sfx" }) => {
  return (
    <>
      {cues.map((cue, index) => (
        <Sequence key={`${cue.archivo}-${index}`} from={cue.frame}>
          <Audio
            src={staticFile(`${carpeta}/${cue.archivo}`)}
            volume={cue.volumen ?? 0.3}
            startFrom={cue.startFrom}
            endAt={cue.endAt}
          />
        </Sequence>
      ))}
    </>
  );
};
