"""Estimates for a prepared Code request, before Strata renders and tokenizes it."""

import base64
import json
import math

DEFAULT_WINDOW = 32768
MAX_REPLY = 16384
SUMMARY_AT = 256_000


def text_tokens(text):
    return math.ceil(len(text.encode("utf-8")) / 3.2)


def json_tokens(value):
    return text_tokens(json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def image_tokens(url):
    """Use bounded header reads for common formats; use a conservative estimate otherwise."""
    if not isinstance(url, str) or not url.startswith("data:image/"):
        return 4096
    try:
        data = base64.b64decode(url.partition(",")[2][:4096])
    except ValueError:
        return 4096
    width = height = 0
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
        width, height = (int.from_bytes(data[i:i + 4], "big") for i in (16, 20))
    elif data.startswith((b"GIF87a", b"GIF89a")) and len(data) >= 10:
        width, height = (int.from_bytes(data[i:i + 2], "little") for i in (6, 8))
    elif data.startswith(b"\xff\xd8"):
        i = 2
        while i + 9 <= len(data) and data[i] == 255:
            marker = data[i + 1]
            size = int.from_bytes(data[i + 2:i + 4], "big")
            if marker == 255:
                i += 1
                continue
            if marker in (192, 193, 194, 195, 197, 198, 199, 201, 202, 203, 205, 206, 207):
                height, width = (int.from_bytes(data[j:j + 2], "big") for j in (i + 5, i + 7))
                break
            if size < 2 or marker == 218:
                break
            i += size + 2
    elif data[:4] == b"RIFF" and data[8:16] == b"WEBPVP8X" and len(data) >= 30:
        width, height = (1 + int.from_bytes(data[i:i + 3], "little") for i in (24, 27))
    if not width or not height:
        return 4096
    # Render size and vision preprocessing vary by backend. Treat this as planning headroom.
    return max(128, math.ceil(width / 28) * math.ceil(height / 28) + 32)


def estimate(messages, tools, context_window, *, max_reply=MAX_REPLY):
    known = type(context_window) is int and context_window > 0
    window = context_window if known else DEFAULT_WINDOW
    system = history = visual = 0
    for message in messages:
        content = message.get("content")
        framing = 10 + json_tokens({k: v for k, v in message.items() if k != "content"})
        if isinstance(content, str):
            framing += text_tokens(content)
        elif isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and part.get("type") == "image_url":
                    visual += image_tokens((part.get("image_url") or {}).get("url"))
                else:
                    framing += json_tokens(part)
        if message.get("role") == "system":
            system += framing
        else:
            history += framing
    tool_tokens = json_tokens(tools) if tools else 0
    estimated_input = system + history + visual + tool_tokens + 16
    reserve = min(max_reply, max(1, window // 4))
    input_limit = window - reserve
    return {"input": estimated_input, "system": system, "tools": tool_tokens, "history": history,
            "images": visual, "framing": 16, "window": window, "window_reported": known,
            "reply_reserve": reserve, "remaining": max(0, input_limit - estimated_input),
            "input_limit": input_limit, "summary_at": min(SUMMARY_AT, window * 7 // 10, input_limit),
            "over_limit": estimated_input > input_limit}
