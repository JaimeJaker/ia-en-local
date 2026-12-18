import {
  AbsoluteFill,
  Img,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import {
  alfa,
  AMARILLO,
  AZUL,
  AZUL_CLARO,
  BLANCO,
  BORDE,
  GRIS,
  GRIS_OSC,
  MONO,
  ROJO,
  VERDE,
} from "./paleta";
import type {
  Bloque,
  BloqueCapas,
  BloqueChecks,
  BloqueCierre,
  BloqueCodigo,
  BloqueDiagrama,
  BloqueDosPaneles,
  BloqueGrafica,
  BloqueLineaTiempo,
  BloqueTarjetas,
  BloqueTitulo,
  Capa,
  DatoGrafica,
  FilaTarjeta,
  ItemCue,
  NodoDiagrama,
  PanelLado,
  RangoCodigo,
} from "./tipos";

const progreso = (frame: number, fps: number, cue: number, dur = 0.5): number => {
  const local = frame - cue;
  if (local <= 0) {
    return 0;
  }
  return spring({
    frame: local,
    fps,
    config: { damping: 200 },
    durationInFrames: Math.max(1, Math.round(dur * fps)),
  });
};

const cueFrame = (
  inicio: number,
  segundo: number | undefined,
  fps: number,
  defecto: number,
): number => {
  const t = segundo === undefined ? defecto : segundo;
  return Math.max(0, Math.round((t - inicio) * fps));
};

const Cabecera: React.FC<{ texto?: string; color?: string }> = ({
  texto,
  color = AZUL,
}) => {
  if (!texto) {
    return null;
  }
  return (
    <div
      style={{
        position: "absolute",
        top: 64,
        left: 110,
        display: "flex",
        alignItems: "center",
        gap: 24,
      }}
    >
      <div
        style={{
          width: 10,
          height: 62,
          borderRadius: 5,
          backgroundColor: color,
        }}
      />
      <div style={{ color: BLANCO, fontSize: 54, fontWeight: 700 }}>{texto}</div>
    </div>
  );
};

// ---------------------------------------------------------------------------
// titulo
// ---------------------------------------------------------------------------
const Titulo: React.FC<{ bloque: BloqueTitulo }> = ({ bloque }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = progreso(frame, fps, 0, 0.7);
  const p2 = progreso(frame, fps, Math.round(0.45 * fps), 0.5);
  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center" }}>
      <div
        style={{
          position: "absolute",
          width: 880,
          height: 880,
          borderRadius: "50%",
          backgroundColor: alfa(AZUL, 0.14),
          transform: `scale(${0.82 + 0.18 * p})`,
        }}
      />
      <div
        style={{
          textAlign: "center",
          transform: `translateY(${(1 - p) * 30}px)`,
        }}
      >
        <div
          style={{
            color: BLANCO,
            fontSize: 118,
            fontWeight: 700,
            lineHeight: 1.15,
          }}
        >
          {bloque.titulo ?? "Título"}
        </div>
        {bloque.titulo2 ? (
          <div
            style={{
              color: AZUL_CLARO,
              fontSize: 118,
              fontWeight: 700,
              lineHeight: 1.15,
            }}
          >
            {bloque.titulo2}
          </div>
        ) : null}
        <div
          style={{
            width: 520 * p2,
            height: 8,
            backgroundColor: AZUL,
            margin: "36px auto 0",
            borderRadius: 4,
          }}
        />
        {bloque.pie ? (
          <div
            style={{
              color: GRIS,
              fontSize: 40,
              marginTop: 30,
              opacity: p2,
            }}
          >
            {bloque.pie}
          </div>
        ) : null}
      </div>
    </AbsoluteFill>
  );
};

// ---------------------------------------------------------------------------
// capas
// ---------------------------------------------------------------------------
const CAPAS_EJEMPLO: Capa[] = [
  { nombre: "Miel", etiqueta: "Miel", densidad: "1.42", color: "#8A4B12", alto: 1.5 },
  { nombre: "Jabon", etiqueta: "Jabón líquido", densidad: "1.06", color: "#1FA53C", alto: 1.12 },
  { nombre: "Agua", etiqueta: "Agua roja", densidad: "1.00", color: "#E01B24", alto: 0.95 },
  { nombre: "Aceite", etiqueta: "Aceite", densidad: "0.92", color: "#F2CF00", alto: 0.95 },
  { nombre: "Alcohol", etiqueta: "Alcohol", densidad: "0.86", color: "#BFE6F7", alto: 0.82 },
];

