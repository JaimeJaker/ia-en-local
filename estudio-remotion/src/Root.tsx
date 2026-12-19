import { CalculateMetadataFunction, Composition } from "remotion";
import { Historia } from "./Historia";
import { Prueba } from "./Prueba";
import { Timeline } from "./Timeline";
import type {
  ComparativaDemoProps,
  GraficoDemoProps,
  HistoriaProps,
  IntroOutroProps,
  PlantillaBaseProps,
  TimelineProps,
} from "./tipos";
import { DemoComparativa } from "./videos/plantillas/Comparativa";
import { DemoGrafico } from "./videos/plantillas/GraficoBarras";
import { DemoIntroOutro } from "./videos/plantillas/IntroOutro";

const FPS_DEFECTO = 30;

const calcularHistoria: CalculateMetadataFunction<HistoriaProps> = ({
  props,
}) => {
  const fps =
    Number.isFinite(props.fps) && props.fps > 0 ? props.fps : FPS_DEFECTO;
  const duracion =
    Number.isFinite(props.duracion) && props.duracion > 0 ? props.duracion : 5;
  return {
    fps,
    width: props.ancho > 0 ? props.ancho : 1920,
    height: props.alto > 0 ? props.alto : 1080,
    durationInFrames: Math.max(1, Math.ceil(duracion * fps)),
  };
};

const calcularTimeline: CalculateMetadataFunction<TimelineProps> = ({
  props,
}) => {
  const fps =
    Number.isFinite(props.fps) && props.fps > 0 ? props.fps : FPS_DEFECTO;
  const total =
    Number.isFinite(props.total) && props.total > 0 ? props.total : 5;
  return {
    fps,
    width: props.ancho > 0 ? props.ancho : 1920,
    height: props.alto > 0 ? props.alto : 1080,
    durationInFrames: Math.max(1, Math.ceil(total * fps)),
  };
};

const metadatosPlantilla = (
  props: PlantillaBaseProps & { duracionDefecto?: number },
) => {
  const fps =
    typeof props.fps === "number" && Number.isFinite(props.fps) && props.fps > 0
      ? props.fps
      : FPS_DEFECTO;
  const duracion =
    typeof props.duracion === "number" &&
    Number.isFinite(props.duracion) &&
    props.duracion > 0
      ? props.duracion
      : (props.duracionDefecto ?? 5);
  return {
    fps,
    width:
      typeof props.ancho === "number" && props.ancho > 0 ? props.ancho : 1920,
    height:
      typeof props.alto === "number" && props.alto > 0 ? props.alto : 1080,
    durationInFrames: Math.max(1, Math.ceil(duracion * fps)),
  };
};

const calcularIntroOutro: CalculateMetadataFunction<IntroOutroProps> = ({
  props,
}) => metadatosPlantilla(props);

const calcularComparativa: CalculateMetadataFunction<ComparativaDemoProps> = ({
  props,
}) => metadatosPlantilla(props);

const calcularGrafico: CalculateMetadataFunction<GraficoDemoProps> = ({
  props,
}) => metadatosPlantilla(props);

const historiaDemo: HistoriaProps = {
  fps: 30,
  ancho: 1920,
  alto: 1080,
  duracion: 3,
  audio: null,
  titulo: "Demostración",
  bloques: [
    {
      tipo: "titulo",
      inicio: 0,
      titulo: "Historia",
      titulo2: "Remotion",
      pie: "Props de ejemplo · edítalos en el panel Props",
    },
  ],
};

const timelineDemo: TimelineProps = {
  fps: 30,
  ancho: 1920,
  alto: 1080,
  total: 3,
  audio: null,
  subtitulos: true,
  cues: [
    { id: "L01", start: 0.2, end: 1.5, text: "Subtítulo de ejemplo del timeline" },
    { id: "L02", start: 1.6, end: 2.9, text: "Segundo cue sincronizado" },
  ],
};

const introOutroDemo: IntroOutroProps = {
  fps: 30,
  ancho: 1920,
  alto: 1080,
  duracion: 8,
  kicker: "ESTUDIO LOCAL",
  titulo: "Tu vídeo empieza aquí",
  subtitulo: "Plantilla reutilizable de intro y outro animados con Remotion.",
  pie: "Edita los textos con --props o reutiliza TarjetaIntro/TarjetaOutro",
  cierreTitulo: "Gracias por ver",
  cierreTexto: "Comparte este vídeo si te resultó útil.",
  siguiente: "Parte 2",
  llamada: "Suscríbete para más vídeos locales",
  acento: "#FFD93D",
};

const comparativaDemo: ComparativaDemoProps = {
  fps: 30,
  ancho: 1920,
  alto: 1080,
  duracion: 6,
  cabecera: "Comparativa",
  izquierda: {
    titulo: "Opción A",
    color: "#FF4C6A",
    puntos: [
      "Entrada más lenta",
      "Mayor coste por vídeo",
      "Depende de servicios externos",
    ],
  },
  derecha: {
    titulo: "Opción B",
    color: "#3EE07F",
    puntos: [
      "Todo se renderiza en local",
      "Control total del estilo",
      "Sin subir archivos fuera",
    ],
  },
  veredicto: "Opción B: mismo resultado, todo en tu equipo",
};

const graficoDemo: GraficoDemoProps = {
  fps: 30,
  ancho: 1920,
  alto: 1080,
  duracion: 6,
  titulo: "Tiempo ahorrado por tarea",
  subtitulo: "Minutos recuperados frente al flujo manual",
  unidad: "min",
  datos: [
    { etiqueta: "Transcribir", valor: 24 },
    { etiqueta: "Montar", valor: 18 },
    { etiqueta: "Revisar", valor: 12 },
    { etiqueta: "Exportar", valor: 9 },
  ],
};

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="Prueba"
        component={Prueba}
        durationInFrames={90}
        fps={30}
        width={1920}
        height={1080}
      />
      <Composition
        id="Historia"
        component={Historia}
        defaultProps={historiaDemo}
        calculateMetadata={calcularHistoria}
        durationInFrames={90}
        fps={FPS_DEFECTO}
        width={1920}
        height={1080}
      />
      <Composition
        id="Timeline"
        component={Timeline}
        defaultProps={timelineDemo}
        calculateMetadata={calcularTimeline}
        durationInFrames={90}
        fps={FPS_DEFECTO}
        width={1920}
        height={1080}
      />
      <Composition
        id="IntroOutro"
        component={DemoIntroOutro}
        defaultProps={introOutroDemo}
        calculateMetadata={calcularIntroOutro}
        durationInFrames={240}
        fps={FPS_DEFECTO}
        width={1920}
        height={1080}
      />
      <Composition
        id="Comparativa"
        component={DemoComparativa}
        defaultProps={comparativaDemo}
        calculateMetadata={calcularComparativa}
        durationInFrames={180}
        fps={FPS_DEFECTO}
        width={1920}
        height={1080}
      />
      <Composition
        id="GraficoBarras"
        component={DemoGrafico}
        defaultProps={graficoDemo}
        calculateMetadata={calcularGrafico}
        durationInFrames={180}
        fps={FPS_DEFECTO}
        width={1920}
        height={1080}
      />
    </>
  );
};
