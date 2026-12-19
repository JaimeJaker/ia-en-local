import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { AMARILLO, BLANCO, FUENTE, GRIS } from "../paleta";
import { FondoAnimado } from "./FondoAnimado";

export type TarjetaIntroProps = {
  kicker?: string;
  titulo: string;
  subtitulo?: string;
  acento?: string;
  pie?: string;
};

/**
 * Portada/intro animada reutilizable: etiqueta, título con entrada por resorte,
 * línea de acento y subtítulo. Pensada para los primeros segundos del vídeo.
 */
export const TarjetaIntro: React.FC<TarjetaIntroProps> = ({
  kicker = "ESTUDIO LOCAL",
  titulo,
  subtitulo,
  acento = AMARILLO,
  pie,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const entrada = spring({ frame, fps, config: { damping: 200 }, durationInFrames: 26 });
  const entradaTexto = spring({
    frame: Math.max(0, frame - 6),
    fps,
    config: { damping: 200 },
    durationInFrames: 28,
  });
  const linea = interpolate(frame, [10, 38], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const opacidadPie = interpolate(frame, [30, 48], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return (
    <FondoAnimado acento={acento}>
      <div
        style={{
          position: "absolute",
          inset: 0,
          display: "flex",
          flexDirection: "column",
          justifyContent: "center",
          alignItems: "center",
          fontFamily: FUENTE,
          color: BLANCO,
          padding: "0 10%",
          textAlign: "center",
        }}
      >
        <div
          style={{
            fontSize: 26,
            letterSpacing: 8,
            fontWeight: 700,
            color: acento,
            opacity: entrada,
            transform: `translateY(${(1 - entrada) * 28}px)`,
          }}
        >
          {kicker}
        </div>
        <h1
          style={{
            margin: "26px 0 0",
            fontSize: 118,
            lineHeight: 1.02,
            fontWeight: 800,
            letterSpacing: -2,
            opacity: entradaTexto,
            transform: `scale(${interpolate(entradaTexto, [0, 1], [0.92, 1])})`,
          }}
        >
          {titulo}
        </h1>
        <div
          style={{
            width: 360,
            height: 8,
            borderRadius: 999,
            marginTop: 30,
            backgroundColor: acento,
            transform: `scaleX(${linea})`,
            transformOrigin: "center",
          }}
        />
        {subtitulo ? (
          <p
            style={{
              margin: "30px 0 0",
              maxWidth: 1200,
              fontSize: 38,
              lineHeight: 1.35,
              color: GRIS,
              opacity: entradaTexto,
            }}
          >
            {subtitulo}
          </p>
        ) : null}
        {pie ? (
          <div
            style={{
              position: "absolute",
              bottom: 64,
              fontSize: 24,
              color: GRIS,
              opacity: opacidadPie,
            }}
          >
            {pie}
          </div>
        ) : null}
      </div>
    </FondoAnimado>
  );
};
