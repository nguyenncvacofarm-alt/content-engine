"""Prompt cảnh cho Flow/Veo theo TỪNG ĐOẠN lời. Flow chỉ cho hình (giọng là TTS), nên prompt luôn
yêu cầu không thoại/không chữ; thêm lớp lọc hình ảnh y tế để tránh 'nhân vật AI nói về sức khỏe'."""
from . import compliance, llm

ENRICH_PROMPT = """Với mỗi đoạn kịch bản, viết MỘT câu tiếng Anh (tối đa 30 từ) mô tả một cảnh quay liên tục để tạo video AI:
chủ thể tự nhiên/vật thể cụ thể, chuyển động máy chậm. Không có người, không chữ, không bác sĩ/bệnh viện/dụng cụ y tế.
Chỉ trả JSON dạng {{"seg01": "...", ...}}.

{segments}"""


def _enrich(script, base, brief, cfg):
    segs = "\n".join(f'{s["id"]} (gợi ý: {base[s["id"]]["hint"]}): {s["text"]}' for s in script["segments"])
    res = llm.chat(ENRICH_PROMPT.format(segments=segs), cfg=cfg, max_tokens=1500)
    if not res.ok:
        return {}
    data = llm.extract_json(res.text)
    return {k: str(v).strip() for k, v in data.items() if isinstance(v, str) and v.strip()} if isinstance(data, dict) else {}


def build_prompts(script, brief, cfg):
    fb = cfg["flowbridge"]
    subject = brief.get("subject") or "mushroom"
    rules = compliance.load_blocklist(compliance.POL / "visual-blocklist.txt")
    base = {}
    for s in script["segments"]:
        hint = (s.get("visual_hint") or "").strip() or f"{subject} closeup"
        adjusted = None
        blocked = [h for h in compliance.scan(hint, rules) if h["severity"] == "block"]
        if blocked:
            adjusted = {"from": hint, "reason": blocked[0]["reason"]}
            hint = f"{subject} closeup"
        flags = [h for h in compliance.scan(hint, rules) if h["severity"] == "review"]
        base[s["id"]] = {"hint": hint, "flags": flags, "adjusted": adjusted}
    enriched = _enrich(script, base, brief, cfg) if fb.get("enrich") else {}
    for sid, b in base.items():
        scene = enriched.get(sid) or b["hint"]
        if sid in enriched:
            hits = compliance.scan(scene, rules)
            if any(h["severity"] == "block" for h in hits):  # LLM đưa lại hình bị cấm -> quay về gợi ý đã lọc
                b["adjusted"] = b["adjusted"] or {"from": scene, "reason": "LLM mô tả hình ảnh bị cấm"}
                scene = b["hint"]
            else:
                b["flags"] += [h for h in hits if h["severity"] == "review"]
        b["prompt"] = f"{scene}. {fb['style']}. {fb['negative']}."
    return base
