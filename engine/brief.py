"""Brief = hợp đồng giữa planner (skill 02) và các stage phía sau.
Planner không được giao brief thiếu lý do tồn tại."""

REQUIRED_TEXT = ["id", "question", "demand_evidence", "audience", "differs_from", "language"]


def validate(b):
    problems = []
    for k in REQUIRED_TEXT:
        if not str(b.get(k, "")).strip():
            problems.append(f"thiếu trường '{k}'")
    if not b.get("thesis") or not isinstance(b["thesis"], list):
        problems.append("'thesis' phải là danh sách luận điểm (>=1)")
    if not b.get("platforms"):
        problems.append("thiếu 'platforms'")
    sources = b.get("sources") or []
    if b.get("health") and not sources:
        problems.append("video sức khỏe phải có ít nhất 1 nguồn trong 'sources'")
    for s in sources:
        for k in ("id", "title", "url"):
            if not str(s.get(k, "")).strip():
                problems.append(f"nguồn thiếu '{k}': {s}")
    ids = [s.get("id") for s in sources]
    if len(ids) != len(set(ids)):
        problems.append("id nguồn bị trùng")
    return problems
