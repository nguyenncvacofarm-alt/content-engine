"""Planner lấy ứng viên từ ĐỒ THỊ KIẾN THỨC + HÀNG ĐỢI INSIGHT. Không có ma trận ghép trục.
Insight (thường nhập từ viral log bằng `cli.py import-sheet`) chỉ thành ứng viên SẴN SÀNG khi đã có đủ:
  asked_by (bằng chứng nhu cầu) + question (câu hỏi người xem cụ thể) + sources (nguồn kiểm chứng).
Thiếu gì thì nằm ở `insights_incomplete` kèm danh sách thiếu — đó là việc phải làm TRƯỚC khi ra brief."""
from . import config, ledger
from .util import read_json

NODES = config.ROOT / "state" / "knowledge_nodes.json"      # [{id,title,requires:[ids]}]
INSIGHTS = config.ROOT / "state" / "insights.json"


def covered_nodes(entries):
    return {e.get("node") for e in entries if e.get("node")}


def candidates(nodes=None, insights=None, entries=None, market=None):
    nodes = read_json(NODES, []) if nodes is None else nodes
    insights = read_json(INSIGHTS, []) if insights is None else insights
    entries = ledger.load() if entries is None else entries
    done = covered_nodes(entries)
    used_insights = {e.get("insight") for e in entries}
    ready = [n for n in nodes
             if n["id"] not in done and all(r in done for r in n.get("requires", []))]
    ready_i, incomplete = [], []
    for i in insights:
        if i["id"] in used_insights or (market and i.get("market") and i["market"] != market.upper()):
            continue
        missing = [k for k in ("asked_by", "question", "sources") if not i.get(k)]
        if not i.get("asked_by"):
            continue  # không có bằng chứng nhu cầu thì không phải insight
        (incomplete if missing else ready_i).append({**i, "missing": missing} if missing else i)
    return {"ready_nodes": ready, "insights": ready_i,
            "insights_incomplete": [{"id": i["id"], "niche": i.get("niche"), "market": i.get("market"),
                                     "signal": i.get("signal_summary", ""), "missing": i["missing"]} for i in incomplete],
            "blocked_nodes": [n["id"] for n in nodes if n["id"] not in done and n not in ready]}
