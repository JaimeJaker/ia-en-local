import { CalculateMetadataFunction, Composition } from "remotion";
import { Historia } from "./Historia";
import { Prueba } from "./Prueba";
import { Timeline } from "./Timeline";
import type { HistoriaProps, TimelineProps } from "./tipos";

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
    </>
  );
};
