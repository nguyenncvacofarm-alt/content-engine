"""Test lớp nối flowbridge bằng SERVER GIẢ (stdlib) mô phỏng đúng API: health / create-task / status / files."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine import materials  # noqa: E402
from engine.adapters import flowbridge as fb  # noqa: E402
from engine.util import StageError, probe_duration, probe_size  # noqa: E402

KEY = "test-key"


def make_video(path):
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc2=s=720x1280:d=3:r=30", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", str(path)], check=True, capture_output=True)


def make_image(path):
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc2=s=1024x1024:d=1:r=1", "-frames:v", "1",
                    "-q:v", "2", str(path)], check=True, capture_output=True)


class FakeBridge:
    """Mô phỏng server flowbridge. results: {nội dung prompt: tên file}; behavior điều khiển tình huống."""

    def __init__(self, tmp):
        self.tmp, self.log = Path(tmp), []
        self.health = {"extension_connected": True, "paused": None, "spent_today": 0, "queued": 0, "daily_limit": 100}
        self.final = "SUCCESS"            # trạng thái cuối: SUCCESS | FAILED
        self.error_code, self.polls_before_done = "TIMEOUT", 2
        self.filename, self.cached, self.status_code = "t1.mp4", False, 200
        self.tasks = {}
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, body, ctype="application/json"):
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(code); self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)

            def _auth(self):
                return self.headers.get("x-api-key") == KEY

            def do_GET(self):
                outer.log.append(("GET", self.path))
                if self.path == "/api/health":
                    return self._send(200, outer.health)
                if self.path.startswith("/api/status/"):
                    if not self._auth():
                        return self._send(401, {})
                    tid = self.path.rsplit("/", 1)[1]
                    t = outer.tasks[tid]
                    t["n"] += 1
                    if t["n"] < outer.polls_before_done:
                        t["status"] = "PENDING" if t["n"] == 1 else "PROCESSING"
                    else:
                        t["status"] = outer.final
                    return self._send(200, outer.view(t))
                if self.path.startswith("/files/"):
                    f = outer.tmp / self.path.split("/files/", 1)[1]
                    return self._send(200, f.read_bytes(), "application/octet-stream") if f.exists() else self._send(404, b"")
                self._send(404, {})

            def do_POST(self):
                outer.log.append(("POST", self.path))
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                if not self._auth():
                    return self._send(401, {})
                if outer.status_code != 200:
                    return self._send(outer.status_code, {"detail": "x"})
                outer.last_body = body
                tid = f"task{len(outer.tasks) + 1}"
                outer.tasks[tid] = {"id": tid, "n": 0, "status": "SUCCESS" if outer.cached else "PENDING"}
                self._send(200, {**outer.view(outer.tasks[tid]), "cached": outer.cached})

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def view(self, t):
        ok = t["status"] == "SUCCESS"
        return {"task_id": t["id"], "status": t["status"],
                "error_code": self.error_code if t["status"] == "FAILED" else None,
                "error": "boom" if t["status"] == "FAILED" else None,
                # PUBLIC_BASE của server có thể là địa chỉ engine KHÔNG gọi được: adapter phải bỏ qua host này
                "video_url": f"http://172.17.0.1:9999/files/{self.filename}" if ok else None}

    def stop(self):
        self.srv.shutdown()


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.tmp = Path(self.td.name)
        make_video(self.tmp / "t1.mp4")
        make_image(self.tmp / "img.jpg")
        self.bridge = FakeBridge(self.tmp)
        self.env = mock.patch.dict(os.environ, {"FLOWBRIDGE_API_KEY": KEY, "FLOWBRIDGE_URL": self.bridge.url})
        self.env.start()
        self.cfg = {"poll_s": 0.02, "timeout_s": 5}
        self.out = self.tmp / "out" / "seg01_flow.mp4"
        self.out.parent.mkdir()

    def tearDown(self):
        self.env.stop(); self.bridge.stop(); self.td.cleanup()

    def clip(self):
        return fb.FlowBridge(self.cfg).generate_clip("macro cordyceps", self.out, 8, "9:16")

    def test_video_success_after_polling_and_uses_own_base_url(self):
        self.clip()
        self.assertEqual(probe_size(self.out), (720, 1280))
        self.assertEqual(self.bridge.last_body["settings"], ["Video", "9:16", "x1"])
        self.assertFalse(self.bridge.last_body["force"])          # cache mở: không tốn credit khi lặp prompt
        self.assertGreaterEqual(sum(1 for m, p in self.bridge.log if p.startswith("/api/status/")), 2)

    def test_cached_result_downloads_without_polling(self):
        self.bridge.cached = True
        self.clip()
        self.assertTrue(self.out.exists())
        self.assertEqual(sum(1 for m, p in self.bridge.log if p.startswith("/api/status/")), 0)

    def test_image_result_becomes_vertical_clip_of_requested_length(self):
        self.bridge.filename = "img.jpg"
        self.cfg["mode"] = "image"
        self.clip()
        self.assertEqual(probe_size(self.out), (1080, 1920))
        self.assertAlmostEqual(probe_duration(self.out), 8.0, delta=0.5)
        self.assertEqual(self.bridge.last_body["settings"], ["Hình ảnh", "9:16", "x1"])
        self.assertFalse(list(self.out.parent.glob("*.dl.*")))      # không để lại file tạm

    def test_failed_after_submit_is_not_retryable(self):
        self.bridge.final, self.bridge.error_code = "FAILED", "TIMEOUT"
        with self.assertRaises(fb.FlowNoRetry) as cm:
            self.clip()
        self.assertIn("TIMEOUT", str(cm.exception))

    def test_paused_queue_stops_before_spending(self):
        self.bridge.health["paused"] = "CHALLENGE: captcha"
        with self.assertRaises(fb.FlowNoRetry):
            self.clip()
        self.assertFalse([1 for m, p in self.bridge.log if m == "POST"])   # chưa gửi lệnh nào

    def test_extension_not_connected(self):
        self.bridge.health["extension_connected"] = False
        with self.assertRaises(fb.FlowNoRetry):
            self.clip()
        self.assertFalse([1 for m, p in self.bridge.log if m == "POST"])

    def test_daily_limit_from_health_and_429(self):
        self.bridge.health.update(spent_today=100)
        with self.assertRaises(fb.FlowNoRetry):
            self.clip()
        self.bridge.health.update(spent_today=0)
        self.bridge.status_code = 429
        with self.assertRaises(fb.FlowNoRetry):
            self.clip()

    def test_wrong_key_and_missing_key(self):
        with mock.patch.dict(os.environ, {"FLOWBRIDGE_API_KEY": "sai"}):
            with self.assertRaises(fb.FlowNoRetry):
                self.clip()
        with mock.patch.dict(os.environ, {"FLOWBRIDGE_API_KEY": ""}):
            with self.assertRaises(StageError):
                fb.FlowBridge(self.cfg)

    def test_timeout_is_not_retryable_and_flowbridge_down(self):
        self.bridge.polls_before_done = 10 ** 6                    # không bao giờ xong
        self.cfg["timeout_s"] = 0.3
        with self.assertRaises(fb.FlowNoRetry) as cm:
            self.clip()
        self.assertIn("task", str(cm.exception))
        self.bridge.stop()
        with self.assertRaises(fb.FlowNoRetry):
            self.clip()

    def test_materials_does_not_retry_on_no_retry_error(self):
        calls = []

        class Flow:
            def generate_clip(self, prompt, out_path, seconds, aspect):
                calls.append(prompt)
                raise fb.FlowNoRetry("TIMEOUT")

        from cli import DEMO_BRIEF
        from engine import config, script as scriptmod
        from engine.state import Task
        import copy
        cfg = config.load(); cfg["materials"]["provider"] = "flowbridge"
        sc = scriptmod.normalize(copy.deepcopy(DEMO_BRIEF["script"]))
        task = Task("t-noretry", root=self.td.name)
        with self.assertRaises(StageError) as cm:
            materials.pick(task, sc, {}, cfg, flow=Flow())
        self.assertEqual(len(calls), 1)                              # đúng 1 lần, không retry
        self.assertIn("credit", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
