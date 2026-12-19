import { AbsoluteFill, Sequence, useVideoConfig } from "remotion";
import { TarjetaIntro } from "../../componentes/Intro";
import { TarjetaOutro } from "../../componentes/Outro";
import { FONDO } from "../../paleta";
import type { IntroOutroProps } from "../../tipos";

/**
 * Composición de ejemplo: muestra una intro animada al principio y un cierre
 * al final. Sustituye los textos por props con `--props=archivo.json`.
 */
export const DemoIntroOutro: React.FC<IntroOutroProps> = ({
  kicker = "ESTUDIO LOCAL",
  titulo,
  subtitulo,
  pie,
  cierreTitulo,
  cierreTexto,
  siguiente,
  llamada,
  acento,
}) => {
  const { durationInFrames } = useVideoConfig();
  const introFrames = Math.max(1, Math.round(durationInFrames * 0.52));
  const outroFrames = Math.max(1, durationInFrames - introFrames);
  return (
    <AbsoluteFill style={{ backgroundColor: FONDO }}>
      <Sequence durationInFrames={introFrames} name="Intro">
        <TarjetaIntro
          kicker={kicker}
          titulo={titulo}
          subtitulo={subtitulo}
          pie={pie}
          acento={acento}
        />
      </Sequence>
      <Sequence from={introFrames} durationInFrames={outroFrames} name="Outro">
        <TarjetaOutro
          titulo={cierreTitulo}
          texto={cierreTexto}
          siguiente={siguiente}
          llamada={llamada}
          acento={acento}
        />
      </Sequence>
    </AbsoluteFill>
  );
};
