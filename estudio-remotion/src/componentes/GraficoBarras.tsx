import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { alfa, AZUL_CLARO, BLANCO, FUENTE, GRIS } from "../paleta";
import { FondoAnimado } from "./FondoAnimado";

export type DatoBarra = {
  etiqueta: string;
  valor: number;
  color?: string;
  sufijo?: string;
};

export type GraficoBarrasProps = {
  titulo?: string;
  subtitulo?: string;
  datos: DatoBarra[];
  maximo?: number;
  unidad?: string;
};

const PALETA_BARRAS = ["#7FD4FF", "#FFD93D", "#3EE07F", "#FF8A5B", "#C084FC", "#FF4C6A"];

const formatear = (valor: number): string => {
  if (Math.abs(valor - Math.round(valor)) < 1e-6) {
    return new Intl.NumberFormat("es-ES").format(Math.round(valor));
  }
  return new Intl.NumberFormat("es-ES", { maximumFractionDigits: 2 }).format(valor);
};

/**
 * Gráfico de barras verticales animadas: las barras crecen con retardo
 * escalonado y el valor numérico cuenta desde cero. Todo es local y determinista.
 */
export const GraficoBarras: React.FC<GraficoBarrasProps> = ({
  titulo,
  subtitulo,
  datos,
  maximo,
  unidad,
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const lista = Array.isArray(datos)
    ? datos.filter((d) => Number.isFinite(d.valor) && d.valor >= 0)
    : [];
  const tope = Math.max(
    1e-9,
    maximo && Number.isFinite(maximo) && maximo > 0
      ? maximo
      : Math.max(1e-9, ...lista.map((d) => d.valor)),
  );
  const altoGrafico = height * 0.44;
  const anchoBarra = Math.min(150, ((width * 0.72) / Math.max(1, lista.length)) * 0.62);
  const cabeza = spring({ frame, fps, config: { damping: 200 }, durationInFrames: 24 });

  return (
    <FondoAnimado acento={AZUL_CLARO} secundario="#14B8A6">
      <div
        style={{
          position: "absolute",
          inset: 0,
          display: "flex",
          flexDirection: "column",
          justifyContent: "center",
          fontFamily: FUENTE,
          color: BLANCO,
          padding: "60px 90px",
        }}
      >
        <div style={{ opacity: cabeza, transform: `translateY(${(1 - cabeza) * 20}px)` }}>
          {titulo ? (
            <div style={{ fontSize: 58, fontWeight: 800, lineHeight: 1.1 }}>{titulo}</div>
          ) : null}
          {subtitulo ? (
            <div style={{ marginTop: 12, fontSize: 30, color: GRIS }}>{subtitulo}</div>
          ) : null}
        </div>
        {lista.length === 0 ? (
          <div style={{ marginTop: 80, fontSize: 40, color: GRIS }}>Sin datos para graficar</div>
        ) : (
          <div
            style={{
              marginTop: 54,
              display: "flex",
              alignItems: "flex-end",
              justifyContent: "center",
              gap: Math.max(26, width * 0.035),
              height: altoGrafico + 110,
              borderBottom: `3px solid ${alfa(GRIS, 0.55)}`,
              paddingBottom: 0,
            }}
          >
            {lista.map((dato, i) => {
              const color = dato.color ?? PALETA_BARRAS[i % PALETA_BARRAS.length];
              const retardo = 8 + i * 5;
              const crecimiento = spring({
                frame: Math.max(0, frame - retardo),
                fps,
                config: { damping: 200 },
                durationInFrames: 34,
              });
              const valorVisible = interpolate(crecimiento, [0, 1], [0, dato.valor]);
              const altoBarra = Math.max(4, (dato.valor / tope) * altoGrafico * crecimiento);
              return (
                <div
                  key={`${dato.etiqueta}-${i}`}
                  style={{
                    display: "flex",
                    flexDirection: "column",
                    alignItems: "center",
                    width: anchoBarra + 70,
                    gap: 14,
                  }}
                >
                  <div
                    style={{
                      fontSize: 36,
                      fontWeight: 800,
                      color: BLANCO,
                      opacity: crecimiento,
                      whiteSpace: "nowrap",
                    }}
                  >
                    {formatear(valorVisible)}
                    {dato.sufijo ?? (unidad ? ` ${unidad}` : "")}
                  </div>
                  <div
                    style={{
                      width: anchoBarra,
                      height: Math.min(altoGrafico, altoBarra),
                      borderRadius: "16px 16px 4px 4px",
                      background: `linear-gradient(180deg, ${color} 0%, ${alfa(color, 0.55)} 100%)`,
                      boxShadow: `0 12px 42px ${alfa(color, 0.3)}`,
                    }}
                  />
                  <div
                    style={{
                      fontSize: 26,
                      lineHeight: 1.2,
                      color: GRIS,
                      textAlign: "center",
                      minHeight: 62,
                      maxWidth: anchoBarra + 70,
                    }}
                  >
                    {dato.etiqueta}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </FondoAnimado>
  );
};
