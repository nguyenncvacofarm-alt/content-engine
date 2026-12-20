"""Dữ liệu CSV ở đây là TỔNG HỢP, dựng theo tên cột của workflow (chưa phải bảng thật của bạn)."""
import csv
import importlib.util
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine import importers, planner  # noqa: E402

NICHE_COLS = ["key", "niche", "status", "keywords", "keywords_us", "business", "audience", "audience_us"]
VIRAL_COLS = ["platform", "author", "url", "whatItIs", "whyViral", "angle", "steps", "scannedAt", "velocity", "market",
              "views", "likes", "comments", "ageDays", "key", "niche"]
SCORE_COLS = ["scannedAt", "market", "bucket", "queries", "videosAnalyzed", "smallBreakouts", "breakoutChannels",
              "uniqueChannels", "topChannelShare", "medianOutlier", "score", "gate1_breakout", "gate2_supply",
              "gate0_policy", "examples", "gate3_repeatable", "gate4_rpm_note", "decision"]


def write_csv(cols, rows, bom=True):
    p = Path(tempfile.mkdtemp()) / "x.csv"
    with open(p, "w", encoding="utf-8-sig" if bom else "utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in cols})
    return p


VIRAL = [
    {"platform": "TikTok", "author": "a1", "url": "https://tiktok.com/@a1/video/1?is_from_webapp=1", "whatItIs": "Video nói về cordycepin",
     "whyViral": "hook con số", "angle": "BẮT CHƯỚC: nói nấm chữa khỏi bệnh", "steps": "1. hook 2. thân 3. CTA", "scannedAt": "2026-12-10",
     "velocity": "5,200", "market": "VN", "views": "120,000", "likes": "9000", "comments": "310", "ageDays": "12", "key": "suc_khoe", "niche": "Sức khỏe khoa học"},
    {"platform": "YouTube", "author": "b2", "url": "https://youtube.com/watch?v=abc", "whatItIs": "Explainer", "whyViral": "curiosity",
     "angle": "x", "steps": "y", "scannedAt": "2026-12-10", "velocity": "800", "market": "US", "views": "40000", "likes": "1", "comments": "2",
     "ageDays": "5", "key": "suc_khoe", "niche": "Sức khỏe khoa học"},
]


class StateIsolation(unittest.TestCase):
    """Trỏ STATE sang thư mục tạm để test không đụng state thật."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self._old = importers.STATE
        importers.STATE = self.tmp

    def tearDown(self):
        importers.STATE = self._old
        shutil.rmtree(self.tmp, ignore_errors=True)


class Detect(unittest.TestCase):
    def test_detects_three_kinds(self):
        self.assertEqual(importers.detect(NICHE_COLS), "niches")
        self.assertEqual(importers.detect(VIRAL_COLS), "viral")  # viral cũng có key/niche nhưng không có status
        self.assertEqual(importers.detect(SCORE_COLS), "scorecard")
        self.assertIsNone(importers.detect(["a", "b"]))


class Niches(StateIsolation):
    def test_import_niches(self):
        p = write_csv(NICHE_COLS, [{"key": "suc_khoe", "niche": "Sức khỏe khoa học", "status": "Active",
                                    "keywords": "nấm dược liệu, đông trùng hạ thảo", "keywords_us": "medicinal mushrooms"},
                                   {"key": "meo", "niche": "Mẹo", "status": "candidate"}])
        res = importers.run_import(p)
        self.assertEqual((res["kind"], res["rows"], res["active"]), ("niches", 2, 1))
        data = json.loads((self.tmp / "niches.json").read_text(encoding="utf-8"))
        self.assertEqual(data[0]["keywords_vi"], ["nấm dược liệu", "đông trùng hạ thảo"])
        self.assertTrue(data[0]["active"])


class Viral(StateIsolation):
    def test_drops_angle_and_steps_and_normalizes(self):
        res = importers.run_import(write_csv(VIRAL_COLS, VIRAL))
        self.assertEqual((res["new"], res["total_insights"]), (2, 2))
        raw = (self.tmp / "insights.json").read_text(encoding="utf-8")
        self.assertNotIn("BẮT CHƯỚC", raw)  # nội dung cột angle không được vào kho
        self.assertNotIn("hook 2. thân", raw)
        data = json.loads(raw)
        tt = next(d for d in data if d["market"] == "VN")
        sig = tt["asked_by"][0]
        self.assertEqual((sig["views"], sig["velocity_per_day"]), (120000, 5200))  # "120,000" -> số
        self.assertNotIn("?", sig["url"])  # bỏ tham số theo dõi
        self.assertEqual(tt["status"], "needs_sources")

    def test_duplicate_urls_collapse_and_reimport_keeps_curation(self):
        dup = VIRAL + [dict(VIRAL[0], url="https://tiktok.com/@a1/video/1?other=2")]
        importers.run_import(write_csv(VIRAL_COLS, dup))
        data = json.loads((self.tmp / "insights.json").read_text(encoding="utf-8"))
        self.assertEqual(len(data), 2)
        tt = next(d for d in data if d["market"] == "VN")
        tt["question"], tt["sources"] = "Đông trùng hạ thảo có tác dụng gì?", [{"id": "s1", "title": "t", "url": "u"}]
        (self.tmp / "insights.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        again = [dict(VIRAL[0], views="500000")]
        res = importers.run_import(write_csv(VIRAL_COLS, again))
        self.assertEqual((res["new"], res["updated"]), (0, 1))
        data = json.loads((self.tmp / "insights.json").read_text(encoding="utf-8"))
        tt = next(d for d in data if d["market"] == "VN")
        self.assertEqual(tt["asked_by"][0]["views"], 500000)  # số liệu được cập nhật
        self.assertTrue(tt["sources"] and tt["question"])  # phần đã bổ sung không bị mất


class Scorecard(StateIsolation):
    def test_latest_scan_per_bucket_and_gates(self):
        rows = [{"scannedAt": "2026-12-01", "market": "US", "bucket": "Science", "score": "40", "gate1_breakout": "FAIL", "gate2_supply": "PASS", "gate0_policy": "OK"},
                {"scannedAt": "2026-12-10", "market": "US", "bucket": "Science", "score": "72", "gate1_breakout": "PASS", "gate2_supply": "PASS", "gate0_policy": "OK"},
                {"scannedAt": "2026-12-10", "market": "US", "bucket": "Health", "score": "80", "gate1_breakout": "PASS", "gate2_supply": "PASS",
                 "gate0_policy": "CHECK: sức khỏe/tài chính/pháp lý"}]
        importers.run_import(write_csv(SCORE_COLS, rows))
        data = json.loads((self.tmp / "market_scorecard.json").read_text(encoding="utf-8"))
        self.assertEqual(len(data), 2)
        sci = next(d for d in data if d["bucket"] == "Science")
        self.assertEqual(sci["score"], 72)  # lấy lần quét mới nhất
        health = next(d for d in data if d["bucket"] == "Health")
        self.assertTrue(health["passes_auto_gates"] and health["policy_flag"])


class Xlsx(StateIsolation):
    """File .xlsx nhiều tab như Viral_Finds.xlsx: header có cột trống phía sau, số dạng float, ô ngày, tab rỗng."""

    def make_workbook(self):
        import datetime
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "niche_store"
        ws.append(NICHE_COLS + [None, None])
        ws.append(["kien_thuc", "Kiến thức thú vị", "active", "bạn có biết, sự thật thú vị", "fun facts", "", "", ""])
        ws.append(["nam", "Nấm linh chi", "candidate", "", "", "", "", ""])
        vn = wb.create_sheet("VN")
        vn.append(VIRAL_COLS + [None])
        # dòng thị trường US nằm trong tab VN, velocity trống, views kiểu float, scannedAt là ngày
        vn.append(["TikTok", "a1", "https://tiktok.com/@a1/video/1?x=1", "ý", "lý do", "ANGLE-KHÔNG-ĐƯỢC-NHẬP", "bước", None, None, "US",
                   1200.0, 10, 2, 4.0, "kien_thuc", "Kiến thức thú vị"])
        vn.append(["YouTube", "b2", "https://youtube.com/watch?v=z", "ý", "lý do", "x", "y", datetime.datetime(2026, 12, 10), 900, "VN",
                   5000, 1, 1, 2, None, None])
        wb.create_sheet("US").append(VIRAL_COLS)  # tab rỗng chỉ có header
        p = Path(tempfile.mkdtemp()) / "w.xlsx"
        wb.save(p)
        return p

    def test_multi_tab_import(self):
        res = importers.run_import(self.make_workbook())
        tabs = {t["tab"]: t for t in res["tabs"]}
        self.assertEqual((tabs["niche_store"]["kind"], tabs["niche_store"]["rows"], tabs["niche_store"]["active"]), ("niches", 2, 1))
        self.assertEqual((tabs["VN"]["kind"], tabs["VN"]["new"]), ("viral", 2))
        self.assertEqual(tabs["US"]["skipped"], "tab trống")
        raw = (self.tmp / "insights.json").read_text(encoding="utf-8")
        self.assertNotIn("ANGLE-KHÔNG-ĐƯỢC-NHẬP", raw)
        data = json.loads(raw)
        us = next(d for d in data if d["market"] == "US")  # market lấy từ CỘT, không phải từ tên tab
        sig = us["asked_by"][0]
        self.assertEqual((sig["views"], sig["velocity_per_day"], sig["velocity_estimated"]), (1200, 300.0, True))  # 1200/4 ngày
        vn = next(d for d in data if d["market"] == "VN")
        self.assertEqual((vn["asked_by"][0]["velocity_per_day"], vn["asked_by"][0]["velocity_estimated"]), (900, False))
        self.assertTrue(vn["asked_by"][0]["scanned_at"].startswith("2026-12-10"))
        self.assertIsNone(vn["niche_key"] or None)  # dòng thiếu key vẫn được nhập, không bị bỏ

    def test_unknown_tab_is_reported_not_fatal(self):
        import openpyxl
        wb = openpyxl.Workbook()
        wb.active.title = "ghi_chu"
        wb.active.append(["a", "b"])
        wb.active.append([1, 2])
        p = Path(tempfile.mkdtemp()) / "n.xlsx"
        wb.save(p)
        res = importers.run_import(p)
        self.assertEqual(res["tabs"][0]["skipped"], "không nhận ra loại bảng")


class PlannerInsights(unittest.TestCase):
    def test_insight_ready_only_with_question_and_sources(self):
        base = {"id": "v1", "market": "VN", "asked_by": [{"type": "viral_signal"}], "question": "", "sources": []}
        res = planner.candidates(nodes=[], insights=[base], entries=[])
        self.assertEqual(res["insights"], [])
        self.assertEqual(res["insights_incomplete"][0]["missing"], ["question", "sources"])
        ready = dict(base, question="Câu hỏi?", sources=[{"id": "s1"}])
        res = planner.candidates(nodes=[], insights=[ready], entries=[])
        self.assertEqual([i["id"] for i in res["insights"]], ["v1"])

    def test_no_demand_evidence_is_not_an_insight(self):
        res = planner.candidates(nodes=[], insights=[{"id": "x", "asked_by": [], "question": "q", "sources": [1]}], entries=[])
        self.assertEqual((res["insights"], res["insights_incomplete"]), ([], []))

    def test_market_filter_and_used_insights_excluded(self):
        ins = [{"id": "a", "market": "VN", "asked_by": [1], "question": "q", "sources": [1]},
               {"id": "b", "market": "US", "asked_by": [1], "question": "q", "sources": [1]},
               {"id": "c", "market": "VN", "asked_by": [1], "question": "q", "sources": [1]}]
        res = planner.candidates(nodes=[], insights=ins, entries=[{"insight": "c"}], market="VN")
        self.assertEqual([i["id"] for i in res["insights"]], ["a"])


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class PubMedGate(unittest.TestCase):
    def setUp(self):
        self.pm = load(ROOT / "skills/01-niche-research/scripts/pubmed_count.py", "pubmed_count")

    def test_queries_and_rating(self):
        seen = []

        def fake(url):
            seen.append(url)
            n = 120 if "review" in url else 6 if "randomized" in url else 3 if "clinical+trial" in url or "clinical%20trial" in url else 900
            return {"esearchresult": {"count": str(n)}}

        r = self.pm.summarize("cordyceps militaris", 5, fetch=fake)
        self.assertEqual((r["total"], r["reviews"], r["rcts"]), (900, 120, 6))
        self.assertEqual(r["suggested_evidence_score"], 4)  # rcts>=3 và reviews>=10 nhưng rcts<10
        self.assertTrue(all("eutils.ncbi.nlm.nih.gov" in u and "retmax=0" in u for u in seen))
        self.assertIn("randomized", " ".join(seen))

    def test_rating_thresholds(self):
        self.assertEqual(self.pm.rate(1000, 50, 20), 5)
        self.assertEqual(self.pm.rate(1000, 3, 0), 3)
        self.assertEqual(self.pm.rate(5, 0, 0), 1)


class SensitiveGate(unittest.TestCase):
    def test_sensitive_niche_with_weak_evidence_is_blocked_and_ranked_last(self):
        sn = load(ROOT / "skills/01-niche-research/scripts/score_niche.py", "score_niche")

        def niche(name, ev, sensitive):
            r = {k: {"score": 4, "evidence": "x"} for k in sn.WEIGHTS}
            r["evidence_available"] = {"score": ev, "evidence": "x"}
            return {"name": name, "sensitive": sensitive, "ratings": r}

        import io
        import contextlib
        p = Path(tempfile.mkdtemp()) / "n.json"
        p.write_text(json.dumps([niche("nấm yếu bằng chứng", 2, True), niche("mẹo nhà", 2, False)]), encoding="utf-8")
        buf = io.StringIO()
        argv, sys.argv = sys.argv, ["x", str(p)]
        try:
            with contextlib.redirect_stdout(buf):
                sn.main()
        finally:
            sys.argv = argv
        lines = buf.getvalue().strip().splitlines()
        self.assertIn("mẹo nhà", lines[0])
        self.assertIn("BLOCKED", lines[1])


if __name__ == "__main__":
    unittest.main()
