"""Skill 08 — cổng tuân thủ tầng 1 (xác định được bằng code) + tầng 3 (chống lặp nội dung).
Tầng 2 (LLM rubric) và tầng 4 (người duyệt) nằm ở skills/08-compliance-gate/SKILL.md."""
import re

import yaml

from . import config, ledger, similarity
from .script import full_text

POL = config.ROOT / "policies"


def load_gates():
    return yaml.safe_load((POL / "gates.yaml").read_text(encoding="utf-8"))


def load_blocklist(path=None):
    rules = []
    for line in (path or POL / "claims-blocklist-vi.txt").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        rules.append((re.compile(parts[0], re.I), parts[1].strip(), parts[2].strip()))
    return rules


def scan(text, rules):
    hits = []
    for rx, sev, why in rules:
        m = rx.search(text)
        if m:
            hits.append({"severity": sev, "reason": why, "match": m.group(0)})
    return hits


def check_script(script, brief, cfg, entries=None):
    gates, rules = load_gates(), load_blocklist()
    entries = ledger.load() if entries is None else entries
    blocked, review = [], []

    if len(script["segments"]) < gates.get("min_segments", 1):
        blocked.append({"where": "script", "reason": f"ít hơn {gates['min_segments']} đoạn"})

    claim_ids = {c["id"] for c in script["claims"]}
    source_ids = {s["id"] for s in brief.get("sources", [])}
    for seg in script["segments"]:
        for h in scan(seg["text"], rules):
            (blocked if h["severity"] == "block" else review).append({"where": seg["id"], **h})
        for cid in seg["claim_ids"]:
            if cid not in claim_ids:
                blocked.append({"where": seg["id"], "reason": f"claim_id '{cid}' không tồn tại"})

    if gates.get("require_sources_for_health_claims"):
        for c in script["claims"]:
            if c.get("health") and c.get("source_id") not in source_ids:
                blocked.append({"where": c["id"], "reason": "khẳng định sức khỏe không có nguồn hợp lệ"})
        if brief.get("health") and not any(c.get("health") for c in script["claims"]):
            blocked.append({"where": "script", "reason": "video sức khỏe nhưng không khai báo khẳng định nào kèm nguồn"})

    used = {c.get("source_id") for c in script["claims"]}
    urls = [s["url"] for s in brief.get("sources", []) if s["id"] in used]
    nov = similarity.novelty(full_text(script), urls, entries,
                             cfg["novelty"]["similarity_threshold"], cfg["novelty"]["window"],
                             brief.get("update_of"))
    if not nov["pass"]:
        blocked.extend({"where": "novelty", "reason": r} for r in nov["reasons"])

    needs_human = bool(review) or (brief.get("health") and gates.get("review_required_when_health"))
    return {"pass": not blocked, "blocked": blocked, "review": review,
            "novelty": nov, "needs_human_review": bool(needs_human)}


def check_metadata(meta, brief, cfg):
    gates = load_gates()
    problems = []
    if gates.get("require_ai_label") and not meta.get("ai_label"):
        problems.append("thiếu cờ ai_label (gắn nhãn nội dung AI khi đăng)")
    if brief.get("affiliate") and gates.get("require_affiliate_disclosure"):
        if cfg["disclosure"]["affiliate_vi"] not in meta.get("description", ""):
            problems.append("thiếu dòng tiết lộ affiliate trong mô tả")
    if cfg["disclosure"]["ai_vi"] not in meta.get("description", ""):
        problems.append("thiếu dòng tiết lộ AI trong mô tả")
    return {"pass": not problems, "problems": problems}
