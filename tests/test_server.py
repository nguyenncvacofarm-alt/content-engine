import copy
import json
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cli import DEMO_BRIEF  # noqa: E402
from engine import config, importers, ledger, planner  # noqa: E402
from engine.server import create_app  # noqa: E402
from engine.state import Task  # noqa: E402

H = {"Authorization": "Bearer secret"}
TASKS = config.ROOT / "storage" / "tasks"


def wait(client, tid, states, timeout=150):
    end, last = time.time() + timeout, None
    while time.time() < end:
        last = client.get(f"/tasks/{tid}", headers=H).json()
        if last["state"] in states:
            return last
        time.sleep(0.3)
    raise AssertionError(f"quá hạn chờ {states}; trạng thái cuối: {last}")


def blocked_brief():
    b = copy.deepcopy(DEMO_BRIEF)
    b["script"]["segments"][1]["text"] = "Loại nấm này chữa khỏi hoàn toàn bệnh tiểu đường."
    return b


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        for target, name, val in [(ledger, "PATH", cls.tmp / "published.json"), (importers, "STATE", cls.tmp),
                                  (planner, "INSIGHTS", cls.tmp / "insights.json"), (planner, "NODES", cls.tmp / "nodes.json")]:
            p = mock.patch.object(target, name, val)
            p.start()
            cls.addClassCleanup(p.stop)
        cls.ids = []
        cls.client = TestClient(create_app(token="secret"))

    @classmethod
    def tearDownClass(cls):
        for i in cls.ids:
            shutil.rmtree(TASKS / i, ignore_errors=True)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def new_id(self, name):
        tid = f"srvtest-{name}"
        shutil.rmtree(TASKS / tid, ignore_errors=True)
        self.ids.append(tid)
        return tid

    # ---------- bảo mật ----------
    def test_auth_required_and_health_open(self):
        self.assertEqual(self.client.get("/health").status_code, 200)
        self.assertEqual(self.client.get("/tasks").status_code, 401)
        self.assertEqual(self.client.get("/tasks", headers={"Authorization": "Bearer sai"}).status_code, 401)
        self.assertEqual(self.client.post("/tasks", json={"brief": {}}).status_code, 401)

    def test_refuses_to_start_without_token(self):
        with mock.patch.dict("os.environ", {"ENGINE_TOKEN": ""}):
            with self.assertRaises(RuntimeError):
                create_app(token=None)

    def test_bad_task_ids_rejected(self):
        r = self.client.post("/tasks", headers=H, json={"task_id": "../evil", "brief": DEMO_BRIEF})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(self.client.get("/tasks/.hidden", headers=H).status_code, 422)
        self.assertFalse((TASKS.parent / "evil").exists())

    def test_override_whitelist(self):
        base = {"brief": DEMO_BRIEF, "stop_at": "brief"}
        for bad in ({"llm": {"api_key": "x"}}, {"tts": {"url": "http://evil"}}, {"tts": {"token": "x"}},
                    {"render": {"font_size": "to"}}, {"render": {"không_có": 1}}, {"tts": {"provider": "lạ"}},
                    {"materials": {"pexels_key": "x"}}):
            r = self.client.post("/tasks", headers=H, json={**base, "task_id": self.new_id("bad"), "config": bad})
            self.assertEqual(r.status_code, 422, bad)
        r = self.client.post("/tasks", headers=H, json={**base, "task_id": self.new_id("good"),
                                                       "config": {"render": {"font_size": 50}}})
        self.assertEqual(r.status_code, 202)

    def test_unknown_stage_rejected(self):
        r = self.client.post("/tasks", headers=H, json={"brief": DEMO_BRIEF, "stop_at": "xyz", "task_id": self.new_id("st")})
        self.assertEqual(r.status_code, 422)

    # ---------- luồng ----------
    def test_blocked_script_reported_with_detail(self):
        tid = self.new_id("blocked")
        self.client.post("/tasks", headers=H, json={"task_id": tid, "brief": blocked_brief()})
        res = wait(self.client, tid, {"blocked", "failed"})
        self.assertEqual(res["state"], "blocked")
        self.assertEqual(res["result"]["stage"], "compliance")
        self.assertTrue(res["result"]["detail"]["blocked"])

    def test_duplicate_task_id_conflicts(self):
        tid = self.new_id("dup")
        self.assertEqual(self.client.post("/tasks", headers=H, json={"task_id": tid, "brief": DEMO_BRIEF, "stop_at": "brief"}).status_code, 202)
        self.assertEqual(self.client.post("/tasks", headers=H, json={"task_id": tid, "brief": DEMO_BRIEF}).status_code, 409)

    def test_edit_script_then_recheck_blocks(self):
        tid = self.new_id("edit")
        self.client.post("/tasks", headers=H, json={"task_id": tid, "brief": DEMO_BRIEF, "stop_at": "compliance"})
        wait(self.client, tid, {"stopped"})
        script = self.client.get(f"/tasks/{tid}/files/script.json", headers=H).json()
        script["segments"][0]["text"] = "Tôi là bác sĩ và nấm này chữa khỏi bệnh."
        self.assertEqual(self.client.put(f"/tasks/{tid}/script", headers=H, json=script).status_code, 200)
        r = self.client.post(f"/tasks/{tid}/rerun", headers=H, json={"from_stage": "compliance", "stop_at": "compliance"})
        self.assertEqual(r.status_code, 202)
        self.assertEqual(wait(self.client, tid, {"blocked", "stopped"})["state"], "blocked")

    def test_rerun_conflicts_while_active(self):
        app = create_app(token="secret", start_worker=False)  # không có worker: task kẹt ở "queued"
        c = TestClient(app)
        tid = self.new_id("active")
        c.post("/tasks", headers=H, json={"task_id": tid, "brief": DEMO_BRIEF})
        self.assertEqual(c.get(f"/tasks/{tid}", headers=H).json()["state"], "queued")
        self.assertEqual(c.post(f"/tasks/{tid}/rerun", headers=H, json={"from_stage": "audio"}).status_code, 409)

    def test_restart_marks_running_tasks_interrupted(self):
        tid = self.new_id("crash")
        Task(tid).set_status("render", "running")
        c = TestClient(create_app(token="secret", start_worker=False))
        self.assertEqual(c.get(f"/tasks/{tid}", headers=H).json()["state"], "interrupted")

    def test_import_rows_and_plan(self):
        row = {"platform": "TikTok", "author": "a", "url": "https://t.co/v/1?x=1", "whatItIs": "ý", "whyViral": "l", "angle": "BẮT-CHƯỚC",
               "steps": "s", "scannedAt": "2026-12-10", "velocity": "", "market": "US", "views": 3000, "likes": 1, "comments": 1,
               "ageDays": 3, "key": "k", "niche": "N"}
        r = self.client.post("/import", headers=H, json={"rows": [row]})
        self.assertEqual((r.status_code, r.json()["kind"], r.json()["new"]), (200, "viral", 1))
        self.assertNotIn("BẮT-CHƯỚC", (self.tmp / "insights.json").read_text(encoding="utf-8"))
        plan = self.client.get("/plan?market=US", headers=H).json()
        self.assertEqual(plan["insights_incomplete"][0]["missing"], ["question", "sources"])
        self.assertEqual(self.client.get("/plan?market=ZZ", headers=H).status_code, 422)
        self.assertEqual(self.client.post("/import", headers=H, json={"rows": [{"a": 1}]}).status_code, 422)

    def test_full_flow_video_tune_rerun_approve(self):
        tid = self.new_id("full")
        self.client.post("/tasks", headers=H, json={"task_id": tid, "brief": DEMO_BRIEF, "config": {"render": {"font_size": 50}}})
        res = wait(self.client, tid, {"awaiting_review", "ready", "blocked", "failed"})
        self.assertEqual(res["state"], "awaiting_review")
        v = self.client.get(f"/tasks/{tid}/video", headers=H)
        self.assertEqual((v.status_code, v.headers["content-type"]), (200, "video/mp4"))
        self.assertGreater(len(v.content), 5000)
        self.assertIn("Style: Default,DejaVu Sans,50", self.client.get(f"/tasks/{tid}/files/subtitle.ass", headers=H).text)
        self.assertEqual(self.client.get(f"/tasks/{tid}/files/..%2Fconfig.toml", headers=H).status_code, 404)
        self.assertIn(tid, [t["task_id"] for t in self.client.get("/tasks", headers=H).json()])

        # tinh chỉnh: đổi cỡ chữ, chạy lại từ subtitle, dừng ngay sau subtitle
        r = self.client.post(f"/tasks/{tid}/rerun", headers=H,
                             json={"from_stage": "subtitle", "stop_at": "subtitle", "config": {"render": {"font_size": 70}}})
        self.assertEqual(r.status_code, 202)
        self.assertEqual(wait(self.client, tid, {"stopped"})["state"], "stopped")
        self.assertIn("Style: Default,DejaVu Sans,70", self.client.get(f"/tasks/{tid}/files/subtitle.ass", headers=H).text)
        self.assertEqual(self.client.get(f"/tasks/{tid}/video", headers=H).status_code, 404)  # video cũ đã bị xoá
        self.assertEqual(self.client.post(f"/tasks/{tid}/approve", headers=H).status_code, 409)  # chưa render xong

        # chạy hết lại rồi duyệt
        self.client.post(f"/tasks/{tid}/rerun", headers=H, json={"from_stage": "subtitle"})
        self.assertEqual(wait(self.client, tid, {"awaiting_review", "ready", "blocked", "failed"})["state"], "awaiting_review")
        ap = self.client.post(f"/tasks/{tid}/approve", headers=H)
        self.assertEqual(ap.status_code, 200)
        self.assertEqual([e["id"] for e in self.client.get("/ledger", headers=H).json()], [DEMO_BRIEF["id"]])
        self.assertEqual(self.client.post(f"/tasks/{tid}/rerun", headers=H, json={"from_stage": "audio"}).status_code, 409)


if __name__ == "__main__":
    unittest.main()
