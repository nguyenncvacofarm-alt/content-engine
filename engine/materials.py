"""Stage hình: chọn clip THEO TỪNG ĐOẠN (khác Turbo: từ khoá theo cả kịch bản + xáo trộn ngẫu nhiên)."""
from pathlib import Path

from . import flow_visuals, llm
from .adapters import flowbridge
from .adapters.pexels import Pexels
from .util import StageError, probe_duration, probe_size, run

TERMS_PROMPT = """Với mỗi đoạn kịch bản dưới đây, tạo 3 cụm từ khoá tiếng Anh để tìm video minh hoạ trên kho stock.
Quy tắc: mỗi cụm 1-3 từ; tả cảnh quay cụ thể, không dùng tên bệnh hay người thật; đoạn nào cũng nên có
một cụm gắn với chủ đề chính "{subject}". Chỉ trả JSON dạng {{"seg01": ["...", "..."], ...}}.

{segments}"""


def make_terms(script, brief, cfg):
    fallback = {}
    subject = brief.get("subject") or brief.get("node") or "nature"
    for s in script["segments"]:
        hint = s.get("visual_hint") or ""
        fallback[s["id"]] = [t for t in (hint, f"{subject} closeup", "nature macro") if t]
    if cfg["materials"]["provider"] == "flowbridge":
        return fallback  # Flow dùng prompt cảnh (flow_visuals), không cần từ khoá stock
    segs = "\n".join(f'{s["id"]}: {s["text"]}' for s in script["segments"])
    res = llm.chat(TERMS_PROMPT.format(subject=subject, segments=segs), cfg=cfg, max_tokens=1200)
    if res.ok:
        data = llm.extract_json(res.text)
        if isinstance(data, dict):
            for sid, terms in data.items():
                if sid in fallback and isinstance(terms, list):
                    clean = [str(t).strip() for t in terms if str(t).strip()]
                    if clean:
                        fallback[sid] = clean
    return fallback  # có LLM thì dùng; không có/không hợp lệ thì dùng visual_hint — pipeline không chết


def _placeholder(out, seconds, idx):
    """Clip NGANG giả lập stock footage (để thử nhánh nền mờ). Không dùng cho video thật."""
    colors = ["0x2b5876", "0x4e4376", "0x1f4037", "0x614385", "0x134e5e"]
    run(["ffmpeg", "-y", "-f", "lavfi", "-i",
         f"color=c={colors[idx % len(colors)]}:s=1280x720:d={seconds}:r=30",
         "-vf", "drawbox=x=iw/2-120:y=ih/2-120:w=240:h=240:color=white@0.35:t=fill,format=yuv420p",
         "-c:v", "libx264", "-preset", "veryfast", str(out)])
    return out


MIN_CLIP_SECONDS = 1.0


def _valid_clip(path, min_seconds=MIN_CLIP_SECONDS):
    try:
        if not Path(path).exists():
            return False
        w, h = probe_size(path)
        return w > 0 and h > 0 and probe_duration(path) >= min_seconds
    except (StageError, ValueError):
        return False


def _pick_flow(task, script, cfg, flow):
    """Một clip Flow cho mỗi đoạn lời. Ghi flow_jobs.json sau MỖI clip để chạy lại không tạo lại clip đã có
    (mỗi lần tạo tốn lượt/credit của Flow)."""
    fb = cfg["flowbridge"]
    flow = flow or flowbridge.get(cfg)
    prompts = flow_visuals.build_prompts(script, task.read("brief.json", {}), cfg)
    mdir = task.p("materials")
    mdir.mkdir(exist_ok=True)
    jobs = task.read("flow_jobs.json", {})
    out = {}
    for seg in script["segments"]:
        sid, info = seg["id"], prompts[seg["id"]]
        dest = mdir / f"{sid}_flow.mp4"
        if not (jobs.get(sid, {}).get("prompt") == info["prompt"] and _valid_clip(dest)):
            last = ""
            for _ in range(int(fb["retries"]) + 1):
                dest.unlink(missing_ok=True)
                try:
                    flow.generate_clip(info["prompt"], dest, seconds=fb["clip_seconds"], aspect=fb["aspect"])
                except flowbridge.FlowNoRetry as e:   # đã gửi lệnh / cần người xử lý: KHÔNG thử lại (tránh trừ credit 2 lần)
                    raise StageError(f"flowbridge dừng ở {sid}, không tự thử lại để tránh tốn credit: {e}") from e
                except Exception as e:  # noqa: BLE001  (lỗi transport đủ loại)
                    last = str(e) or repr(e)
                    continue
                if _valid_clip(dest):
                    break
                last = "clip rỗng, không đọc được hoặc quá ngắn"
            else:
                raise StageError(f"flowbridge không tạo được clip cho {sid} sau {int(fb['retries']) + 1} lần: {last}")
            jobs[sid] = {"prompt": info["prompt"], "file": str(dest)}
            task.write("flow_jobs.json", jobs)
        out[sid] = {"clips": [str(dest)], "terms": [info["prompt"]], "max_clip_seconds": fb["clip_seconds"],
                    "flags": info["flags"], "adjusted": info["adjusted"]}
    return out


def pick(task, script, terms, cfg, flow=None):
    prov = cfg["materials"]["provider"]
    if prov == "flowbridge":
        return _pick_flow(task, script, cfg, flow)
    mdir = task.p("materials")
    mdir.mkdir(exist_ok=True)
    out, used = {}, set()
    pex = Pexels(cfg["materials"], Path(cfg["_root"]) / "storage" / "cache" / "pexels") if prov == "pexels" else None
    for i, s in enumerate(script["segments"]):
        clips = []
        for term in terms[s["id"]]:
            if len(clips) >= 2:
                break
            if prov == "placeholder":
                clips.append(str(_placeholder(mdir / f"{s['id']}_{len(clips)}.mp4", 8, i + len(clips))))
            elif pex:
                vid, url = pex.search(term, used)
                if vid:
                    used.add(vid)
                    clips.append(str(pex.download(vid, url)))
        if not clips:
            raise StageError(f"không tìm được hình cho {s['id']} (từ khoá: {terms[s['id']]})")
        out[s["id"]] = {"clips": clips, "terms": terms[s["id"]]}
    return out
