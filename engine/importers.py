"""Nhập bảng Google Sheets (xuất CSV) từ workflow n8n nghiên cứu ngách vào state/.

Tên cột lấy từ chính workflow "US Niche Research":
  niche_store : key, niche, status, keywords, keywords_us, business, audience, audience_us
  viral log   : platform, author, url, whatItIs, whyViral, angle, steps, scannedAt, velocity, market, views, likes, comments, ageDays, key, niche
  scorecard   : scannedAt, market, bucket, queries, videosAnalyzed, smallBreakouts, breakoutChannels, uniqueChannels,
                topChannelShare, medianOutlier, score, gate1_breakout, gate2_supply, gate0_policy, examples, gate3_repeatable, gate4_rpm_note, decision

CỐ Ý KHÔNG NHẬP cột `angle` và `steps` của viral log: đó là "góc nên bắt chước video viral". Video viral chỉ là TÍN HIỆU CHỦ ĐỀ
(có người đang quan tâm); nội dung của ta phải đến từ nguồn kiểm chứng + giá trị riêng, nếu không dễ bị coi là nội dung không gốc
và với sức khỏe dễ kéo theo claim không có nguồn."""
import csv
import hashlib

from . import config
from .util import read_json, write_json

STATE = config.ROOT / "state"
KINDS = [("scorecard", {"gate1_breakout", "gate2_supply", "bucket"}),
         ("viral", {"url", "platform", "market"}),
         ("niches", {"key", "niche", "status"})]


def detect(columns):
    cols = {c.strip() for c in columns}
    for kind, need in KINDS:
        if need <= cols:
            return kind
    return None


def load_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        return [{(k or "").strip(): (v or "").strip() for k, v in row.items()} for row in rd], rd.fieldnames or []


def num(x):
    s = str(x or "").replace(",", "").strip()
    if not s:
        return None
    try:
        f = float(s)
        return int(f) if f.is_integer() else f
    except ValueError:
        return None


def _split(s):
    return [p.strip() for p in str(s or "").split(",") if p.strip()]


def import_niches(rows):
    out = []
    for r in rows:
        if not r.get("key"):
            continue
        out.append({"key": r["key"], "niche": r.get("niche", ""), "status": (r.get("status") or "candidate").lower(),
                    "active": (r.get("status") or "").lower() == "active",
                    "keywords_vi": _split(r.get("keywords")), "keywords_us": _split(r.get("keywords_us")),
                    "business": r.get("business", ""), "audience_vi": r.get("audience", ""),
                    "audience_us": r.get("audience_us", "")})
    return out


def import_scorecard(rows):
    latest = {}
    for r in rows:
        k = (r.get("market", ""), r.get("bucket", ""))
        if k[1] and (k not in latest or r.get("scannedAt", "") >= latest[k].get("scannedAt", "")):
            latest[k] = r
    out = []
    for r in latest.values():
        out.append({"scanned_at": r.get("scannedAt"), "market": r.get("market"), "bucket": r.get("bucket"),
                    "queries": r.get("queries"), "videos_analyzed": num(r.get("videosAnalyzed")),
                    "small_breakouts": num(r.get("smallBreakouts")), "breakout_channels": num(r.get("breakoutChannels")),
                    "unique_channels": num(r.get("uniqueChannels")), "top_channel_share": num(r.get("topChannelShare")),
                    "median_outlier": num(r.get("medianOutlier")), "score": num(r.get("score")),
                    "gate1_breakout": r.get("gate1_breakout"), "gate2_supply": r.get("gate2_supply"),
                    "gate0_policy": r.get("gate0_policy"), "gate3_repeatable": r.get("gate3_repeatable"),
                    "gate4_rpm_note": r.get("gate4_rpm_note"), "decision": r.get("decision"),
                    "passes_auto_gates": r.get("gate1_breakout") == "PASS" and r.get("gate2_supply") == "PASS",
                    "policy_flag": (r.get("gate0_policy") or "OK") != "OK"})
    return sorted(out, key=lambda x: -(x["score"] or 0))


def clean_url(u):
    return str(u or "").split("?")[0].strip()


