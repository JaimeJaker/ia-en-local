import {
  AbsoluteFill,
  Audio,
  interpolate,
  Sequence,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { MusicaFondo } from "./audio/MusicaFondo";
import { SfxTrack } from "./audio/SfxTrack";
import { BloqueVista } from "./bloques";
import { FONDO, FUENTE, GRIS } from "./paleta";
import type { HistoriaProps } from "./tipos";

const Fundido: React.FC<{
  duracionFrames: number;
  children: React.ReactNode;
}> = ({ duracionFrames, children }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const total = Math.max(1, Math.round(duracionFrames));
  if (total < 3) {
    return <AbsoluteFill>{children}</AbsoluteFill>;
  }
  const maxFade = Math.max(1, Math.floor((total - 1) / 2));
  const entrada = Math.min(Math.max(1, Math.round(0.35 * fps)), maxFade);
  const salida = Math.min(Math.max(1, Math.round(0.3 * fps)), maxFade);
  const inicioSalida = Math.max(entrada + 1, total - salida);
  const opacity = interpolate(
    frame,
    [0, entrada, inicioSalida, total],
    [0, 1, 1, 0],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" },
  );
  return <AbsoluteFill style={{ opacity }}>{children}</AbsoluteFill>;
};

export const Historia: React.FC<HistoriaProps> = ({
  bloques,
  audio,
  sfx,
  musica,
}) => {
  const { fps, durationInFrames } = useVideoConfig();
  const lista = Array.isArray(bloques) ? bloques : [];
  const inicioFrames = lista.map((bloque) =>
    Math.max(0, Math.round(Number(bloque.inicio) * fps)),
  );

  return (
    <AbsoluteFill style={{ backgroundColor: FONDO, fontFamily: FUENTE }}>
      {audio ? <Audio src={staticFile(audio)} /> : null}
      {musica ? <MusicaFondo musica={musica} /> : null}
      <SfxTrack cues={sfx} />
      {lista.length === 0 ? (
        <AbsoluteFill
          style={{
            justifyContent: "center",
            alignItems: "center",
            color: GRIS,
            fontSize: 52,
          }}
        >
          Sin bloques: pasa --props=props.json
        </AbsoluteFill>
      ) : null}
      {lista.map((bloque, i) => {
        const desde = Math.min(inicioFrames[i], durationInFrames - 1);
        const hasta =
          i + 1 < lista.length
            ? Math.min(inicioFrames[i + 1], durationInFrames)
            : durationInFrames;
        const duracion = hasta - desde;
        if (duracion <= 0) {
          return null;
        }
        return (
          <Sequence
            key={i}
            from={desde}
            durationInFrames={duracion}
            name={`${i + 1}. ${bloque.tipo}`}
          >
            <Fundido duracionFrames={duracion}>
              <BloqueVista bloque={bloque} />
            </Fundido>
          </Sequence>
        );
      })}
    </AbsoluteFill>
  );
};
