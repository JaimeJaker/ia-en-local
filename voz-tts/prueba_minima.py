"""Prueba local de Chatterbox Multilingual con el ajuste español LatAm."""
from __future__ import annotations

import os
from pathlib import Path

from voz_config import load_config

# Mantener las cachés de este proyecto en C: y evitar que el cargador consulte la red.
CONFIG = load_config()
CACHE_DIR = Path(CONFIG["cache_dir"])
os.environ["HF_HOME"] = str(CACHE_DIR)
os.environ["TORCH_HOME"] = str(CACHE_DIR)
os.environ["PIP_CACHE_DIR"] = str(CACHE_DIR)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

import torch
import torchaudio as ta
from safetensors.torch import load_file as load_safetensors

from chatterbox.mtl_tts import ChatterboxMultilingualTTS, Conditionals
from chatterbox.models.s3gen import S3Gen
from chatterbox.models.t3 import T3
from chatterbox.models.t3.modules.t3_config import T3Config
from chatterbox.models.tokenizers import MTLTokenizer
from chatterbox.models.voice_encoder import VoiceEncoder

MODEL_DIR = Path(CONFIG["model_dir"])
OUTPUT_DIR = Path(CONFIG["project_dir"]) / "salidas"
OUTPUT_PATH = OUTPUT_DIR / "prueba_latam_cpu.wav"

T3_FILENAME = "t3_es_mx_latam.safetensors"
S3GEN_FILENAME = "s3gen_v3.pt"
TOKENIZER_FILENAME = "grapheme_mtl_merged_expanded_v1.json"
T3_TEXT_VOCAB_SIZE = 2454  # Tamaño indicado por la tarjeta del checkpoint LatAm.


def load_latam_model_cpu() -> ChatterboxMultilingualTTS:
    """Carga los archivos LatAm y los componentes base ya guardados localmente.

    La secuencia sigue el cargador del código de la Space LatAm. No se usa el
    from_local genérico del paquete, que fija los nombres de los pesos V2.
    """
    device = "cpu"

    ve = VoiceEncoder()
    ve.load_state_dict(
        torch.load(MODEL_DIR / "ve.pt", map_location="cpu", weights_only=True)
    )
    ve.to(device).eval()

    # La Space usa T3ConfigMultilingual y fuerza vocabulario 2454. La clase
    # instalada expone T3Config.multilingual(), que se comprobó que da ese tamaño.
    t3_config = T3Config.multilingual()
    t3_config.text_tokens_dict_size = T3_TEXT_VOCAB_SIZE
    t3 = T3(t3_config)
    t3_state = load_safetensors(MODEL_DIR / T3_FILENAME, device="cpu")
    if "model" in t3_state:
        t3_state = t3_state["model"][0]
    t3.load_state_dict(t3_state)
    t3.to(device).eval()

    s3gen = S3Gen()
    s3gen_state = torch.load(
        MODEL_DIR / S3GEN_FILENAME, map_location="cpu", weights_only=True
    )
    # La Space carga el checkpoint S3Gen v3 con strict=False.
    s3gen.load_state_dict(s3gen_state, strict=False)
    s3gen.to(device).eval()

    tokenizer = MTLTokenizer(str(MODEL_DIR / TOKENIZER_FILENAME))
    conds = Conditionals.load(MODEL_DIR / "conds.pt", map_location="cpu").to(device)

    return ChatterboxMultilingualTTS(
        t3=t3,
        s3gen=s3gen,
        ve=ve,
        tokenizer=tokenizer,
        device=device,
        conds=conds,
    )


def main() -> None:
    required_files = (
        MODEL_DIR / "ve.pt",
        MODEL_DIR / T3_FILENAME,
        MODEL_DIR / S3GEN_FILENAME,
        MODEL_DIR / TOKENIZER_FILENAME,
        MODEL_DIR / "conds.pt",
    )
    missing = [str(path) for path in required_files if not path.is_file()]
    if missing:
        raise FileNotFoundError("Faltan archivos del modelo: " + ", ".join(missing))

    if torch.cuda.is_available():
        print("GPU disponible, pero esta prueba se ejecuta expresamente en CPU.")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    model = load_latam_model_cpu()
    text = "¡Hola! Esta es una prueba local de voz en español latinoamericano."
    wav = model.generate(text, language_id="es")
    ta.save(str(OUTPUT_PATH), wav.cpu(), model.sr)
    print(f"Audio generado en CPU: {OUTPUT_PATH}")
    print(f"Frecuencia de muestreo: {model.sr} Hz")


if __name__ == "__main__":
    main()
