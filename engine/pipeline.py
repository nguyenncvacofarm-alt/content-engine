"""Điều phối theo stage (học từ Turbo: một hàm chạy tuần tự, có stop_at, mỗi stage để lại file).
Khác Turbo: kết quả/trạng thái có cấu trúc; resume theo artifact; cổng tuân thủ là một stage thật."""
import random
import shutil
import traceback
from pathlib import Path

from . import brief as briefmod
from . import compliance, ledger, materials, render, script as scriptmod, subtitle
from .adapters import tts as ttsmod
from .state import Task
from .util import StageError, probe_duration, run

STAGES = ["brief", "script", "compliance", "terms", "audio", "subtitle", "materials", "render", "finalize"]
ARTIFACT = {"brief": "brief.json", "script": "script.json", "compliance": "compliance.json",
            "terms": "terms.json", "audio": "audio.json", "subtitle": "subtitle.ass",
            "materials": "materials.json", "render": "final.mp4", "finalize": "result.json"}


class Blocked(StageError):
    """Cổng tuân thủ chặn: không phải lỗi hệ thống, cần người/planner xử lý."""

    def __init__(self, msg, detail):
        super().__init__(msg)
        self.detail = detail


def stage_brief(task, cfg, brief):
    problems = briefmod.validate(brief)
    if problems:
        raise Blocked("brief không hợp lệ", {"problems": problems})
    task.write("brief.json", brief)


def stage_script(task, cfg, brief):
    task.write("script.json", scriptmod.generate(brief, cfg))


def stage_compliance(task, cfg, brief):
    res = compliance.check_script(task.read("script.json"), brief, cfg)
    task.write("compliance.json", res)
    if not res["pass"]:
        raise Blocked("cổng tuân thủ chặn kịch bản", res)


def stage_terms(task, cfg, brief):
    task.write("terms.json", materials.make_terms(task.read("script.json"), brief, cfg))


def stage_audio(task, cfg, brief):
    script = task.read("script.json")
    engine = ttsmod.get(cfg)
    adir = task.p("audio")
    adir.mkdir(exist_ok=True)
    info, wavs = {}, []
    for seg in script["segments"]:
        raw = engine.synthesize(seg["text"], adir / f"{seg['id']}.raw.{engine.ext}")
        wav = adir / f"{seg['id']}.wav"
        run(["ffmpeg", "-y", "-i", str(raw), "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", str(wav)])
        info[seg["id"]] = {"path": str(wav), "duration": probe_duration(wav)}
        wavs.append(wav)
    render.concat_copy(wavs, task.p("voice.wav"), task.p("audio_list.txt"))
    task.write("audio.json", {"segments": info, "total": sum(v["duration"] for v in info.values())})


def stage_subtitle(task, cfg, brief):
    audio = task.read("audio.json")
    ass, cues = subtitle.build(task.read("script.json"),
                               {k: v["duration"] for k, v in audio["segments"].items()}, cfg)
    task.p("subtitle.ass").write_text(ass, encoding="utf-8")
    task.write("subtitle_cues.json", cues)


def stage_materials(task, cfg, brief):
    task.write("materials.json", materials.pick(task, task.read("script.json"), task.read("terms.json"), cfg))


def stage_render(task, cfg, brief):
    audio, script, mats = task.read("audio.json"), task.read("script.json"), task.read("materials.json")
    files = render.build_segment_clips(task, script, audio, mats, cfg)
    render.concat_copy(files, task.p("video_raw.mp4"), task.p("video_list.txt"))
    bgm_dir = Path(cfg["_root"]) / "assets" / "bgm"
    tracks = sorted(bgm_dir.glob("*.mp3")) + sorted(bgm_dir.glob("*.wav"))
    render.final_mix(task, audio["total"], cfg, random.choice(tracks) if tracks else None)


