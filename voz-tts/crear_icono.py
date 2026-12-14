"""Genera el icono del Generador de Voz local: icono_voz.png e icono_voz.ico.

Ejecutar: & "C:\llm\envs\voz-tts\Scripts\python.exe" crear_icono.py
"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

DIRECTORIO = Path(__file__).resolve().parent
TAMANO = 512
FONDO = (18, 17, 16, 255)
BORDE = (58, 54, 49, 255)
AMBAR = (245, 165, 36)


def ambar(alpha):
    return (*AMBAR, alpha)


def construir_icono():
    icono = Image.new("RGBA", (TAMANO, TAMANO), (0, 0, 0, 0))
    draw = ImageDraw.Draw(icono)
    draw.rounded_rectangle((0, 0, TAMANO - 1, TAMANO - 1), radius=112, fill=FONDO)
    draw.rounded_rectangle((14, 14, TAMANO - 15, TAMANO - 15), radius=100, outline=BORDE, width=4)

    resplandor = Image.new("RGBA", (TAMANO, TAMANO), (0, 0, 0, 0))
    ImageDraw.Draw(resplandor).ellipse((126, 60, 386, 320), fill=ambar(80))
    icono.alpha_composite(resplandor.filter(ImageFilter.GaussianBlur(70)))

    ondas = Image.new("RGBA", (TAMANO, TAMANO), (0, 0, 0, 0))
    draw_ondas = ImageDraw.Draw(ondas)
    for radio, alpha in ((56, 150), (94, 95), (132, 55)):
        draw_ondas.arc((152 - radio, 196 - radio, 152 + radio, 196 + radio),
                       start=125, end=235, fill=ambar(alpha))
    icono.alpha_composite(ondas)
    icono.alpha_composite(ondas.transpose(Image.FLIP_LEFT_RIGHT))

    draw = ImageDraw.Draw(icono)
    draw.rounded_rectangle((216, 108, 296, 284), radius=40, fill=ambar(255))
    draw.arc((166, 164, 346, 344), start=0, end=180, fill=ambar(255), width=16)
    draw.line((256, 336, 256, 396), fill=ambar(255), width=16)
    draw.rounded_rectangle((196, 396, 316, 412), radius=8, fill=ambar(255))
    return icono


if __name__ == "__main__":
    icono = construir_icono()
    icono.save(DIRECTORIO / "icono_voz.png")
    icono.save(DIRECTORIO / "icono_voz.ico",
               sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("Icono creado:", DIRECTORIO / "icono_voz.png", "y", DIRECTORIO / "icono_voz.ico")