import { GraficoBarras } from "../../componentes/GraficoBarras";
import type { GraficoDemoProps } from "../../tipos";

/** Composición de ejemplo de la librería de gráficos animados. */
export const DemoGrafico: React.FC<GraficoDemoProps> = ({
  titulo,
  subtitulo,
  datos,
  maximo,
  unidad,
}) => {
  return (
    <GraficoBarras
      titulo={titulo}
      subtitulo={subtitulo}
      datos={datos}
      maximo={maximo}
      unidad={unidad}
    />
  );
};
