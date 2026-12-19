import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { alfa, AZUL_CLARO, BLANCO, FUENTE, GRIS, ROJO, VERDE } from "../paleta";
import { FondoAnimado } from "./FondoAnimado";

export type LadoComparativa = {
  titulo: string;
  color?: string;
  puntos: string[];
};

export type ComparativaProps = {
  cabecera?: string;
  izquierda: LadoComparativa;
  derecha: LadoComparativa;
  veredicto?: string;
};

const Panel: React.FC<{
  lado: LadoComparativa;
  desdeIzquierda: boolean;
  indiceBase: number;
}> = ({ lado, desdeIzquierda, indiceBase }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const color = lado.color ?? (desdeIzquierda ? ROJO : VERDE);
  const entrada = spring({
    frame: Math.max(0, frame - indiceBase),
    fps,
    config: { damping: 200 },
    durationInFrames: 26,
  });
  const desplazamiento = (1 - entrada) * (desdeIzquierda ? -180 : 180);

  return (
    <div
      style={{
        width: "44%",
        minHeight: 560,
        padding: "46px 44px",
        borderRadius: 32,
        backgroundColor: "rgba(15, 15, 28, 0.86)",
        border: `3px solid ${alfa(color, 0.7)}`,
        boxShadow: `0 30px 80px ${alfa(color, 0.14)}`,
        display: "flex",
        flexDirection: "column",
        gap: 22,
        opacity: entrada,
        transform: `translateX(${desplazamiento}px)`,
      }}
    >
      <div
        style={{
          fontSize: 46,
          fontWeight: 800,
          color,
          lineHeight: 1.15,
        }}
      >
        {lado.titulo}
      </div>
      <div style={{ height: 2, backgroundColor: alfa(color, 0.45) }} />
      {lado.puntos.map((punto, i) => {
        const aparicion = spring({
          frame: Math.max(0, frame - indiceBase - 10 - i * 5),
          fps,
          config: { damping: 200 },
          durationInFrames: 18,
        });
        return (
          <div
            key={`${punto}-${i}`}
            style={{
              display: "flex",
              gap: 16,
              alignItems: "flex-start",
              fontSize: 32,
              lineHeight: 1.35,
              color: BLANCO,
              opacity: aparicion,
              transform: `translateY(${(1 - aparicion) * 16}px)`,
            }}
          >
            <span style={{ color, fontWeight: 800 }}>•</span>
            <span>{punto}</span>
          </div>
        );
      })}
    </div>
  );
};

/**
 * Comparativa A/B a doble panel con entrada animada, puntos escalonados y
 * veredicto opcional. Los colores y textos se pasan por props.
 */
export const Comparativa: React.FC<ComparativaProps> = ({
  cabecera = "Comparativa",
  izquierda,
  derecha,
  veredicto,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();
  const insignia = spring({
    frame: Math.max(0, frame - 16),
    fps,
    config: { damping: 140, mass: 0.8 },
    durationInFrames: 24,
  });
  const linea = interpolate(frame, [4, 30], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const opacidadVeredicto = interpolate(
    frame,
    [Math.max(20, durationInFrames - 100), Math.max(30, durationInFrames - 70)],
    [0, 1],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" },
  );

  return (
    <FondoAnimado acento={AZUL_CLARO} secundario="#A855F7">
      <div
        style={{
          position: "absolute",
          inset: 0,
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          fontFamily: FUENTE,
          color: BLANCO,
          padding: "54px 70px",
          gap: 34,
        }}
      >
        <div style={{ textAlign: "center" }}>
          <div style={{ fontSize: 26, letterSpacing: 6, fontWeight: 700, color: AZUL_CLARO }}>
            {cabecera.toUpperCase()}
          </div>
          <div
            style={{
              width: 260,
              height: 5,
              borderRadius: 999,
              margin: "16px auto 0",
              backgroundColor: AZUL_CLARO,
              transform: `scaleX(${linea})`,
            }}
          />
        </div>
        <div
          style={{
            width: "100%",
            display: "flex",
            justifyContent: "space-between",
            alignItems: "stretch",
            position: "relative",
          }}
        >
          <Panel lado={izquierda} desdeIzquierda indiceBase={8} />
          <div
            style={{
              position: "absolute",
              left: "50%",
              top: "50%",
              transform: `translate(-50%, -50%) scale(${insignia})`,
              width: 112,
              height: 112,
              borderRadius: "50%",
              backgroundColor: "#0B0A14",
              border: `4px solid ${BLANCO}`,
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              fontSize: 40,
              fontWeight: 900,
              color: BLANCO,
              boxShadow: "0 16px 50px rgba(0,0,0,0.55)",
            }}
          >
            VS
          </div>
          <Panel lado={derecha} desdeIzquierda={false} indiceBase={14} />
        </div>
        {veredicto ? (
          <div
            style={{
              fontSize: 34,
              fontWeight: 700,
              color: BLANCO,
              backgroundColor: "rgba(15, 15, 28, 0.86)",
              border: `2px solid ${alfa(GRIS, 0.4)}`,
              borderRadius: 18,
              padding: "16px 34px",
              opacity: opacidadVeredicto,
              transform: `translateY(${(1 - opacidadVeredicto) * 18}px)`,
            }}
          >
            {veredicto}
          </div>
        ) : null}
      </div>
    </FondoAnimado>
  );
};
