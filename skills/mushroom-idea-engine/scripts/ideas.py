#!/usr/bin/env python3
"""check | commit "Tiêu đề" | report"""
import csv, json, re, sys, unicodedata
from pathlib import Path
DATA = Path(__file__).resolve().parent.parent / "data"
CLAIM = re.compile(r"chữa|điều trị|trị bệnh|khỏi bệnh|đặc trị|thần dược|thay thuốc|ung thư|tiểu đường")

def norm(s): return unicodedata.normalize("NFC", s).lower()
def words(s): return set(re.findall(r"\w+", norm(s)))
def sim(a, b):
    a, b = words(a), words(b)
    return len(a & b) / len(a | b) if a | b else 0
def load(name, default):
    p = DATA / name
    return json.loads(p.read_text("utf-8")) if p.exists() else default

def check():
    sig = {s["id"]: s for s in load("signals.json", [])}
    seen = [l for l in (DATA / "history.txt").read_text("utf-8").splitlines() if l.strip()]
    ok = []
    for x in load("ideas.json", []):
        errs = []
        ev = [sig[i] for i in x.get("signal_ids", []) if i in sig]
        if not ev: errs.append("không có tín hiệu thật")
        if len(x["title"]) > 70: errs.append("tiêu đề quá 70 ký tự")
        if len(x.get("thumbnail", "").split()) > 5: errs.append("thumbnail quá 5 từ")
        if CLAIM.search(norm(" ".join([x["title"], x.get("hook", ""), x.get("thumbnail", "")]))): errs.append("có từ rủi ro về sức khoẻ")
        if any(sim(x["title"], t) >= 0.5 for t in seen): errs.append("trùng")
        if x.get("can_film", 0) < 3: errs.append("khó quay thật")
        if errs:
            print("LOẠI", x["title"], "|", "; ".join(errs)); continue
        demand = min(5, len(ev) + len({e["kind"] for e in ev}))
        x["score"] = demand * 2 + x["can_film"] + x.get("fresh", 3)
        ok.append(x); seen.append(x["title"])
    ok.sort(key=lambda x: -x["score"])
    plan, count = [], {}
    for x in ok:  # tối đa 3 ý mỗi nhóm trong một tuần
        if count.get(x.get("pillar"), 0) < 3 and len(plan) < 8:
            plan.append(x); count[x.get("pillar")] = count.get(x.get("pillar"), 0) + 1
    (DATA / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), "utf-8")
    for x in plan: print("GIỮ", x["score"], x["title"])

def commit(title):
    with open(DATA / "history.txt", "a", encoding="utf-8") as f: f.write(title + "\n")

def report():
    g = {}
    with open(DATA / "metrics.csv", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            g.setdefault(r["pillar"], []).append((float(r["ctr"]), float(r["avg_view_sec"])))
    for k, v in g.items():
        note = "" if len(v) >= 3 else " (chưa đủ để kết luận)"
        print(f"{k}: {len(v)} video, CTR {sum(a for a,_ in v)/len(v):.1f}%, xem TB {sum(b for _,b in v)/len(v):.0f}s{note}")

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    commit(sys.argv[2]) if cmd == "commit" else {"check": check, "report": report}[cmd]()
