import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { AMARILLO, BLANCO, FUENTE, GRIS } from "../paleta";
import { FondoAnimado } from "./FondoAnimado";

export type TarjetaOutroProps = {
  titulo?: string;
  texto?: string;
  siguiente?: string;
  llamada?: string;
  acento?: string;
};

/**
 * Cierre/outro animado reutilizable: mensaje final, llamada a la acción y
 * aviso del siguiente vídeo. Acepta los textos por props.
 */
export const TarjetaOutro: React.FC<TarjetaOutroProps> = ({
  titulo = "Gracias por ver",
  texto = "Si te resultó útil, compártelo con alguien que también lo necesite.",
  siguiente,
  llamada = "Suscríbete para más resúmenes locales",
  acento = AMARILLO,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();
  const entrada = spring({ frame, fps, config: { damping: 200 }, durationInFrames: 24 });
  const boton = spring({
    frame: Math.max(0, frame - 12),
    fps,
    config: { damping: 160 },
    durationInFrames: 24,
  });
  const pulso = 1 + 0.02 * Math.sin(frame / 6);
  const opacidadFinal = interpolate(
    frame,
    [Math.max(0, durationInFrames - 12), Math.max(1, durationInFrames - 1)],
    [1, 0],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" },
  );

  return (
    <FondoAnimado acento={acento} secundario="#2563EB">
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
          opacity: opacidadFinal,
        }}
      >
        <h2
          style={{
            margin: 0,
            fontSize: 112,
            fontWeight: 800,
            letterSpacing: -1.5,
            opacity: entrada,
            transform: `translateY(${(1 - entrada) * 30}px)`,
          }}
        >
          {titulo}
        </h2>
        <p
          style={{
            margin: "28px 0 0",
            maxWidth: 1180,
            fontSize: 38,
            lineHeight: 1.4,
            color: GRIS,
            opacity: entrada,
          }}
        >
          {texto}
        </p>
        {siguiente ? (
          <div
            style={{
              marginTop: 40,
              padding: "16px 34px",
              borderRadius: 999,
              backgroundColor: acento,
              color: "#111018",
              fontSize: 32,
              fontWeight: 800,
              opacity: boton,
              transform: `scale(${interpolate(boton, [0, 1], [0.8, 1])})`,
            }}
          >
            Siguiente: {siguiente}
          </div>
        ) : null}
        <div
          style={{
            marginTop: siguiente ? 34 : 44,
            fontSize: 28,
            color: BLANCO,
            opacity: boton,
            transform: `scale(${pulso})`,
          }}
        >
          {llamada}
        </div>
      </div>
    </FondoAnimado>
  );
};
