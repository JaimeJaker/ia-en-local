/**
 * Tipos de los props que genera `puente.py` y consumen las composiciones.
 * Los tiempos de los bloques y de sus elementos (`en`, `etiquetas_en`, ...)
 * están en segundos absolutos del vídeo, igual que en `historia.json`.
 */

export type BloqueTitulo = {
  tipo: "titulo";
  inicio: number;
  titulo?: string;
  titulo2?: string;
  pie?: string;
};

export type Capa = {
  nombre: string;
  etiqueta?: string;
  densidad?: string | number;
  color?: string;
  alto?: number;
};

export type BloqueCapas = {
  tipo: "capas";
  inicio: number;
  cabecera?: string;
  unidad?: string;
  capas?: Capa[];
  foto?: string | null;
  foto_altura?: number;
  pie_foto?: string;
  etiquetas_en?: number;
  paso?: number;
  menos?: string;
  mas?: string;
};

export type PanelLado = {
  titulo?: string;
  color?: string;
  lineas?: string[];
  icono?: string;
  en?: number;
};

export type BloqueDosPaneles = {
  tipo: "dos_paneles";
  inicio: number;
  cabecera?: string;
  izquierda?: PanelLado;
  derecha?: PanelLado;
  sello?: { texto?: string; color?: string; en?: number };
};

export type FilaTarjeta = {
  texto: string;
  detalle?: string;
  valor?: string;
  color?: string;
  en?: number;
};

export type BloqueTarjetas = {
  tipo: "tarjetas";
  inicio: number;
  cabecera?: string;
  filas?: FilaTarjeta[];
  nota?: string;
  nota_en?: number;
};

export type ItemCue = { texto: string; en?: number };

export type Mejoras = {
  en?: number;
  cabecera?: string;
  items?: ItemCue[];
  nota?: string;
  nota_en?: number;
};

export type BloqueChecks = {
  tipo: "checks";
  inicio: number;
  cabecera?: string;
  items?: ItemCue[];
  mejoras?: Mejoras | null;
};

export type BloqueCierre = {
  tipo: "cierre";
  inicio: number;
  texto?: string;
  subtexto?: string;
  espera?: number;
};

export type Hito = {
  fecha?: string;
  etiqueta?: string;
  color?: string;
  en?: number;
};

export type BloqueLineaTiempo = {
  tipo: "linea_tiempo";
  inicio: number;
  cabecera?: string;
  hitos?: Hito[];
};

export type RangoCodigo = {
  desde?: number;
  hasta?: number;
  color?: string;
  en?: number;
};

export type BloqueCodigo = {
  tipo: "codigo";
  inicio: number;
  cabecera?: string;
  codigo?: string;
  rangos?: RangoCodigo[];
};

export type DatoGrafica = {
  valor: number;
  etiqueta?: string;
  label?: string;
  color?: string;
  en?: number;
};

export type BloqueGrafica = {
  tipo: "grafica";
  inicio: number;
  cabecera?: string;
  valores?: DatoGrafica[];
  datos?: DatoGrafica[];
};

export type NodoDiagrama = {
  id: string;
  etiqueta?: string;
  x?: number;
  y?: number;
  ancho?: number;
  alto?: number;
  color?: string;
  en?: number;
};

export type FlechaDiagrama = {
  desde: string;
  hacia: string;
  color?: string;
  en?: number;
};

export type BloqueDiagrama = {
  tipo: "diagrama";
  inicio: number;
  cabecera?: string;
  nodos?: NodoDiagrama[];
  flechas?: FlechaDiagrama[];
  edges?: FlechaDiagrama[];
};

export type Bloque =
  | BloqueTitulo
  | BloqueCapas
  | BloqueDosPaneles
  | BloqueTarjetas
  | BloqueChecks
  | BloqueCierre
  | BloqueLineaTiempo
  | BloqueCodigo
  | BloqueGrafica
  | BloqueDiagrama;

export type SfxCue = {
  /** Fotograma absoluto en el que empieza el efecto. */
  frame: number;
  /** Ruta relativa a public/ (por ejemplo "jobs/demo/whoosh.wav"). */
  archivo: string;
  /** Volumen 0-1; si falta, el componente usa 0.25. */
  volumen?: number;
};

export type MusicaFondoCue = {
  /** Ruta relativa a public/ (por ejemplo "jobs/demo/tema.mp3"). */
  archivo: string;
  /** Volumen 0-1. */
  volumen: number;
  /** Fundido de entrada en segundos. */
  entrada: number;
  /** Fundido de salida en segundos. */
  salida: number;
  /** Repetir la pista hasta el final del video. */
  bucle: boolean;
};

export type HistoriaProps = {
  fps: number;
  ancho: number;
  alto: number;
  duracion: number;
  audio: string | null;
  sfx?: SfxCue[];
  musica?: MusicaFondoCue | null;
  titulo?: string;
  bloques: Bloque[];
};

export type Cue = {
  id?: string;
  start: number;
  end: number;
  text?: string;
};

export type TimelineProps = {
  fps: number;
  ancho: number;
  alto: number;
  total: number;
  audio: string | null;
  sfx?: SfxCue[];
  musica?: MusicaFondoCue | null;
  cues: Cue[];
  subtitulos?: boolean;
};

/** Props de las composiciones de plantilla (intro/outro, comparativa, gráfico). */
export type PlantillaBaseProps = {
  fps?: number;
  ancho?: number;
  alto?: number;
  duracion?: number;
};

export type IntroOutroProps = PlantillaBaseProps & {
  kicker?: string;
  titulo: string;
  subtitulo?: string;
  pie?: string;
  cierreTitulo?: string;
  cierreTexto?: string;
  siguiente?: string;
  llamada?: string;
  acento?: string;
};

export type LadoComparativaProps = {
  titulo: string;
  color?: string;
  puntos: string[];
};

export type ComparativaDemoProps = PlantillaBaseProps & {
  cabecera?: string;
  izquierda: LadoComparativaProps;
  derecha: LadoComparativaProps;
  veredicto?: string;
};

export type DatoBarraProps = {
  etiqueta: string;
  valor: number;
  color?: string;
  sufijo?: string;
};

export type GraficoDemoProps = PlantillaBaseProps & {
  titulo?: string;
  subtitulo?: string;
  datos: DatoBarraProps[];
  maximo?: number;
  unidad?: string;
};
