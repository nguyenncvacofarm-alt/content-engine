#!/usr/bin/env python3
"""Tầng 2: LLM chấm kịch bản theo rubric (references/rubric.md).
Dùng: python llm_review.py <task_id>   (cần ANTHROPIC_API_KEY)
Kết quả JSON: {"pass": bool, "issues": [{"segment","rule","why","fix"}]}  — ghi vào storage/tasks/<id>/llm_review.json"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from engine import config, llm  # noqa: E402
from engine.state import Task  # noqa: E402


def main():
    task = Task(sys.argv[1], create=False)
    script, brief = task.read("script.json"), task.read("brief.json")
    if not script or not brief:
        print(json.dumps({"pass": None, "error": f"task '{sys.argv[1]}' chưa có script.json/brief.json"}, ensure_ascii=False))
        sys.exit(1)
    rubric = (Path(__file__).parent.parent / "references" / "rubric.md").read_text(encoding="utf-8")
    policies = "\n\n".join((ROOT / "policies" / f"{p}.md").read_text(encoding="utf-8")
                           for p in ("youtube", "tiktok", "facebook"))
    prompt = f"""{rubric}

CHÍNH SÁCH (ghi chú rút gọn):
{policies}

NGUỒN CỦA BRIEF:
{json.dumps(brief.get('sources', []), ensure_ascii=False)}

KỊCH BẢN:
{json.dumps(script, ensure_ascii=False)}"""
    res = llm.chat(prompt, cfg=config.load(), max_tokens=2000)
    if not res.ok:
        print(json.dumps({"pass": None, "error": res.error}, ensure_ascii=False))
        sys.exit(1)
    data = llm.extract_json(res.text)
    if not isinstance(data, dict) or "pass" not in data:
        print(json.dumps({"pass": None, "error": "LLM không trả JSON đúng schema", "raw": res.text[:500]}, ensure_ascii=False))
        sys.exit(1)
    task.write("llm_review.json", data)
    print(json.dumps(data, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