const Capas: React.FC<{ bloque: BloqueCapas }> = ({ bloque }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const inicio = bloque.inicio;
  const capas =
    bloque.capas && bloque.capas.length > 0 ? bloque.capas : CAPAS_EJEMPLO;
  const etiquetasCue = cueFrame(inicio, bloque.etiquetas_en, fps, inicio + 6);
  const paso = Math.max(0.1, Number(bloque.paso ?? 1.1));
  const foto = bloque.foto ? bloque.foto : null;
  const pFoto = progreso(frame, fps, Math.round(0.3 * fps), 0.6);
  const pFotoSalida =
    1 - progreso(frame, fps, Math.max(0, etiquetasCue - Math.round(0.35 * fps)), 0.35);
  const opacidadFoto = foto ? pFoto * pFotoSalida : 0;

  return (
    <AbsoluteFill>
      <Cabecera texto={bloque.cabecera ?? "El esquema"} />
      <div
        style={{
          position: "absolute",
          left: 0,
          right: 0,
          top: 190,
          bottom: 50,
          display: "flex",
          justifyContent: "center",
          alignItems: "center",
          gap: 44,
          padding: "0 110px",
          boxSizing: "border-box",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 26 }}>
          <div
            style={{
              width: 300,
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
            }}
          >
            <div
              style={{
                color: GRIS,
                fontSize: 26,
                height: 46,
                display: "flex",
                alignItems: "center",
              }}
            >
              {bloque.menos ?? "↑ menos denso"}
            </div>
            <div
              style={{
                width: 280,
                height: 620,
                border: `4px solid ${BLANCO}`,
                borderRadius: 20,
                padding: 8,
                display: "flex",
                flexDirection: "column-reverse",
                boxSizing: "border-box",
              }}
            >
              {capas.map((capa, i) => {
                const p = progreso(frame, fps, Math.round(i * 0.09 * fps), 0.55);
                return (
                  <div
                    key={`${capa.nombre}-${i}`}
                    style={{
                      flexGrow: Math.max(0.05, Number(capa.alto ?? 1)),
                      flexBasis: 0,
                      minHeight: 0,
                      padding: "0 4px",
                      display: "flex",
                    }}
                  >
                    <div
                      style={{
                        flex: 1,
                        backgroundColor: capa.color ?? AZUL_CLARO,
                        opacity: 0.95,
                        borderRadius: 8,
                        transform: `scaleY(${p})`,
                        transformOrigin: "bottom",
                      }}
                    />
                  </div>
                );
              })}
            </div>
            <div
              style={{
                color: GRIS,
                fontSize: 26,
                height: 46,
                display: "flex",
                alignItems: "center",
              }}
            >
              {bloque.mas ?? "más denso ↓"}
            </div>
          </div>

          <div
            style={{
              width: 470,
              height: 620,
              display: "flex",
              flexDirection: "column-reverse",
              position: "relative",
            }}
          >
            <div
              style={{
                position: "absolute",
                top: -44,
                right: 0,
                color: GRIS,
                fontSize: 26,
              }}
            >
              {bloque.unidad ?? "densidad  (g/cm³)"}
            </div>
            {capas.map((capa, i) => {
              const cue = etiquetasCue + Math.round((0.2 + paso * i) * fps);
              const p = progreso(frame, fps, cue, 0.45);
              const color = capa.color ?? AZUL_CLARO;
              const texto = `${capa.etiqueta ?? capa.nombre}${
                capa.densidad !== undefined ? `   ${capa.densidad}` : ""
              }`;
              return (
                <div
                  key={`${capa.nombre}-${i}`}
                  style={{
                    flexGrow: Math.max(0.05, Number(capa.alto ?? 1)),
                    flexBasis: 0,
                    minHeight: 0,
                    display: "flex",
                    alignItems: "center",
                    padding: "4px 0",
                    opacity: p,
                    transform: `translateX(${(1 - p) * 26}px)`,
                  }}
                >
                  <div
                    style={{
                      width: 440,
                      height: "78%",
                      maxHeight: 86,
                      minHeight: 44,
                      borderRadius: 14,
                      border: `2px solid ${color}`,
                      backgroundColor: alfa(color, 0.24),
                      display: "flex",
                      alignItems: "center",
                      gap: 16,
                      padding: "0 20px",
                      boxSizing: "border-box",
                    }}
                  >
                    <span style={{ color, fontSize: 26 }}>◀</span>
                    <span
                      style={{
                        color: BLANCO,
                        fontSize: 30,
                        fontWeight: 600,
                        whiteSpace: "nowrap",
                      }}
                    >
                      {texto}
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {foto ? (
          <div
            style={{
              width: 520,
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              opacity: opacidadFoto,
              transform: `translateX(${(1 - pFoto) * 30}px)`,
            }}
          >
            <div
              style={{
                border: `3px solid ${BLANCO}`,
                borderRadius: 14,
                overflow: "hidden",
                backgroundColor: GRIS_OSC,
                padding: 6,
                maxWidth: 520,
              }}
            >
              <Img
                src={staticFile(foto)}
                style={{
                  display: "block",
                  maxWidth: 500,
                  maxHeight: 560,
                  objectFit: "contain",
                }}
              />
            </div>
            {bloque.pie_foto ? (
              <div style={{ color: GRIS, fontSize: 28, marginTop: 16 }}>
                {bloque.pie_foto}
              </div>
            ) : null}
          </div>
        ) : null}
      </div>
    </AbsoluteFill>
  );
};

// ---------------------------------------------------------------------------
// dos_paneles
// ---------------------------------------------------------------------------
const DosPaneles: React.FC<{ bloque: BloqueDosPaneles }> = ({ bloque }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const inicio = bloque.inicio;
  const lados: Array<{ datos: PanelLado; defecto: number }> = [
    { datos: bloque.izquierda ?? {}, defecto: inicio + 1 },
    { datos: bloque.derecha ?? {}, defecto: inicio + 3 },
  ];
  const sello = bloque.sello;
  const pSello = sello
    ? progreso(frame, fps, cueFrame(inicio, sello.en, fps, inicio + 8), 0.4)
    : 0;
  const colorSello = sello?.color ?? ROJO;

  return (
    <AbsoluteFill>
      <Cabecera texto={bloque.cabecera ?? "Dos ideas"} />
      <div
        style={{
          position: "absolute",
          left: 110,
          right: 110,
          top: 230,
          display: "flex",
          justifyContent: "center",
          gap: 70,
        }}
      >
        {lados.map(({ datos, defecto }, i) => {
          const p = progreso(frame, fps, cueFrame(inicio, datos.en, fps, defecto), 0.45);
          const color = datos.color ?? AZUL_CLARO;
          const esCheck = datos.icono === "check";
          const esCruz = datos.icono === "cruz";
          return (
            <div
              key={i}
              style={{
                width: 760,
                height: 520,
                borderRadius: 26,
                border: `3px solid ${color}`,
                backgroundColor: alfa(color, 0.08),
                opacity: p,
                transform: `translateY(${(1 - p) * 28}px)`,
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                padding: "36px 44px",
                boxSizing: "border-box",
              }}
            >
              {esCheck || esCruz ? (
                <div
                  style={{
                    height: 110,
                    display: "flex",
                    alignItems: "center",
                    color: esCheck ? VERDE : ROJO,
                    fontSize: 104,
                    fontWeight: 800,
                    lineHeight: 1,
                  }}
                >
                  {esCheck ? "✓" : "✕"}
                </div>
              ) : (
                <div style={{ height: 110 }} />
              )}
              <div
                style={{
                  color,
                  fontSize: 54,
                  fontWeight: 700,
                  marginTop: 14,
                  textAlign: "center",
                }}
              >
                {datos.titulo}
              </div>
              <div
                style={{
                  display: "flex",
                  flexDirection: "column",
                  gap: 22,
                  alignItems: "center",
                  marginTop: 34,
                }}
              >
                {(datos.lineas ?? []).map((linea, j) => (
                  <div
                    key={j}
                    style={{ color: BLANCO, fontSize: 38, textAlign: "center" }}
                  >
                    {linea}
                  </div>
                ))}
              </div>
            </div>
          );
        })}
      </div>
      {sello ? (
        <div
          style={{
            position: "absolute",
            left: 0,
            right: 0,
            bottom: 90,
            display: "flex",
            justifyContent: "center",
            opacity: pSello,
            transform: `rotate(-2.5deg) scale(${0.9 + 0.1 * pSello})`,
          }}
        >
          <div
            style={{
              border: `4px solid ${colorSello}`,
              backgroundColor: alfa(colorSello, 0.16),
              color: colorSello,
              fontSize: 46,
              fontWeight: 800,
              letterSpacing: 6,
              padding: "16px 56px",
              borderRadius: 14,
            }}
          >
            {sello.texto ?? "TEMPORAL"}
          </div>
        </div>
      ) : null}
    </AbsoluteFill>
  );
};

// ---------------------------------------------------------------------------
// tarjetas
// ---------------------------------------------------------------------------
const Tarjetas: React.FC<{ bloque: BloqueTarjetas }> = ({ bloque }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const inicio = bloque.inicio;
  const filas: FilaTarjeta[] = bloque.filas ?? [];
  const pNota = bloque.nota
    ? progreso(frame, fps, cueFrame(inicio, bloque.nota_en, fps, inicio + 12), 0.4)
    : 0;

  return (
    <AbsoluteFill>
      <Cabecera texto={bloque.cabecera ?? "Datos"} />
      <div
        style={{
          position: "absolute",
          left: 190,
          right: 190,
          top: 210,
          display: "flex",
          flexDirection: "column",
          gap: 26,
        }}
      >
        {filas.map((fila, i) => {
          const p = progreso(
            frame,
            fps,
            cueFrame(inicio, fila.en, fps, inicio + 1 + i * 2),
            0.45,
          );
          return (
            <div
              key={i}
              style={{
                height: 118,
                borderRadius: 16,
                backgroundColor: GRIS_OSC,
                border: `2px solid ${BORDE}`,
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                padding: "0 38px",
                boxSizing: "border-box",
                opacity: p,
                transform: `translateX(${(1 - p) * 24}px)`,
              }}
            >
              <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                <div style={{ color: BLANCO, fontSize: 40, fontWeight: 600 }}>
                  {fila.texto}
                </div>
                {fila.detalle ? (
                  <div style={{ color: GRIS, fontSize: 27 }}>{fila.detalle}</div>
                ) : null}
              </div>
              <div
                style={{
                  color: fila.color ?? AMARILLO,
                  fontSize: 40,
                  fontWeight: 700,
                }}
              >
                {fila.valor}
              </div>
            </div>
          );
        })}
      </div>
      {bloque.nota ? (
        <div
          style={{
            position: "absolute",
            left: 190,
            right: 190,
            bottom: 80,
            textAlign: "center",
            color: GRIS,
            fontSize: 36,
            opacity: pNota,
          }}
        >
          {bloque.nota}
        </div>
      ) : null}
    </AbsoluteFill>
  );
};

// ---------------------------------------------------------------------------
// checks
// ---------------------------------------------------------------------------
const FilaCheck: React.FC<{
  item: ItemCue;
  frame: number;
  fps: number;
  cue: number;
}> = ({ item, frame, fps, cue }) => {
  const p = progreso(frame, fps, cue, 0.45);
  return (
    <div
      style={{
        height: 98,
        borderRadius: 16,
        backgroundColor: GRIS_OSC,
        border: `2px solid ${BORDE}`,
        display: "flex",
        alignItems: "center",
        gap: 28,
        padding: "0 36px",
        boxSizing: "border-box",
        opacity: p,
        transform: `translateX(${(1 - p) * 24}px)`,
      }}
    >
      <span
        style={{
          color: VERDE,
          fontSize: 52,
          fontWeight: 800,
          lineHeight: 1,
        }}
      >
        ✓
      </span>
      <span style={{ color: BLANCO, fontSize: 40 }}>{item.texto}</span>
    </div>
  );
};

const Checks: React.FC<{ bloque: BloqueChecks }> = ({ bloque }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const inicio = bloque.inicio;
  const items: ItemCue[] = bloque.items ?? [];
  const mejoras =
    bloque.mejoras && (bloque.mejoras.items ?? []).length > 0
      ? bloque.mejoras
      : null;
  const tMejoras = mejoras ? (mejoras.en ?? inicio + 18) : null;
  const corte =
    tMejoras !== null
      ? Math.max(0, Math.round((tMejoras - 0.35 - inicio) * fps))
      : null;
  const mostrarConclusiones = corte === null || frame < corte;
  const opacidadConclusiones =
    corte === null
      ? 1
      : corte <= 0
        ? 0
        : interpolate(
            frame,
            [Math.max(0, corte - 9), corte],
            [1, 0],
            { extrapolateLeft: "clamp", extrapolateRight: "clamp" },
          );
  const mostrarMejoras =
    mejoras !== null && corte !== null && frame >= corte;
  const pNotaMejoras =
    mejoras && tMejoras !== null
      ? progreso(
          frame,
          fps,
          cueFrame(inicio, mejoras.nota_en, fps, tMejoras + 7),
          0.4,
        )
      : 0;

  return (
    <AbsoluteFill>
      {mostrarConclusiones ? (
        <div style={{ position: "absolute", inset: 0, opacity: opacidadConclusiones }}>
          <Cabecera texto={bloque.cabecera ?? "Conclusiones"} color={VERDE} />
          <div
            style={{
              position: "absolute",
              left: 150,
              right: 150,
              top: 210,
              display: "flex",
              flexDirection: "column",
              gap: 20,
            }}
          >
            {items.map((item, i) => (
              <FilaCheck
                key={i}
                item={item}
                frame={frame}
                fps={fps}
                cue={cueFrame(inicio, item.en, fps, inicio + 0.6 + i * 1.4)}
              />
            ))}
          </div>
        </div>
      ) : null}

      {mostrarMejoras && mejoras && tMejoras !== null ? (
        <div style={{ position: "absolute", inset: 0 }}>
          <Cabecera texto={mejoras.cabecera ?? "Para mejorar"} color={AZUL} />
          <div
            style={{
              position: "absolute",
              left: 260,
              right: 260,
              top: 220,
              display: "flex",
              flexDirection: "column",
              gap: 24,
            }}
          >
            {(mejoras.items ?? []).map((item, i) => {
              const p = progreso(
                frame,
                fps,
                cueFrame(inicio, item.en, fps, tMejoras + 0.6 + i * 1.6),
                0.45,
              );
              return (
                <div
                  key={i}
                  style={{
                    height: 104,
                    borderRadius: 16,
                    backgroundColor: alfa(AZUL, 0.18),
                    border: `2px solid ${AZUL}`,
                    display: "flex",
                    alignItems: "center",
                    gap: 28,
                    padding: "0 36px",
                    boxSizing: "border-box",
                    opacity: p,
                    transform: `translateY(${(1 - p) * 20}px)`,
                  }}
                >
                  <div
                    style={{
                      width: 18,
                      height: 18,
                      borderRadius: "50%",
                      backgroundColor: AZUL_CLARO,
                    }}
                  />
                  <span style={{ color: BLANCO, fontSize: 40 }}>{item.texto}</span>
                </div>
              );
            })}
          </div>
          {mejoras.nota ? (
            <div
              style={{
                position: "absolute",
                left: 260,
                right: 260,
                bottom: 90,
                textAlign: "center",
                color: GRIS,
                fontSize: 36,
                opacity: pNotaMejoras,
              }}
            >
              {mejoras.nota}
            </div>
          ) : null}
        </div>
      ) : null}
    </AbsoluteFill>
  );
};

// ---------------------------------------------------------------------------
// cierre
// ---------------------------------------------------------------------------
const Cierre: React.FC<{ bloque: BloqueCierre }> = ({ bloque }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = progreso(frame, fps, 0, 0.8);
  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center" }}>
      <div
        style={{
          position: "absolute",
          width: 920,
          height: 920,
          borderRadius: "50%",
          backgroundColor: alfa(VERDE, 0.12),
          transform: `scale(${0.85 + 0.15 * p})`,
        }}
      />
      <div
        style={{
          textAlign: "center",
          opacity: p,
          transform: `translateY(${(1 - p) * 26}px)`,
        }}
      >
        <div
          style={{
            color: BLANCO,
            fontSize: 132,
            fontWeight: 700,
            lineHeight: 1.1,
          }}
        >
          {bloque.texto ?? "Gracias"}
        </div>
        {bloque.subtexto ? (
          <div style={{ color: VERDE, fontSize: 46, marginTop: 34 }}>
            {bloque.subtexto}
          </div>
        ) : null}
      </div>
    </AbsoluteFill>
  );
};

// ---------------------------------------------------------------------------
// linea_tiempo
// ---------------------------------------------------------------------------
const LineaTiempo: React.FC<{ bloque: BloqueLineaTiempo }> = ({ bloque }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const inicio = bloque.inicio;
  const hitos = bloque.hitos ?? [];
  const pEje = progreso(frame, fps, 0, 0.5);
  const ancho = 1500;
  const izquierda = (1920 - ancho) / 2;

  return (
    <AbsoluteFill>
      <Cabecera texto={bloque.cabecera ?? "Línea de tiempo"} />
      <div
        style={{
          position: "absolute",
          left: izquierda,
          top: 600,
          width: ancho,
          height: 8,
        }}
      >
        <div
          style={{
            width: `${pEje * 100}%`,
            height: 8,
            backgroundColor: GRIS,
            borderRadius: 4,
          }}
        />
      </div>
      {hitos.map((hito, i) => {
        const x = hitos.length <= 1 ? 0.5 : i / (hitos.length - 1);
        const p = progreso(
          frame,
          fps,
          cueFrame(inicio, hito.en, fps, inicio),
          0.45,
        );
        const color = hito.color ?? AZUL_CLARO;
        return (
          <div
            key={i}
            style={{
              position: "absolute",
              left: izquierda + x * ancho,
              top: 604,
              width: 0,
              opacity: p,
            }}
          >
            <div
              style={{
                position: "absolute",
                left: -16,
                top: -16,
                width: 32,
                height: 32,
                borderRadius: "50%",
                backgroundColor: color,
                transform: `scale(${p})`,
              }}
            />
            <div
              style={{
                position: "absolute",
                left: -190,
                width: 380,
                top: -130,
                textAlign: "center",
                color: BLANCO,
                fontSize: 34,
                fontWeight: 600,
              }}
            >
              {hito.fecha}
            </div>
            <div
              style={{
                position: "absolute",
                left: -190,
                width: 380,
                top: 44,
                textAlign: "center",
                color: GRIS,
                fontSize: 30,
              }}
            >
              {hito.etiqueta}
            </div>
          </div>
        );
      })}
    </AbsoluteFill>
  );
};

// ---------------------------------------------------------------------------
// codigo
// ---------------------------------------------------------------------------
const Codigo: React.FC<{ bloque: BloqueCodigo }> = ({ bloque }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const inicio = bloque.inicio;
  const lineas = String(bloque.codigo ?? "")
    .replace(/\r\n/g, "\n")
    .split("\n");
  const rangos: RangoCodigo[] = bloque.rangos ?? [];
  const t = inicio + frame / fps;
  let activo: RangoCodigo | null = null;
  let activoEn = -Infinity;
  for (const rango of rangos) {
    const rEn = rango.en ?? inicio;
    if (t >= rEn && t < rEn + 0.9 && rEn >= activoEn) {
      activo = rango;
      activoEn = rEn;
    }
  }
  const p = progreso(frame, fps, Math.round(0.15 * fps), 0.55);
  const colorRango = activo?.color ?? AMARILLO;

  return (
    <AbsoluteFill>
      <Cabecera texto={bloque.cabecera ?? "Código"} />
      <div
        style={{
          position: "absolute",
          left: 160,
          right: 160,
          top: 210,
          bottom: 100,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
        }}
      >
        <div
          style={{
            backgroundColor: GRIS_OSC,
            border: `2px solid ${BORDE}`,
            borderRadius: 20,
            padding: "40px 52px",
            opacity: p,
            transform: `translateX(${(1 - p) * 26}px)`,
            maxWidth: 1560,
            maxHeight: "100%",
            overflow: "hidden",
            boxSizing: "border-box",
          }}
        >
          {lineas.map((linea, i) => {
            const num = i + 1;
            const desde = activo?.desde ?? 1;
            const hasta = activo?.hasta ?? desde;
            const resaltada = activo !== null && num >= desde && num <= hasta;
            return (
              <div
                key={i}
                style={{
                  display: "flex",
                  fontFamily: MONO,
                  fontSize: 30,
                  lineHeight: 1.55,
                  color: BLANCO,
                  whiteSpace: "pre",
                  backgroundColor: resaltada
                    ? alfa(colorRango, 0.18)
                    : "transparent",
                  borderLeft: resaltada
                    ? `5px solid ${colorRango}`
                    : "5px solid transparent",
                  paddingLeft: 16,
                  marginLeft: -16,
                }}
              >
                {linea || " "}
              </div>
            );
          })}
        </div>
      </div>
    </AbsoluteFill>
  );
};

// ---------------------------------------------------------------------------
// grafica
// ---------------------------------------------------------------------------
const Grafica: React.FC<{ bloque: BloqueGrafica }> = ({ bloque }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const inicio = bloque.inicio;
  const datos: DatoGrafica[] = bloque.valores ?? bloque.datos ?? [];
  const maximo = Math.max(
    1,
    ...datos.map((dato) => Math.max(0, Number(dato.valor) || 0)),
  );

  return (
    <AbsoluteFill>
      <Cabecera texto={bloque.cabecera ?? "Comparativa"} />
      <div
        style={{
          position: "absolute",
          left: 140,
          right: 140,
          top: 230,
          bottom: 110,
          display: "flex",
          alignItems: "flex-end",
          justifyContent: "center",
          gap: 56,
        }}
      >
        {datos.map((dato, i) => {
          const p = progreso(
            frame,
            fps,
            cueFrame(inicio, dato.en, fps, inicio),
            0.55,
          );
          const color = dato.color ?? AZUL_CLARO;
          const altura = Math.max(
            14,
            (Math.max(0, Number(dato.valor) || 0) / maximo) * 520,
          );
          const etiqueta = dato.etiqueta ?? dato.label ?? "";
          return (
            <div
              key={i}
              style={{
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                width: 150,
              }}
            >
              <div
                style={{
                  color: BLANCO,
                  fontSize: 34,
                  fontWeight: 600,
                  marginBottom: 12,
                  opacity: p,
                }}
              >
                {dato.valor}
              </div>
              <div
                style={{
                  width: 112,
                  height: altura,
                  borderRadius: "10px 10px 0 0",
                  backgroundColor: alfa(color, 0.78),
                  border: `2px solid ${color}`,
                  transform: `scaleY(${p})`,
                  transformOrigin: "bottom",
                  opacity: 0.8 + 0.2 * p,
                }}
              />
              <div
                style={{ height: 2, width: 150, backgroundColor: GRIS }}
              />
              <div
                style={{
                  color: BLANCO,
                  fontSize: 30,
                  marginTop: 14,
                  opacity: p,
                  textAlign: "center",
                }}
              >
                {etiqueta}
              </div>
            </div>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};

// ---------------------------------------------------------------------------
// diagrama
// ---------------------------------------------------------------------------
const ESCALA_MANIM = 135;

const Diagrama: React.FC<{ bloque: BloqueDiagrama }> = ({ bloque }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const inicio = bloque.inicio;
  const nodos: NodoDiagrama[] = bloque.nodos ?? [];
  const flechas = bloque.flechas ?? bloque.edges ?? [];
  const pos = (nodo: NodoDiagrama) => ({
    x: 960 + (nodo.x ?? 0) * ESCALA_MANIM,
    y: 540 - (nodo.y ?? 0) * ESCALA_MANIM,
    w: (nodo.ancho ?? 2.5) * ESCALA_MANIM,
    h: (nodo.alto ?? 0.75) * ESCALA_MANIM,
  });
  const porId = new Map(nodos.map((nodo) => [String(nodo.id), nodo]));

  return (
    <AbsoluteFill>
      <Cabecera texto={bloque.cabecera ?? "Diagrama"} />
      <svg
        width={1920}
        height={1080}
        viewBox="0 0 1920 1080"
        style={{ position: "absolute", inset: 0 }}
      >
        {flechas.map((flecha, i) => {
          const origen = porId.get(String(flecha.desde));
          const destino = porId.get(String(flecha.hacia));
          if (!origen || !destino) {
            return null;
          }
          const po = pos(origen);
          const pd = pos(destino);
          const dx = pd.x - po.x;
          const dy = pd.y - po.y;
          const largo = Math.hypot(dx, dy) || 1;
          const ux = dx / largo;
          const uy = dy / largo;
          const recorteO = Math.min(
            Math.abs(ux) > 0.001 ? po.w / 2 / Math.abs(ux) : Infinity,
            Math.abs(uy) > 0.001 ? po.h / 2 / Math.abs(uy) : Infinity,
          );
          const recorteD = Math.min(
            Math.abs(ux) > 0.001 ? pd.w / 2 / Math.abs(ux) : Infinity,
            Math.abs(uy) > 0.001 ? pd.h / 2 / Math.abs(uy) : Infinity,
          );
          const x1 = po.x + ux * (recorteO + 10);
          const y1 = po.y + uy * (recorteO + 10);
          const x2 = pd.x - ux * (recorteD + 10);
          const y2 = pd.y - uy * (recorteD + 10);
          const p = progreso(
            frame,
            fps,
            cueFrame(inicio, flecha.en, fps, inicio),
            0.45,
          );
          const color = flecha.color ?? AZUL_CLARO;
          const x2p = x1 + (x2 - x1) * p;
          const y2p = y1 + (y2 - y1) * p;
          const ang = Math.atan2(uy, ux);
          const punta = 26;
          const p1x = x2p - punta * Math.cos(ang - 0.45);
          const p1y = y2p - punta * Math.sin(ang - 0.45);
          const p2x = x2p - punta * Math.cos(ang + 0.45);
          const p2y = y2p - punta * Math.sin(ang + 0.45);
          return (
            <g key={i} opacity={p}>
              <line
                x1={x1}
                y1={y1}
                x2={x2p}
                y2={y2p}
                stroke={color}
                strokeWidth={6}
                strokeLinecap="round"
              />
              <polygon
                points={`${x2p},${y2p} ${p1x},${p1y} ${p2x},${p2y}`}
                fill={color}
              />
            </g>
          );
        })}
      </svg>
      {nodos.map((nodo, i) => {
        const { x, y, w, h } = pos(nodo);
        const color = nodo.color ?? AZUL_CLARO;
        const p = progreso(
          frame,
          fps,
          cueFrame(inicio, nodo.en, fps, inicio),
          0.45,
        );
        return (
          <div
            key={i}
            style={{
              position: "absolute",
              left: x - w / 2,
              top: y - h / 2,
              width: w,
              height: h,
              borderRadius: 16,
              border: `3px solid ${color}`,
              backgroundColor: alfa(color, 0.14),
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              color: BLANCO,
              fontSize: 34,
              fontWeight: 600,
              padding: "0 14px",
              boxSizing: "border-box",
              textAlign: "center",
              opacity: p,
              transform: `scale(${0.92 + 0.08 * p})`,
            }}
          >
            {nodo.etiqueta ?? nodo.id}
          </div>
        );
      })}
    </AbsoluteFill>
  );
};

// ---------------------------------------------------------------------------
// selector
// ---------------------------------------------------------------------------
export const BloqueVista: React.FC<{ bloque: Bloque }> = ({ bloque }) => {
  switch (bloque.tipo) {
    case "titulo":
      return <Titulo bloque={bloque} />;
    case "capas":
      return <Capas bloque={bloque} />;
    case "dos_paneles":
      return <DosPaneles bloque={bloque} />;
    case "tarjetas":
      return <Tarjetas bloque={bloque} />;
    case "checks":
      return <Checks bloque={bloque} />;
    case "cierre":
      return <Cierre bloque={bloque} />;
    case "linea_tiempo":
      return <LineaTiempo bloque={bloque} />;
    case "codigo":
      return <Codigo bloque={bloque} />;
    case "grafica":
      return <Grafica bloque={bloque} />;
    case "diagrama":
      return <Diagrama bloque={bloque} />;
    default:
      return null;
  }
};
