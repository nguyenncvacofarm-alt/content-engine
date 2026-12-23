"""POST /check: cổng tuân thủ + chống lặp chạy đồng bộ, không tạo task, không ghi sổ."""
import sys
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine import config, ledger  # noqa: E402
from engine.server import create_app  # noqa: E402

H = {"Authorization": "Bearer secret"}
TASKS = config.ROOT / "storage" / "tasks"

CLEAN = [
    {"text": "Bạn có biết cách xào nấm không bị ra nước không."},
    {"text": "Nấm có nhiều nước nên cần chảo thật nóng trước khi cho nấm vào."},
    {"text": "Đừng xếp chồng nấm, hãy xào từng mẻ nhỏ để mặt nấm chạm đáy chảo."},
    {"text": "Lần sau thử cách này nhé, nấm sẽ vàng và thơm hơn rất nhiều."},
]


class CheckEndpoint(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(create_app(token="secret", start_worker=False))

    def post(self, body, headers=H):
        return self.client.post("/check", json=body, headers=headers)

    def test_clean_script_passes(self):
        r = self.post({"segments": CLEAN})
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertTrue(d["pass"], d)
        self.assertEqual(d["blocked"], [])
        self.assertEqual(d["feedback"], "")

    def test_forbidden_claim_is_blocked_with_feedback(self):
        segs = [dict(s) for s in CLEAN]
        segs[1]["text"] = "Loại nấm này chữa khỏi hoàn toàn bệnh tiểu đường."
        d = self.post({"segments": segs}).json()
        self.assertFalse(d["pass"])
        self.assertTrue(d["blocked"])
        self.assertIn("seg02", d["feedback"])           # chỉ rõ đoạn lỗi để n8n đưa vào vòng sửa

    def test_too_similar_to_history_is_blocked(self):
        history = [{"id": "VID_OLD", "text": " ".join(s["text"] for s in CLEAN)}]
        d = self.post({"segments": CLEAN, "history": history}).json()
        self.assertFalse(d["pass"])
        self.assertTrue(any("quá giống" in b["reason"] for b in d["blocked"]), d["blocked"])
        self.assertEqual(d["novelty"]["nearest"], "VID_OLD")

    def test_different_history_passes_without_new_source_rule(self):
        history = [{"id": "VID_OLD", "text": "Hôm nay mình làm món canh chua cá lóc với dứa và cà chua chín."}]
        d = self.post({"segments": CLEAN, "history": history}).json()
        self.assertTrue(d["pass"], d)                    # không đòi "nguồn mới" khi không yêu cầu

    def test_require_new_sources_flag(self):
        history = [{"id": "VID_OLD", "text": "Hôm nay mình làm món canh chua cá lóc với dứa và cà chua chín."}]
        d = self.post({"segments": CLEAN, "history": history, "require_new_sources": True}).json()
        self.assertFalse(d["pass"])

    def test_health_claim_needs_valid_source(self):
        body = {"segments": CLEAN, "health": True,
                "claims": [{"id": "c1", "text": "tốt cho gan", "source_id": "zzz", "health": True}]}
        d = self.post(body).json()
        self.assertFalse(d["pass"])
        self.assertTrue(any("nguồn" in b["reason"] for b in d["blocked"]))

    def test_auth_and_validation(self):
        self.assertEqual(self.post({"segments": CLEAN}, headers={}).status_code, 401)
        self.assertEqual(self.post({"segments": CLEAN}, headers={"Authorization": "Bearer sai"}).status_code, 401)
        self.assertEqual(self.post({"segments": []}).status_code, 422)
        self.assertEqual(self.post({"segments": [{"text": "  "}]}).status_code, 422)

    def test_is_stateless(self):
        n_tasks = len(list(TASKS.iterdir())) if TASKS.exists() else 0
        n_ledger = len(ledger.load())
        self.post({"segments": CLEAN})
        self.post({"segments": CLEAN, "history": [{"id": "x", "text": "khác hoàn toàn"}]})
        self.assertEqual(len(list(TASKS.iterdir())) if TASKS.exists() else 0, n_tasks)
        self.assertEqual(len(ledger.load()), n_ledger)


if __name__ == "__main__":
    unittest.main()
