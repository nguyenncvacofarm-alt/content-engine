#!/usr/bin/env python3
"""Tải lại các trang chính sách, so hash với lần trước. Thoát mã 2 nếu có thay đổi
-> n8n bắt mã thoát và báo cho bạn đọc lại + cập nhật policies/*.md và blocklist.
CHƯA kiểm thử trong môi trường dựng repo (không có mạng ra ngoài)."""
import hashlib
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

import yaml

HERE = Path(__file__).parent
SNAP = HERE / ".snapshots"
SNAP.mkdir(exist_ok=True)


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (policy-refresh)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        html = r.read().decode("utf-8", "ignore")
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text)).strip()


def main():
    changed = 0
    for i, s in enumerate(yaml.safe_load((HERE / "sources.yaml").read_text())):
        snap = SNAP / f"{s['platform']}-{i}.json"
        try:
            digest = hashlib.sha256(fetch(s["url"]).encode()).hexdigest()
        except Exception as e:  # noqa: BLE001
            print(f"LỖI {s['url']}: {e}")
            continue
        old = json.loads(snap.read_text())["sha256"] if snap.exists() else None
        if old and old != digest:
            print(f"ĐỔI: {s['platform']} {s['url']}")
            changed += 1
        elif not old:
            print(f"LẦN ĐẦU: {s['platform']} {s['url']}")
        snap.write_text(json.dumps({"url": s["url"], "sha256": digest,
                                    "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S")}))
    sys.exit(2 if changed else 0)


if __name__ == "__main__":
    main()
