"""Cấu hình: DEFAULTS < config.toml < biến môi trường."""
import copy
import os
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

DEFAULTS = {
    "llm": {"model": "claude-sonnet-5-5", "max_retries": 5},
    "tts": {"provider": "stub", "voice": "vi-VN-HoaiMyNeural", "rate": "+0%", "url": "",
            "vieneu_url": "http://127.0.0.1:8090", "vieneu_voice": ""},
    "materials": {"provider": "placeholder", "orientation": "portrait",
                  "min_side": 480, "max_clip_seconds": 4.0},
    "render": {"width": 1080, "height": 1920, "fps": 30, "font": "DejaVu Sans",
               "font_size": 62, "wrap_chars": 24, "margin_v": 260,
               "voice_volume": 1.0, "bgm_volume": 0.12, "bgm_fade_seconds": 3, "crf": 20},
    "flowbridge": {"clip_seconds": 8, "aspect": "9:16", "retries": 2, "enrich": False,
                   "style": "vertical 9:16, cinematic documentary look, macro and nature footage, soft natural light, slow gentle camera movement, consistent muted natural color grade",
                   "negative": "no people, no faces, no text, no captions, no logos, no dialogue or speech, no medical equipment"},
    "novelty": {"similarity_threshold": 0.45, "window": 40},
    "disclosure": {
        "ai_vi": "Nội dung có dùng AI hỗ trợ (giọng đọc/hình ảnh). Thông tin mang tính tham khảo, không thay thế tư vấn của bác sĩ.",
        "affiliate_vi": "Link trong mô tả có thể là link affiliate: mình có thể nhận hoa hồng nếu bạn mua qua link.",
    },
}


def _merge(a, b):
    for k, v in b.items():
        if isinstance(v, dict) and isinstance(a.get(k), dict):
            _merge(a[k], v)
        else:
            a[k] = v
    return a


def load(path=None):
    cfg = copy.deepcopy(DEFAULTS)
    p = Path(path) if path else ROOT / "config.toml"
    if p.exists():
        _merge(cfg, tomllib.loads(p.read_text(encoding="utf-8")))
    cfg["_root"] = str(ROOT)
    cfg["llm"]["api_key"] = os.environ.get("ANTHROPIC_API_KEY", "")
    cfg["materials"]["pexels_key"] = os.environ.get("PEXELS_API_KEY", "")
    cfg["tts"]["token"] = os.environ.get("TTS_TOKEN", "")
    return cfg