def stage_finalize(task, cfg, brief):
    script, comp = task.read("script.json"), task.read("compliance.json")
    used = {c.get("source_id") for c in script["claims"]}
    srcs = [s for s in brief.get("sources", []) if s["id"] in used]
    desc = [script["segments"][0]["text"], ""]
    if srcs:
        desc += ["Nguồn:"] + [f"- {s['title']}: {s['url']}" for s in srcs] + [""]
    desc.append(cfg["disclosure"]["ai_vi"])
    if brief.get("affiliate"):
        desc.append(cfg["disclosure"]["affiliate_vi"])
    meta = {"title": script["title"] or brief["question"], "description": "\n".join(desc),
            "hashtags": [f"#{t}" for t in brief.get("tags", [])], "ai_label": True,
            "platforms": brief["platforms"]}
    chk = compliance.check_metadata(meta, brief, cfg)
    if not chk["pass"]:
        raise Blocked("metadata không đạt cổng tuân thủ", chk)
    task.write("metadata.json", meta)
    mats = task.read("materials.json", {})
    vflags = [{"where": sid, **f} for sid, m in mats.items() for f in m.get("flags", [])]
    vadj = [{"where": sid, **m["adjusted"]} for sid, m in mats.items() if m.get("adjusted")]
    state = "awaiting_review" if (comp["needs_human_review"] or vflags) else "ready"
    task.set_status("finalize", state)
    task.emit_result({"task_id": task.id, "state": state, "video": str(task.p("final.mp4")),
                      "metadata": str(task.p("metadata.json")),
                      "needs_human_review": comp["needs_human_review"] or bool(vflags),
                      "review_reasons": comp["review"], "novelty": comp["novelty"],
                      "visual_flags": vflags, "visual_adjusted": vadj})


EXTRA = {"audio": ["audio", "voice.wav", "audio_list.txt"], "subtitle": ["subtitle_cues.json"],
         "render": ["render", "video_raw.mp4", "video_list.txt"], "finalize": ["metadata.json"]}


def invalidate_from(task, stage):
    """Xoá artifact của `stage` và mọi stage sau nó để chạy lại có tinh chỉnh.
    KHÔNG xoá thư mục materials/ và flow_jobs.json: clip Flow đã tạo là tốn lượt, engine tự dùng lại nếu prompt không đổi."""
    for st in STAGES[STAGES.index(stage):]:
        for name in [ARTIFACT[st]] + EXTRA.get(st, []):
            p = task.p(name)
            if p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
            elif p.exists():
                p.unlink()
    task.p("result.json").unlink(missing_ok=True)


def run_pipeline(task_id, brief, cfg, stop_at=None, resume=True):
    task = Task(task_id)
    for stage in STAGES:
        done = task.exists(ARTIFACT[stage])
        if stage == "compliance" and done and not task.read("compliance.json", {}).get("pass"):
            done = False
        if stage == "brief":
            done = False  # luôn kiểm tra lại brief
        if resume and done:
            task.set_status(stage, "skipped", note="đã có artifact")
        else:
            task.set_status(stage, "running")
            try:
                globals()[f"stage_{stage}"](task, cfg, brief)
            except Blocked as e:
                task.set_status(stage, "blocked", note=str(e))
                task.emit_result({"task_id": task_id, "state": "blocked", "stage": stage,
                                  "reason": str(e), "detail": e.detail})
                return 3
            except StageError as e:
                task.set_status(stage, "failed", note=str(e))
                task.emit_result({"task_id": task_id, "state": "failed", "stage": stage, "error": str(e)})
                return 1
            except Exception as e:  # noqa: BLE001
                task.set_status(stage, "failed", note=repr(e))
                task.emit_result({"task_id": task_id, "state": "failed", "stage": stage,
                                  "error": repr(e), "trace": traceback.format_exc()[-1200:]})
                return 1
            task.set_status(stage, "done")
        if stop_at == stage:
            task.emit_result({"task_id": task_id, "state": "stopped", "stage": stage})
            return 0
    return 0


def approve(task_id, cfg):
    """Người duyệt xong -> ghi vào sổ video đã đăng. Chỉ nơi này được ghi ledger."""
    task = Task(task_id, create=False)
    if not task.dir.exists():
        raise StageError(f"không có task '{task_id}'")
    res, brief, script = task.read("result.json"), task.read("brief.json"), task.read("script.json")
    if not res or res.get("state") not in ("ready", "awaiting_review"):
        raise StageError("task chưa render xong hoặc đang bị chặn")
    task.write("approval.json", {"approved": True})
    used = {c.get("source_id") for c in script["claims"]}
    entry = {"id": brief["id"], "task": task_id, "node": brief.get("node"), "insight": brief.get("insight"),
             "title": script["title"], "thesis": brief["thesis"],
             "sources": [s["url"] for s in brief["sources"] if s["id"] in used],
             "text": scriptmod.full_text(script)}
    ledger.add(entry)
    task.set_status("approve", "approved")
    return entry
