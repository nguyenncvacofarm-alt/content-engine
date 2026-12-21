"""Test phần flowbridge KHÔNG phụ thuộc transport: dùng đối tượng giả có đúng giao diện generate_clip."""
import copy
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cli import DEMO_BRIEF  # noqa: E402
from engine import config, flow_visuals, materials, pipeline, script as scriptmod  # noqa: E402
from engine.state import Task  # noqa: E402
from engine.util import StageError  # noqa: E402


class FakeFlow:
    """Giả lập extension: mỗi lần gọi tạo một clip DỌC 720x1280 (như Veo 9:16)."""

    def __init__(self, fail_first=0, garbage_first=0):
        self.calls, self.fail_first, self.garbage_first = [], fail_first, garbage_first
        self.per_prompt = {}

    def generate_clip(self, prompt, out_path, seconds, aspect):
        n = self.per_prompt[prompt] = self.per_prompt.get(prompt, 0) + 1
        self.calls.append((prompt, seconds, aspect))
        if n <= self.fail_first:
            raise RuntimeError("extension timeout")
        if n <= self.garbage_first:
            Path(out_path).write_bytes(b"not a video")
            return out_path
        subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc2=s=720x1280:d=3:r=30",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out_path)], check=True, capture_output=True)
        return out_path


def script():
    return scriptmod.normalize(copy.deepcopy(DEMO_BRIEF["script"]))


class FlowProvider(unittest.TestCase):
    def setUp(self):
        self.cfg = config.load()
        self.cfg["materials"]["provider"] = "flowbridge"
        self.cfg["flowbridge"]["retries"] = 2
        self.task = Task("test-flow")
        self.task.write("brief.json", DEMO_BRIEF)

    def tearDown(self):
        shutil.rmtree(self.task.dir, ignore_errors=True)

    def test_prompts_force_no_speech_no_text_and_filter_medical_visuals(self):
        pr = flow_visuals.build_prompts(script(), DEMO_BRIEF, self.cfg)
        for p in pr.values():
            self.assertIn("no dialogue or speech", p["prompt"])
            self.assertIn("no text", p["prompt"])
        seg4 = pr["seg04"]  # visual_hint gốc: "doctor consultation"
        self.assertNotIn("doctor", seg4["prompt"].lower())
        self.assertEqual(seg4["adjusted"]["from"], "doctor consultation")

    def test_one_clip_per_segment_and_resume_does_not_regenerate(self):
        flow = FakeFlow()
        out = materials.pick(self.task, script(), {}, self.cfg, flow=flow)
        self.assertEqual(len(flow.calls), 4)
        self.assertTrue(all(c[1] == 8 and c[2] == "9:16" for c in flow.calls))
        self.assertEqual(out["seg01"]["max_clip_seconds"], 8)
        materials.pick(self.task, script(), {}, self.cfg, flow=flow)
        self.assertEqual(len(flow.calls), 4)  # lần 2 dùng lại, không tốn thêm lượt Flow

    def test_retry_after_transport_error(self):
        flow = FakeFlow(fail_first=1)
        materials.pick(self.task, script(), {}, self.cfg, flow=flow)
        self.assertEqual(len(flow.calls), 8)  # 4 đoạn x (1 lỗi + 1 thành công)

    def test_retry_after_invalid_clip(self):
        flow = FakeFlow(garbage_first=1)
        materials.pick(self.task, script(), {}, self.cfg, flow=flow)
        self.assertEqual(len(flow.calls), 8)

    def test_gives_clear_error_after_retries_and_keeps_finished_clips(self):
        class FailOnThird(FakeFlow):
            def generate_clip(self, prompt, out_path, seconds, aspect):
                if len({c[0] for c in self.calls}) >= 2 and prompt not in self.per_prompt:
                    self.calls.append((prompt, seconds, aspect))
                    raise RuntimeError("hết credit")
                return super().generate_clip(prompt, out_path, seconds, aspect)

        flow = FailOnThird()
        with self.assertRaises(StageError) as cm:
            materials.pick(self.task, script(), {}, self.cfg, flow=flow)
        self.assertIn("seg03", str(cm.exception))
        self.assertIn("hết credit", str(cm.exception))
        self.assertEqual(set(self.task.read("flow_jobs.json")), {"seg01", "seg02"})  # đã xong thì giữ lại

    def test_missing_api_key_gives_clear_error(self):
        with mock.patch.dict("os.environ", {"FLOWBRIDGE_API_KEY": ""}):
            with self.assertRaises(StageError) as cm:
                materials.pick(self.task, script(), {}, self.cfg)
        self.assertIn("FLOWBRIDGE_API_KEY", str(cm.exception))


class FlowPipeline(unittest.TestCase):
    def test_end_to_end_flow_visuals_with_tts_voice(self):
        cfg = config.load()
        cfg["tts"]["provider"], cfg["materials"]["provider"] = "stub", "flowbridge"
        flow = FakeFlow()
        try:
            with mock.patch("engine.adapters.flowbridge.get", return_value=flow):
                code = pipeline.run_pipeline("test-flow-e2e", DEMO_BRIEF, cfg, resume=False)
            self.assertEqual(code, 0)
            t = Task("test-flow-e2e")
            res = t.read("result.json")
            self.assertEqual(res["state"], "awaiting_review")
            self.assertEqual(len(res["visual_adjusted"]), 1)  # "doctor consultation" bị thay
            probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height",
                                    "-of", "csv=p=0", str(t.p("final.mp4"))], capture_output=True, text=True).stdout
            self.assertIn("1080,1920", probe)
            self.assertIn("audio", probe)
            self.assertEqual(len(flow.calls), 4)
        finally:
            shutil.rmtree(Task("test-flow-e2e").dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
