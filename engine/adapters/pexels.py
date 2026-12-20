"""Pexels video search. CHƯA kiểm thử ở đây (không có mạng ra ngoài); API theo tài liệu Pexels
(GET /videos/search, header Authorization). Chọn file gần 1080 chiều rộng, bỏ video < min_side."""
from pathlib import Path

from ..util import StageError

API = "https://api.pexels.com/videos/search"


class Pexels:
    def __init__(self, cfg, cache_dir):
        self.key = cfg.get("pexels_key")
        if not self.key:
            raise StageError("thiếu PEXELS_API_KEY")
        self.orientation = cfg.get("orientation", "portrait")
        self.min_side = cfg.get("min_side", 480)
        self.cache = Path(cache_dir)
        self.cache.mkdir(parents=True, exist_ok=True)

    def search(self, term, used_ids, per_page=15):
        import requests
        r = requests.get(API, headers={"Authorization": self.key}, timeout=30,
                         params={"query": term, "orientation": self.orientation, "per_page": per_page})
        if r.status_code != 200:
            raise StageError(f"Pexels lỗi {r.status_code}: {r.text[:200]}")
        for v in r.json().get("videos", []):
            if v["id"] in used_ids:
                continue
            files = [f for f in v.get("video_files", [])
                     if f.get("file_type") == "video/mp4" and min(f.get("width", 0), f.get("height", 0)) >= self.min_side]
            if not files:
                continue
            best = min(files, key=lambda f: abs((f.get("width") or 0) - 1080))
            return v["id"], best["link"]
        return None, None

    def download(self, vid, url):
        import requests
        dest = self.cache / f"{vid}.mp4"
        if dest.exists():
            return dest
        r = requests.get(url, timeout=120)
        if r.status_code != 200:
            raise StageError(f"tải Pexels {vid} lỗi {r.status_code}")
        dest.write_bytes(r.content)
        return dest
