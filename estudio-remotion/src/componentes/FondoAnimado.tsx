import { AbsoluteFill, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { alfa, AZUL, FONDO } from "../paleta";

/**
 * Fondo reutilizable con halos suaves en movimiento. No usa recursos externos.
 */
export const FondoAnimado: React.FC<{
  acento?: string;
  secundario?: string;
  children?: React.ReactNode;
}> = ({ acento = AZUL, secundario = "#7C3AED", children }) => {
  const frame = useCurrentFrame();
  const { width, height, durationInFrames } = useVideoConfig();
  const progreso = interpolate(
    frame,
    [0, Math.max(1, durationInFrames - 1)],
    [0, 1],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" },
  );
  const x1 = interpolate(progreso, [0, 1], [0.18, 0.32]) * width;
  const y1 = interpolate(progreso, [0, 1], [0.25, 0.4]) * height;
  const x2 = interpolate(progreso, [0, 1], [0.82, 0.68]) * width;
  const y2 = interpolate(progreso, [0, 1], [0.75, 0.6]) * height;

  return (
    <AbsoluteFill style={{ backgroundColor: FONDO, overflow: "hidden" }}>
      <div
        style={{
          position: "absolute",
          inset: 0,
          background: `radial-gradient(circle at ${x1}px ${y1}px, ${alfa(acento, 0.34)} 0px, transparent 42%), radial-gradient(circle at ${x2}px ${y2}px, ${alfa(secundario, 0.26)} 0px, transparent 46%)`,
        }}
      />
      <div
        style={{
          position: "absolute",
          inset: 0,
          opacity: 0.16,
          backgroundImage:
            "linear-gradient(rgba(255,255,255,0.16) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.16) 1px, transparent 1px)",
          backgroundSize: "72px 72px",
          transform: `translateY(${(frame * 0.35) % 72}px)`,
        }}
      />
      {children}
    </AbsoluteFill>
  );
};
