import copy
import shutil
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cli import DEMO_BRIEF  # noqa: E402
from engine import brief as briefmod, compliance, config, pipeline, script as scriptmod, similarity  # noqa: E402
from engine.state import Task  # noqa: E402
from engine.subtitle import split_chunks  # noqa: E402


def demo_script():
    return scriptmod.normalize(copy.deepcopy(DEMO_BRIEF["script"]))


class Gates(unittest.TestCase):
    def setUp(self):
        self.cfg = config.load()

    def test_demo_script_passes(self):
        res = compliance.check_script(demo_script(), DEMO_BRIEF, self.cfg, entries=[])
        self.assertTrue(res["pass"], res)
        self.assertTrue(res["needs_human_review"])  # video sức khỏe luôn qua người duyệt

    def test_cure_claim_blocked(self):
        s = demo_script()
        s["segments"][1]["text"] = "Loại nấm này chữa khỏi ung thư và bạn có thể ngừng uống thuốc."
        res = compliance.check_script(s, DEMO_BRIEF, self.cfg, entries=[])
        self.assertFalse(res["pass"])
        self.assertGreaterEqual(len(res["blocked"]), 2)

    def test_professional_persona_blocked(self):
        s = demo_script()
        s["segments"][0]["text"] = "Tôi là bác sĩ và tôi khuyên bạn dùng nấm này."
        self.assertFalse(compliance.check_script(s, DEMO_BRIEF, self.cfg, entries=[])["pass"])

    def test_health_claim_needs_valid_source(self):
        s = demo_script()
        s["claims"][0]["source_id"] = "khong-ton-tai"
        self.assertFalse(compliance.check_script(s, DEMO_BRIEF, self.cfg, entries=[])["pass"])

    def test_review_severity_flags_but_does_not_block(self):
        s = demo_script()
        s["segments"][1]["text"] = "Nấm này giúp giảm đường huyết theo một số nghiên cứu."
        res = compliance.check_script(s, DEMO_BRIEF, self.cfg, entries=[])
        self.assertTrue(res["pass"])
        self.assertTrue(res["review"])


class Novelty(unittest.TestCase):
    def test_duplicate_and_no_new_evidence_blocked(self):
        s = demo_script()
        entry = {"id": "old", "text": scriptmod.full_text(s), "sources": ["https://example.org/demo-review"]}
        res = compliance.check_script(s, DEMO_BRIEF, config.load(), entries=[entry])
        self.assertFalse(res["pass"])
        reasons = " ".join(b["reason"] for b in res["blocked"])
        self.assertIn("quá giống", reasons)
        self.assertIn("nguồn/bằng chứng mới", reasons)

    def test_new_source_and_different_text_passes(self):
        entry = {"id": "old", "text": "một kịch bản hoàn toàn khác về linh chi và giấc ngủ " * 5,
                 "sources": ["https://example.org/other"]}
        res = similarity.novelty(scriptmod.full_text(demo_script()), ["https://example.org/demo-review"], [entry], 0.45)
        self.assertTrue(res["pass"], res)

    def test_update_of_allows_same_sources(self):
        entry = {"id": "old", "text": "khác hẳn nội dung", "sources": ["https://example.org/demo-review"]}
        res = similarity.novelty("kịch bản mới hoàn toàn khác biệt về chủ đề", ["https://example.org/demo-review"],
                                 [entry], 0.45, update_of="old")
        self.assertTrue(res["pass"], res)


class Brief(unittest.TestCase):
    def test_demo_brief_valid(self):
        self.assertEqual(briefmod.validate(DEMO_BRIEF), [])

    def test_missing_reason_to_exist_rejected(self):
        b = copy.deepcopy(DEMO_BRIEF)
        b["demand_evidence"], b["differs_from"] = "", ""
        self.assertEqual(len(briefmod.validate(b)), 2)

    def test_health_requires_sources(self):
        b = copy.deepcopy(DEMO_BRIEF)
        b["sources"] = []
        self.assertTrue(briefmod.validate(b))


class Subtitles(unittest.TestCase):
    def test_chunks_at_most_two_lines(self):
        text = ("Tuy nhiên, phần lớn kết quả mới dừng ở thí nghiệm trên tế bào và động vật. "
                "Vì vậy hãy xem đây là thông tin tham khảo và hỏi bác sĩ nếu bạn đang điều trị bệnh.")
        for c in split_chunks(text, 24):
            self.assertLessEqual(len(textwrap.wrap(c, 24)), 2, c)


class Pipeline(unittest.TestCase):
    def setUp(self):
        self.cfg = config.load()
        self.cfg["tts"]["provider"], self.cfg["materials"]["provider"] = "stub", "placeholder"
        self.ids = []

    def tearDown(self):
        for i in self.ids:
            shutil.rmtree(Task(i).dir, ignore_errors=True)

    def test_blocked_script_stops_before_heavy_stages(self):
        b = copy.deepcopy(DEMO_BRIEF)
        b["script"]["segments"][1]["text"] = "Chữa khỏi hoàn toàn bệnh tiểu đường."
        self.ids.append("test-blocked")
        code = pipeline.run_pipeline("test-blocked", b, self.cfg, resume=False)
        self.assertEqual(code, 3)
        self.assertFalse(Task("test-blocked").exists("audio.json"))

    def test_end_to_end_with_bgm(self):
        bgm = ROOT / "assets" / "bgm" / "_test_tone.mp3"
        bgm.parent.mkdir(parents=True, exist_ok=True)   # repo clone mới chưa có thư mục này (.gitkeep ẩn hay bị mất khi upload)
        subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=220:duration=5", str(bgm)],
                       check=True, capture_output=True)
        self.ids.append("test-e2e")
        try:
            code = pipeline.run_pipeline("test-e2e", DEMO_BRIEF, self.cfg, resume=False)
        finally:
            bgm.unlink(missing_ok=True)
        self.assertEqual(code, 0)
        t = Task("test-e2e")
        res = t.read("result.json")
        self.assertEqual(res["state"], "awaiting_review")
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of", "csv=p=0",
                              str(t.p("final.mp4"))], capture_output=True, text=True).stdout
        self.assertIn("1080,1920", out)
        self.assertIn("AI", t.read("metadata.json")["description"])


if __name__ == "__main__":
    unittest.main()
