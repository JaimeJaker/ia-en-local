"""Utilidades independientes del motor TTS: dispositivo, inferencia y errores."""
from __future__ import annotations

from typing import Any


def cuda_free_gib(torch_module: Any) -> tuple[float, float]:
    if not torch_module.cuda.is_available():
        return 0.0, 0.0
    free_bytes, total_bytes = torch_module.cuda.mem_get_info()
    return free_bytes / 1024**3, total_bytes / 1024**3


def is_cuda_oom(exc: BaseException) -> bool:
    if exc.__class__.__name__ == "OutOfMemoryError":
        return True
    message = str(exc).lower()
    return "cuda out of memory" in message or "cuda error: out of memory" in message


def select_target_device(
    torch_module: Any,
    preferred_device: str | None,
    gpu_load_min_gib: float,
    gpu_keep_min_gib: float,
    model_loaded_on_cuda: bool,
) -> tuple[str, str]:
    if preferred_device == "cpu":
        return "cpu", "CPU seleccionado."
    if not torch_module.cuda.is_available():
        return "cpu", "CUDA no está disponible; usaré CPU."
    try:
        free_gib, total_gib = cuda_free_gib(torch_module)
    except Exception as exc:
        return "cpu", f"No pude consultar la VRAM ({exc}); usaré CPU."
    if model_loaded_on_cuda:
        if free_gib >= gpu_keep_min_gib:
            return "cuda", f"GPU con {free_gib:.1f}/{total_gib:.1f} GiB libres."
        return "cpu", (
            f"Quedan {free_gib:.1f} GiB libres en GPU, insuficientes para inferencia segura; "
            "liberaré el modelo de VRAM y usaré CPU."
        )
    if free_gib >= gpu_load_min_gib:
        try:
            gpu_name = torch_module.cuda.get_device_name(0)
        except Exception:
            gpu_name = "GPU CUDA"
        return "cuda", f"{gpu_name}: {free_gib:.1f}/{total_gib:.1f} GiB libres."
    return "cpu", (
        f"Solo hay {free_gib:.1f}/{total_gib:.1f} GiB libres en GPU "
        f"(mínimo configurado: {gpu_load_min_gib:.1f} GiB); usaré CPU."
    )
