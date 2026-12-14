"""Optional local llama-server native-video probe; requires an already loaded local model."""
from __future__ import annotations

import argparse
import base64
import json
import time
import urllib.error
import urllib.request
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("video", type=Path)
    parser.add_argument("--base-url", default="http://127.0.0.1:8080/v1")
    parser.add_argument("--model", default="qwen4")
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args()
    data = args.video.read_bytes()
    uri = "data:video/mp4;base64," + base64.b64encode(data).decode("ascii")
    base = {
        "model": args.model,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": "Describe the temporal order of the visible colors from the beginning to the end. Be brief."},
        ]}],
        "max_tokens": 96,
        "temperature": 0.1,
        "chat_template_kwargs": {"reasoning_effort": "off", "enable_thinking": False},
    }
    variants = [
        ("video_url data URI", {"type": "video_url", "video_url": {"url": uri}}),
        ("input_video base64", {"type": "input_video", "input_video": {"data": base64.b64encode(data).decode("ascii")}}),
    ]
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    errors = []
    for variant, media in variants:
        payload = json.loads(json.dumps(base))
        payload["messages"][0]["content"].append(media)
        req = urllib.request.Request(args.base_url.rstrip("/") + "/chat/completions",
                                     data=json.dumps(payload).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        started = time.perf_counter()
        try:
            with opener.open(req, timeout=args.timeout) as response:
                body = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            errors.append({"input_type": variant, "status": error.code, "error": error.read().decode("utf-8", errors="replace")[:2000]})
            continue
        except Exception as error:
            errors.append({"input_type": variant, "error": str(error)})
            continue
        choice = body.get("choices", [{}])[0]
        print(json.dumps({"ok": True, "input_type": variant, "video_bytes": len(data),
                          "elapsed_seconds": round(time.perf_counter() - started, 3),
                          "answer": choice.get("message", {}).get("content", ""), "usage": body.get("usage")},
                         ensure_ascii=False, indent=2))
        return 0
    print(json.dumps({"ok": False, "video_bytes": len(data), "errors": errors}, ensure_ascii=False, indent=2))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
