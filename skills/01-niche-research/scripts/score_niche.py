#!/usr/bin/env python3
"""Chấm điểm ngách từ các đánh giá 1-5 (kèm bằng chứng) do Claude điền sau khi nghiên cứu.
Dùng:  python score_niche.py niches.json   ->  in bảng xếp hạng + ghi state/niches.json (nếu --save)
Mỗi niche: {"name":..., "sensitive": true|false, "ratings": {tiêu_chí: {"score":1-5, "evidence":"...", "url":"..."}}}
Cổng cứng: niche "sensitive" (sức khỏe/tài chính/pháp lý) mà evidence_available < 3 -> BLOCKED, không được xếp hạng như ngách làm được.
Tiêu chí "càng cao càng tốt": demand, affiliate_fit, stack_fit, evidence_available
Tiêu chí "càng cao càng xấu" (được đảo điểm): competition, policy_risk"""
import json
import sys
from pathlib import Path

WEIGHTS = {"demand": 0.25, "affiliate_fit": 0.20, "stack_fit": 0.15, "evidence_available": 0.15,
           "competition": 0.10, "policy_risk": 0.15}
INVERT = {"competition", "policy_risk"}
MIN_EVIDENCE_SENSITIVE = 3


def score(niche):
    missing = [k for k in WEIGHTS if k not in niche["ratings"]]
    if missing:
        raise SystemExit(f"{niche['name']}: thiếu tiêu chí {missing}")
    total = 0.0
    for k, w in WEIGHTS.items():
        r = niche["ratings"][k]
        if not r.get("evidence"):
            raise SystemExit(f"{niche['name']}/{k}: thiếu bằng chứng — không chấm điểm cảm tính")
        v = 6 - r["score"] if k in INVERT else r["score"]
        total += w * v
    return round(total / 5 * 100, 1)


def main():
    niches = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    ranked = []
    for n in niches:
        blocked = bool(n.get("sensitive")) and n["ratings"].get("evidence_available", {}).get("score", 0) < MIN_EVIDENCE_SENSITIVE
        ranked.append({"name": n["name"], "score": score(n), "sensitive": bool(n.get("sensitive")),
                       "blocked_evidence": blocked, "ratings": n["ratings"]})
    ranked.sort(key=lambda x: (x["blocked_evidence"], -x["score"]))  # bị chặn luôn xuống cuối
    for r in ranked:
        tag = "  [BLOCKED: thiếu bằng chứng cho ngách nhạy cảm]" if r["blocked_evidence"] else ""
        print(f"{r['score']:5.1f}  {r['name']}{tag}")
    if "--save" in sys.argv:
        out = Path(__file__).resolve().parents[3] / "state" / "niche_ranking.json"
        out.write_text(json.dumps(ranked, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"đã ghi {out}")


if __name__ == "__main__":
    main()
