import { Comparativa } from "../../componentes/Comparativa";
import type { ComparativaDemoProps } from "../../tipos";

/** Composición de ejemplo de la librería de comparativas. */
export const DemoComparativa: React.FC<ComparativaDemoProps> = ({
  cabecera,
  izquierda,
  derecha,
  veredicto,
}) => {
  return (
    <Comparativa
      cabecera={cabecera}
      izquierda={izquierda}
      derecha={derecha}
      veredicto={veredicto}
    />
  );
};
