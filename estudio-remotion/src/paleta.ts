export const FONDO = "#0B0A14";
export const BLANCO = "#F7F7FB";
export const GRIS = "#9AA0B4";
export const AZUL = "#0B5DC0";
export const AZUL_CLARO = "#7FD4FF";
export const VERDE = "#3EE07F";
export const ROJO = "#FF4C6A";
export const AMARILLO = "#FFD93D";
export const GRIS_OSC = "#1B1A2A";
export const BORDE = "#2A2A44";
export const FUENTE = '"Segoe UI", Arial, sans-serif';
export const MONO = 'Consolas, "Courier New", monospace';

export const alfa = (hex: string, opacidad: number): string => {
  const limpio = hex.replace("#", "");
  if (!/^[0-9a-fA-F]{6}$/.test(limpio)) {
    return hex;
  }
  const r = parseInt(limpio.slice(0, 2), 16);
  const g = parseInt(limpio.slice(2, 4), 16);
  const b = parseInt(limpio.slice(4, 6), 16);
  return `rgba(${r}, ${g}, ${b}, ${opacidad})`;
};
