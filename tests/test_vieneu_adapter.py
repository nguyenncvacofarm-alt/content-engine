"""Test adapter VieNeu bằng server giả lập đúng hợp đồng đọc từ /openapi.json của server thật."""
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cli import DEMO_BRIEF  # noqa: E402
from engine import config, pipeline  # noqa: E402
from engine.adapters.tts import VieNeuTTS, sniff_audio  # noqa: E402
from engine.state import Task  # noqa: E402
from engine.util import StageError  # noqa: E402

RECEIVED = []
MODE = {"audio": True}


def make_wav():
    out = Path(tempfile.mkdtemp()) / "x.wav"
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=300:duration=1.2", "-ar", "48000", "-ac", "1", str(out)],
                   check=True, capture_output=True)
    return out.read_bytes()


WAV = make_wav()


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/voices":
            body = ('[{"label":"Phạm Tuyên — Nam · Bắc · Phong cách tự nhiên","id":"Phạm Tuyên"},'
                    '{"label":"custom_co_nam — Cô Nấm","id":"custom_co_nam"}]').encode("utf-8")
            self._send(200, body, "application/json")
        elif self.path == "/health":
            self._send(200, b'{"ok": true}', "application/json")
        else:
            self._send(404, b"{}", "application/json")

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
        form = {k: v[0] for k, v in parse_qs(body).items()}
        RECEIVED.append((self.headers.get("Content-Type"), form))
        if self.path == "/tts" and MODE["audio"]:
            self._send(200, WAV, "audio/wav")
        elif self.path == "/tts":
            self._send(200, b'{"url": "/files/a.wav"}', "application/json")
        else:
            self._send(404, b"{}", "application/json")


class VieNeu(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        RECEIVED.clear()
        MODE["audio"] = True

    def test_sends_form_urlencoded_with_text_and_voice(self):
        eng = VieNeuTTS({"vieneu_url": self.url, "vieneu_voice": "Phạm Tuyên"})
        path = eng.synthesize("Xin chào", Path(tempfile.mkdtemp()) / "a.raw.wav")
        self.assertTrue(path.exists())
        ctype, form = RECEIVED[-1]
        self.assertIn("application/x-www-form-urlencoded", ctype)
        self.assertEqual(form, {"text": "Xin chào", "voice": "Phạm Tuyên"})

    def test_voice_omitted_when_not_configured(self):
        VieNeuTTS({"vieneu_url": self.url}).synthesize("a", Path(tempfile.mkdtemp()) / "a.raw.wav")
        self.assertEqual(RECEIVED[-1][1], {"text": "a"})

    def test_unknown_voice_reports_available(self):
        eng = VieNeuTTS({"vieneu_url": self.url, "vieneu_voice": "khong_co"})
        with self.assertRaises(StageError) as cm:
            eng.synthesize("a", Path(tempfile.mkdtemp()) / "a.raw.wav")
        self.assertIn("custom_co_nam", str(cm.exception))

    def test_non_audio_response_gives_clear_error(self):
        MODE["audio"] = False
        with self.assertRaises(StageError) as cm:
            VieNeuTTS({"vieneu_url": self.url}).synthesize("a", Path(tempfile.mkdtemp()) / "a.raw.wav")
        self.assertIn("không trả audio", str(cm.exception))

    def test_server_down_gives_clear_error(self):
        with self.assertRaises(StageError):
            VieNeuTTS({"vieneu_url": "http://127.0.0.1:9"}).synthesize("a", Path(tempfile.mkdtemp()) / "a.raw.wav")

    def test_sniff(self):
        self.assertEqual(sniff_audio(WAV), "wav")
        self.assertEqual(sniff_audio(b"ID3\x03"), "mp3")
        self.assertIsNone(sniff_audio(b"{}"))

    def test_pipeline_audio_stage_with_vieneu(self):
        cfg = config.load()
        cfg["tts"].update({"provider": "vieneu", "vieneu_url": self.url, "vieneu_voice": "custom_co_nam"})
        cfg["materials"]["provider"] = "placeholder"
        try:
            code = pipeline.run_pipeline("test-vieneu", DEMO_BRIEF, cfg, stop_at="audio", resume=False)
            self.assertEqual(code, 0)
            audio = Task("test-vieneu").read("audio.json")
            self.assertEqual(len(audio["segments"]), 4)
            self.assertAlmostEqual(audio["total"], 4 * 1.2, delta=0.4)
            self.assertEqual(len(RECEIVED), 4)  # mỗi đoạn một lần gọi
        finally:
            import shutil
            shutil.rmtree(Task("test-vieneu").dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
