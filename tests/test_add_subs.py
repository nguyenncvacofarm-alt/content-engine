"""tools/add_subs.py: vẽ phụ đề + chữ từ khoá lên video đã ghép."""
import json
import re
import subprocess
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.add_subs import balanced_lines, build_ass  # noqa: E402

SCRIPT = ROOT / "tools" / "add_subs.py"


def run_cli(payload):
    p = subprocess.run([sys.executable, str(SCRIPT)], input=payload if isinstance(payload, str) else json.dumps(payload),
                       capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stderr                     # script phụ: luôn thoát mã 0
    return json.loads(p.stdout.strip().splitlines()[-1])


def make_video(path, seconds=8):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c=0x23394a:s=360x640:d={seconds}:r=30",
                    "-f", "lavfi", "-i", f"sine=frequency=330:duration={seconds}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(path)], check=True)


def probe(path, entries, stream=None):
    cmd = ["ffprobe", "-v", "error"] + (["-select_streams", stream] if stream else []) + \
          ["-show_entries", entries, "-of", "csv=p=0", str(path)]
    return subprocess.run(cmd, capture_output=True, text=True).stdout.strip()


SC = [{"duration": 3, "voiceover": "Nghe tiếng nấm xèo xèo mọng nước, khác hẳn lúc xào bị chảy nước dai nhách.", "on_screen": "NẤM XÀO MỌNG NƯỚC"},
      {"duration": 5, "voiceover": "Dùng tay xé nấm đùi gà dọc theo thớ thành miếng vừa ăn rồi cho vào chảo nóng.", "on_screen": "ÁP CHẢO KHÔNG DẦU"}]


class AddSubs(unittest.TestCase):
    def test_balanced_lines(self):
        self.assertEqual(balanced_lines("ÁP CHẢO"), ["ÁP CHẢO"])
        self.assertEqual(balanced_lines("XÉ DỌC THỚ GIÚP THOÁT"), ["XÉ DỌC THỚ", "GIÚP THOÁT"])   # không để chữ lẻ
        self.assertEqual(balanced_lines("SIÊUDÀIKHÔNGCÓKHOẢNGTRẮNGNÀO"), ["SIÊUDÀIKHÔNGCÓKHOẢNGTRẮNGNÀO"])

    def test_text_is_nfc_and_two_lines_max(self):
        spec = {"width": 720, "height": 1280, "scenes": [
            {"duration": 10, "voiceover": unicodedata.normalize("NFD", SC[0]["voiceover"] + " " + SC[1]["voiceover"]),
             "on_screen": unicodedata.normalize("NFD", "ÁP CHẢO KHÔNG DẦU")}]}
        ass, n = build_ass(spec, 10.0)
        self.assertTrue(unicodedata.is_normalized("NFC", ass))          # dấu luôn ở dạng chuẩn
        self.assertIn("ÁP CHẢO", ass)
        for line in ass.splitlines():
            if line.startswith("Dialogue: 0"):
                self.assertLessEqual(line.count("\\N"), 1, line)         # phụ đề tối đa 2 dòng

    def test_timing_scaled_to_real_duration(self):
        ass, _ = build_ass({"scenes": SC}, 9.6)                          # video thật 9,6s thay vì 8s danh nghĩa
        ends = [t for t in re.findall(r"Dialogue: \d,[\d:.]+,([\d:.]+),", ass)]
        h, m, s = ends[-1].split(":")
        self.assertLessEqual(int(h) * 3600 + int(m) * 60 + float(s), 9.6)

    def test_success_keeps_audio_and_duration(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "compose_t.mp4"
            make_video(src)
            r = run_cli({"file": str(src), "width": 360, "height": 640, "scenes": SC})
            self.assertEqual(r["status"], "SUCCESS", r)
            out = Path(r["file"])
            self.assertTrue(out.exists() and out.name == "compose_t_subs.mp4")      # tên bắt đầu bằng compose_ để bị dọn tự động
            self.assertAlmostEqual(float(probe(out, "format=duration")), float(probe(src, "format=duration")), delta=0.3)
            self.assertEqual(probe(out, "stream=codec_name", "a"), "aac")           # âm thanh còn nguyên
            self.assertTrue(src.exists())                                           # file gốc không bị đụng

    def test_failures_never_raise_and_keep_original(self):
        self.assertEqual(run_cli({"file": "/không/có.mp4", "scenes": SC})["error_code"], "NO_INPUT")
        self.assertEqual(run_cli("không phải json")["status"], "FAILED")
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "compose_t.mp4"
            make_video(src, 3)
            self.assertEqual(run_cli({"file": str(src), "scenes": [{"duration": 3, "voiceover": "", "on_screen": ""}]})["error_code"],
                             "NOTHING_TO_DRAW")
            self.assertEqual(run_cli({"file": str(src), "scenes": []})["error_code"], "BAD_SPEC")
            self.assertFalse((Path(td) / "compose_t_subs.mp4").exists())


if __name__ == "__main__":
    unittest.main()
