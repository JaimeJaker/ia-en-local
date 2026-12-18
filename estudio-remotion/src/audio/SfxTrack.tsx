import { Audio, Sequence, staticFile } from "remotion";
import type { SfxCue } from "../tipos";

type Props = {
  cues?: SfxCue[];
};

/**
 * Reproduce los efectos de sonido locales indicados en `props.sfx`.
 * Cada `archivo` es una ruta relativa a `public/` (por ejemplo `jobs/demo/whoosh.wav`).
 */
export const SfxTrack: React.FC<Props> = ({ cues }) => {
  const lista = Array.isArray(cues) ? cues : [];
  return (
    <>
      {lista.map((cue, index) => {
        const frame = Number.isFinite(cue.frame)
          ? Math.max(0, Math.round(cue.frame))
          : 0;
        const volumen = Number.isFinite(cue.volumen)
          ? Math.max(0, Math.min(1, cue.volumen ?? 0.25))
          : 0.25;
        return (
          <Sequence key={`${cue.archivo}-${index}`} from={frame}>
            <Audio src={staticFile(cue.archivo)} volume={volumen} />
          </Sequence>
        );
      })}
    </>
  );
};
