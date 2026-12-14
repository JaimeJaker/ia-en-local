"""Wrapper compatible: delega la verificación en compartido/media.py."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from compartido.media import verificar_mp4


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("video")
    parser.add_argument("--ancho", type=int, default=1920)
    parser.add_argument("--alto", type=int, default=1080)
    parser.add_argument("--fps", type=float, default=30.0)
    parser.add_argument("--sin-audio", action="store_true")
    args = parser.parse_args()
    return verificar_mp4(args.video, args.ancho, args.alto, args.fps, args.sin_audio)


if __name__ == "__main__":
    raise SystemExit(main())
