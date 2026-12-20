"""Một cổng gọi LLM duy nhất (học từ Turbo: một hàm chat + retry),
nhưng trả kết quả có cấu trúc thay vì chuỗi "Error: ..."."""
import json
import re
import time
from dataclasses import dataclass

from . import config


@dataclass
class LLMResult:
    ok: bool
    text: str = ""
    error: str = ""


def chat(prompt, system="", cfg=None, max_tokens=2500):
    cfg = cfg or config.load()
    key = cfg["llm"].get("api_key")
    if not key:
        return LLMResult(False, error="thiếu ANTHROPIC_API_KEY")
    try:
        import anthropic
    except ImportError:
        return LLMResult(False, error="chưa cài thư viện: pip install anthropic")
    client = anthropic.Anthropic(api_key=key)
    last = ""
    for i in range(int(cfg["llm"].get("max_retries", 5))):
        try:
            kwargs = {"model": cfg["llm"]["model"], "max_tokens": max_tokens,
                      "messages": [{"role": "user", "content": prompt}]}
            if system:
                kwargs["system"] = system
            msg = client.messages.create(**kwargs)
            text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
            if text.strip():
                return LLMResult(True, text)
            last = "phản hồi rỗng"
        except Exception as e:  # noqa: BLE001
            last = str(e)
        time.sleep(min(2 ** i, 20))
    return LLMResult(False, error=last)


def extract_json(text):
    """Gỡ JSON từ phản hồi lẫn chữ/markdown (học từ generate_terms của Turbo)."""
    text = text.strip()
    for candidate in (text,):
        try:
            return json.loads(candidate)
        except Exception:  # noqa: BLE001
            pass
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        try:
            return json.loads(fence.group(1))
        except Exception:  # noqa: BLE001
            pass
    for open_c, close_c in (("{", "}"), ("[", "]")):
        s, e = text.find(open_c), text.rfind(close_c)
        if s != -1 and e > s:
            try:
                return json.loads(text[s:e + 1])
            except Exception:  # noqa: BLE001
                continue
    return None
