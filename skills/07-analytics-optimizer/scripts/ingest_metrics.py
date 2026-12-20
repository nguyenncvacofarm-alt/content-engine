#!/usr/bin/env python3
"""Nhập số liệu xuất từ nền tảng (CSV) và gộp theo video/node.
CSV cột: id (trùng id trong sổ video), platform, views, avg_watch_pct, likes, comments, shares, link_clicks
Dùng: python ingest_metrics.py metrics.csv  -> ghi state/metrics.json, in tóm tắt tốt/xấu nhất."""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def main():
    ledger = {e["id"]: e for e in json.loads((ROOT / "state" / "published.json").read_text(encoding="utf-8") or "[]")} \
        if (ROOT / "state" / "published.json").exists() else {}
    rows = list(csv.DictReader(open(sys.argv[1], encoding="utf-8")))
    per = defaultdict(lambda: {"views": 0, "watch": [], "clicks": 0})
    for r in rows:
        d = per[r["id"]]
        d["views"] += int(r.get("views") or 0)
        d["clicks"] += int(r.get("link_clicks") or 0)
        if r.get("avg_watch_pct"):
            d["watch"].append(float(r["avg_watch_pct"]))
    out = []
    for vid, d in per.items():
        out.append({"id": vid, "node": ledger.get(vid, {}).get("node"), "views": d["views"],
                    "avg_watch_pct": round(sum(d["watch"]) / len(d["watch"]), 1) if d["watch"] else None,
                    "link_clicks": d["clicks"],
                    "click_rate": round(d["clicks"] / d["views"], 4) if d["views"] else None,
                    "in_ledger": vid in ledger})
    (ROOT / "state" / "metrics.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    ranked = sorted([o for o in out if o["avg_watch_pct"] is not None], key=lambda o: -o["avg_watch_pct"])
    print("TỐT NHẤT (giữ chân):", [(o["id"], o["avg_watch_pct"]) for o in ranked[:3]])
    print("YẾU NHẤT:", [(o["id"], o["avg_watch_pct"]) for o in ranked[-3:]])
    orphan = [o["id"] for o in out if not o["in_ledger"]]
    if orphan:
        print("CẢNH BÁO: id không có trong sổ video:", orphan)


if __name__ == "__main__":
    main()
