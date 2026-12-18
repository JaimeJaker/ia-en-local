import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

export const Prueba: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();

  const entrada = spring({
    frame,
    fps,
    config: { damping: 200 },
  });

  const opacidad = interpolate(
    frame,
    [0, 15, durationInFrames - 15, durationInFrames],
    [0, 1, 1, 0],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" },
  );

  const escala = interpolate(entrada, [0, 1], [0.9, 1]);

  return (
    <AbsoluteFill
      style={{
        backgroundColor: "#0b1220",
        justifyContent: "center",
        alignItems: "center",
        fontFamily: "Segoe UI, Arial, sans-serif",
      }}
    >
      <div
        style={{
          opacity: opacidad,
          transform: `scale(${escala})`,
          textAlign: "center",
        }}
      >
        <div style={{ color: "#38bdf8", fontSize: 34, letterSpacing: 4 }}>
          ESTUDIO REMOTION
        </div>
        <div
          style={{
            color: "#f8fafc",
            fontSize: 96,
            fontWeight: 700,
            marginTop: 16,
          }}
        >
          Render local funcionando
        </div>
        <div style={{ color: "#94a3b8", fontSize: 32, marginTop: 24 }}>
          Qwen4 + OpenCode + Remotion · 1920×1080 · 30 fps
        </div>
      </div>
    </AbsoluteFill>
  );
};
