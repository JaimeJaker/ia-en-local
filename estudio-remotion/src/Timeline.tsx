import {
  AbsoluteFill,
  Audio,
  interpolate,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { MusicaFondo } from "./audio/MusicaFondo";
import { SfxTrack } from "./audio/SfxTrack";
import { alfa, BLANCO, FONDO, FUENTE } from "./paleta";
import type { TimelineProps } from "./tipos";

/**
 * Composición para `timeline.json` (local-timeline/v1): muestra los cues como
 * subtítulos sincronizados y, si se indica, reproduce la narración.
 */
export const Timeline: React.FC<TimelineProps> = ({
  cues,
  audio,
  sfx,
  musica,
  subtitulos = true,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const tiempo = frame / fps;
  const lista = Array.isArray(cues) ? cues : [];
  const activo = subtitulos
    ? lista.find(
        (cue) =>
          typeof cue.text === "string" &&
          cue.text.trim() !== "" &&
          tiempo >= cue.start &&
          tiempo < cue.end,
      )
    : undefined;

  const opacidad = activo
    ? interpolate(
        tiempo,
        [
          activo.start,
          activo.start + 0.15,
          Math.max(activo.start + 0.16, activo.end - 0.15),
          activo.end,
        ],
        [0, 1, 1, 0],
        { extrapolateLeft: "clamp", extrapolateRight: "clamp" },
      )
    : 0;

  return (
    <AbsoluteFill style={{ backgroundColor: FONDO, fontFamily: FUENTE }}>
      {audio ? <Audio src={staticFile(audio)} /> : null}
      {musica ? <MusicaFondo musica={musica} /> : null}
      <SfxTrack cues={sfx} />
      {activo ? (
        <div
          style={{
            position: "absolute",
            left: 0,
            right: 0,
            bottom: 86,
            display: "flex",
            justifyContent: "center",
            opacity: opacidad,
          }}
        >
          <div
            style={{
              maxWidth: 1560,
              backgroundColor: alfa("#000000", 0.62),
              border: `2px solid ${alfa(BLANCO, 0.18)}`,
              color: BLANCO,
              fontSize: 48,
              fontWeight: 600,
              lineHeight: 1.3,
              padding: "18px 42px",
              borderRadius: 18,
              textAlign: "center",
            }}
          >
            {activo.text}
          </div>
        </div>
      ) : null}
    </AbsoluteFill>
  );
};
