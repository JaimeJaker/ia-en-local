"""Utilidades independientes del motor TTS: dispositivo, inferencia y errores."""
from __future__ import annotations

from typing import Any


def cuda_free_gib(torch_module: Any) -> tuple[float, float]:
    if not torch_module.cuda.is_available():
        return 0.0, 0.0
    try:
        free_bytes, total_bytes = torch_module.cuda.mem_get_info()
        return free_bytes / 1024**3, total_bytes / 1024**3
    except Exception:
        return 0.0, 0.0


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
    if preferred_device == "cpu" or not torch_module.cuda.is_available():
        return "cpu", "CPU seleccionado."
    free_gib, total_gib = cuda_free_gib(torch_module)
    if model_loaded_on_cuda:
        if free_gib >= gpu_keep_min_gib:
            return "cuda", f"GPU con {free_gib:.1f}/{total_gib:.1f} GiB libres."
        return "cpu", f"Solo quedan {free_gib:.1f} GiB libres en GPU."
    if free_gib >= gpu_load_min_gib:
        return "cuda", f"GPU con {free_gib:.1f}/{total_gib:.1f} GiB libres."
    return "cpu", f"Solo hay {free_gib:.1f}/{total_gib:.1f} GiB libres en GPU."
