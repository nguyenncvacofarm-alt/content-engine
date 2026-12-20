#!/usr/bin/env python3
"""content-engine CLI.  Ví dụ:
  python cli.py demo                         # chạy thử toàn bộ bằng TTS giả + hình giả
  python cli.py run brief.json --task-id t1  # chạy thật theo config.toml
  python cli.py run brief.json --stop-at script
  python cli.py plan [--market VN|US]        # ứng viên từ đồ thị kiến thức + insight
  python cli.py import-sheet viral.csv       # nhập niche_store / viral log / scorecard từ workflow n8n
  python cli.py approve t1                   # ghi vào sổ video đã đăng (chống lặp)
"""
import argparse
import json
import sys
import time
from pathlib import Path

from engine import brief as briefmod, config, pipeline, planner
from engine.state import Task
from engine.util import StageError, read_json

DEMO_BRIEF = {
    "id": "demo-cordyceps-adenosine",
    "node": "demo/cordyceps-compounds",
    "question": "Đông trùng hạ thảo có hoạt chất gì và bằng chứng nghiên cứu nói gì?",
    "demand_evidence": "DEMO: ví dụ câu hỏi lặp lại trong bình luận",
    "audience": "người trưởng thành tò mò về thực phẩm bổ sung, chưa có kiến thức y khoa",
    "thesis": ["Cordycepin là hoạt chất được nghiên cứu nhiều", "Phần lớn bằng chứng còn ở mức tiền lâm sàng"],
    "differs_from": "DEMO: video đầu tiên của kênh",
    "language": "vi", "subject": "cordyceps mushroom", "target_seconds": 30,
    "platforms": ["tiktok", "youtube", "facebook"], "health": True, "affiliate": False,
    "tags": ["dongtrunghathao", "khoahoc"],
    "sources": [{"id": "s1", "title": "DEMO: bài tổng quan về cordycepin", "url": "https://example.org/demo-review", "year": 2023,
                 "summary": "Tổng quan các nghiên cứu về cordycepin, phần lớn trên tế bào và động vật."}],
    "script": {
        "title": "Đông trùng hạ thảo: nghiên cứu nói gì?",
        "segments": [
            {"text": "Đông trùng hạ thảo có thật sự tốt như quảng cáo không? Hãy xem bằng chứng.", "claim_ids": [], "visual_hint": "mushroom forest"},
            {"text": "Hoạt chất được nghiên cứu nhiều nhất là cordycepin, có trong nấm Cordyceps militaris.", "claim_ids": ["c1"], "visual_hint": "mushroom closeup"},
            {"text": "Tuy nhiên, phần lớn kết quả mới dừng ở thí nghiệm trên tế bào và động vật.", "claim_ids": ["c2"], "visual_hint": "laboratory microscope"},
            {"text": "Vì vậy hãy xem đây là thông tin tham khảo và hỏi bác sĩ nếu bạn đang điều trị bệnh.", "claim_ids": [], "visual_hint": "doctor consultation"}],
        "claims": [
            {"id": "c1", "text": "Cordycepin là hoạt chất được nghiên cứu nhiều trong Cordyceps militaris", "source_id": "s1", "evidence_level": "review", "health": True},
            {"id": "c2", "text": "Phần lớn bằng chứng là tiền lâm sàng", "source_id": "s1", "evidence_level": "review", "health": True}]},
}


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("brief")
    r.add_argument("--task-id")
    r.add_argument("--stop-at", choices=pipeline.STAGES)
    r.add_argument("--no-resume", action="store_true")
    r.add_argument("--config")
    d = sub.add_parser("demo", help="chạy thử toàn bộ; hình luôn là placeholder")
    d.add_argument("--keep-tts", action="store_true", help="dùng tts.provider trong config.toml thay vì TTS giả")
    d.add_argument("--config")
    t = sub.add_parser("tts-test", help="thử một câu qua provider TTS đang cấu hình")
    t.add_argument("text", nargs="?", default="Xin chào, đây là bản thử giọng đọc.")
    t.add_argument("--out", default="tts_test")
    t.add_argument("--voice", help="ghi đè id giọng (vieneu_voice)")
    t.add_argument("--list-voices", action="store_true", help="in danh sách giọng từ GET /voices rồi thoát")
    t.add_argument("--config")
    pl = sub.add_parser("plan")
    pl.add_argument("--market", choices=["VN", "US"], help="chỉ lấy insight của thị trường này")
    im = sub.add_parser("import-sheet", help="nhập CSV từ Google Sheets (niche_store / viral log / scorecard)")
    im.add_argument("csv")
    im.add_argument("--kind", choices=["niches", "viral", "scorecard"], help="bỏ trống = tự nhận theo tên cột")
    c = sub.add_parser("brief-check")
    c.add_argument("brief")
    a = sub.add_parser("approve")
    a.add_argument("task_id")
    s = sub.add_parser("status")
    s.add_argument("task_id")
    args = ap.parse_args()
    cfg = config.load(getattr(args, "config", None))

    if args.cmd == "demo":
        cfg["materials"]["provider"] = "placeholder"
        if not args.keep_tts:
            cfg["tts"]["provider"] = "stub"
        tid = f"demo-{int(time.time())}"
        sys.exit(pipeline.run_pipeline(tid, DEMO_BRIEF, cfg))
    if args.cmd == "tts-test":
        from engine.adapters import tts as ttsmod
        from engine.util import probe_duration
        if args.voice:
            cfg["tts"]["vieneu_voice"] = args.voice
        eng = ttsmod.get(cfg)
        if args.list_voices:
            print(json.dumps(eng.voices(), ensure_ascii=False, indent=1))
            return
        try:
            path = eng.synthesize(args.text, Path(f"{args.out}.{eng.ext}"))
            print(json.dumps({"ok": True, "file": str(path), "seconds": round(probe_duration(path), 2)}, ensure_ascii=False))
        except StageError as e:
            print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
            sys.exit(1)
        return
    if args.cmd == "run":
        brief = json.loads(Path(args.brief).read_text(encoding="utf-8"))
        tid = args.task_id or f"{brief.get('id', 'task')}-{int(time.time())}"
        sys.exit(pipeline.run_pipeline(tid, brief, cfg, args.stop_at, not args.no_resume))
    if args.cmd == "plan":
        print(json.dumps(planner.candidates(market=args.market), ensure_ascii=False, indent=2))
    if args.cmd == "import-sheet":
        from engine import importers
        try:
            print(json.dumps(importers.run_import(args.csv, args.kind), ensure_ascii=False, indent=2))
        except (ValueError, OSError) as e:
            print(f"LỖI: {e}")
            sys.exit(1)
    if args.cmd == "brief-check":
        probs = briefmod.validate(json.loads(Path(args.brief).read_text(encoding="utf-8")))
        print(json.dumps({"ok": not probs, "problems": probs}, ensure_ascii=False))
        sys.exit(1 if probs else 0)
    if args.cmd == "approve":
        try:
            print(json.dumps(pipeline.approve(args.task_id, cfg), ensure_ascii=False, indent=2))
        except StageError as e:
            print(f"LỖI: {e}")
            sys.exit(1)
    if args.cmd == "status":
        t = Task(args.task_id, create=False)
        if not t.dir.exists():
            print(f"LỖI: không có task '{args.task_id}'")
            sys.exit(1)
        print(json.dumps(t.read("status.json", {}), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