def import_viral(rows, existing):
    """Mỗi URL = một insight ở trạng thái needs_sources. Nhập lại chỉ cập nhật số liệu, giữ nguyên phần đã bổ sung."""
    by_id = {e["id"]: e for e in existing}
    new = upd = skipped = 0
    for r in rows:
        url = clean_url(r.get("url"))
        if not url:
            skipped += 1
            continue
        iid = "v-" + hashlib.sha1(url.encode()).hexdigest()[:10]
        views, age, vel = num(r.get("views")), num(r.get("ageDays")), num(r.get("velocity"))
        estimated = False
        if vel is None and views is not None and age is not None:
            vel, estimated = round(views / max(age, 1), 1), True  # workflow chưa ghi velocity -> ước lượng lượt xem/ngày
        signal = {"type": "viral_signal", "url": url, "platform": r.get("platform"),
                  "views": views, "likes": num(r.get("likes")), "comments": num(r.get("comments")),
                  "age_days": age, "velocity_per_day": vel, "velocity_estimated": estimated,
                  "scanned_at": r.get("scannedAt") or None}
        if iid in by_id:
            by_id[iid]["asked_by"] = [signal]
            upd += 1
        else:
            by_id[iid] = {"id": iid, "market": (r.get("market") or "").upper(), "niche_key": r.get("key"),
                          "niche": r.get("niche"), "author": r.get("author"),
                          "signal_summary": r.get("whatItIs", ""), "why_viral": r.get("whyViral", ""),
                          "asked_by": [signal], "question": "", "sources": [], "node": None, "status": "needs_sources"}
            new += 1
    return list(by_id.values()), {"new": new, "updated": upd, "skipped": skipped}


def _cell(v):
    import datetime
    if v is None:
        return ""
    if isinstance(v, (datetime.datetime, datetime.date)):
        return v.isoformat()
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def load_xlsx(path):
    """Trả về [(tên_tab, rows, cột)] cho mọi tab; bỏ cột không có tiêu đề và dòng trống."""
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    out = []
    for ws in wb.worksheets:
        it = ws.iter_rows(values_only=True)
        header = next(it, None)
        cols = [str(h).strip() if h not in (None, "") else None for h in (header or [])]
        rows = []
        for r in it:
            if any(c not in (None, "") for c in r):
                rows.append({cols[i]: _cell(r[i]) for i in range(min(len(cols), len(r))) if cols[i]})
        out.append((ws.title, rows, [c for c in cols if c]))
    return out


def _import_rows(rows, kind):
    if kind == "niches":
        data = import_niches(rows)
        write_json(STATE / "niches.json", data)
        return {"kind": kind, "rows": len(data), "active": sum(1 for n in data if n["active"]), "file": "state/niches.json"}
    if kind == "scorecard":
        data = import_scorecard(rows)
        write_json(STATE / "market_scorecard.json", data)
        return {"kind": kind, "buckets": len(data), "pass_auto_gates": sum(1 for d in data if d["passes_auto_gates"]),
                "file": "state/market_scorecard.json"}
    data, stats = import_viral(rows, read_json(STATE / "insights.json", []))
    write_json(STATE / "insights.json", data)
    return {"kind": kind, **stats, "total_insights": len(data), "file": "state/insights.json",
            "dropped_columns": ["angle", "steps"]}


def import_rows(rows, kind=None):
    """Nhập trực tiếp danh sách dòng (JSON) — dùng cho n8n đọc Google Sheets rồi gửi thẳng, khỏi xuất CSV."""
    clean = [{str(k).strip(): _cell(v) for k, v in r.items() if k} for r in rows if isinstance(r, dict)]
    clean = [r for r in clean if any(v for v in r.values())]
    if not clean:
        raise ValueError("không có dòng dữ liệu")
    cols = set().union(*[r.keys() for r in clean])
    k = kind or detect(cols)
    if not k:
        raise ValueError(f"không nhận ra loại bảng từ các cột: {sorted(cols)}")
    return _import_rows(clean, k)


def run_import(path, kind=None):
    if str(path).lower().endswith((".xlsx", ".xlsm")):
        results = []
        for title, rows, cols in load_xlsx(path):
            if not rows:
                results.append({"tab": title, "skipped": "tab trống"})
                continue
            k = kind or detect(cols)
            if not k:
                results.append({"tab": title, "skipped": "không nhận ra loại bảng", "columns": cols})
                continue
            results.append({"tab": title, **_import_rows(rows, k)})
        return {"workbook": str(path), "tabs": results}
    rows, cols = load_csv(path)
    kind = kind or detect(cols)
    if not kind:
        raise ValueError(f"không nhận ra loại bảng từ các cột: {cols}")
    return _import_rows(rows, kind)
