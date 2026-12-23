"""HTTP API cho n8n điều khiển engine (chạy: uvicorn engine.server:create_app --factory --port 8100).

An toàn mặc định: BẮT BUỘC đặt ENGINE_TOKEN (header `Authorization: Bearer <token>`); không đặt thì không khởi động.
Nên chạy trong cùng mạng Docker với n8n và KHÔNG publish cổng ra host (xem deploy/docker-compose.engine.yml).
Một worker, chạy tuần tự từng task (video nặng; Turbo cũng không chạy song song).
Tinh chỉnh: `config` ghi đè theo từng task (chỉ các khoá trong ALLOWED) + `rerun` từ một stage bất kỳ."""
import hmac
import os
import queue
import re
import threading
import time
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import compliance, config, importers, ledger, pipeline, planner
from . import script as scriptmod
from .state import Task
from .util import StageError

ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
ACTIVE = {"queued", "running"}
TERMINAL = {"awaiting_review", "ready", "blocked", "failed", "stopped", "interrupted"}
# Chỉ các khoá này được ghi đè theo task. Cố ý KHÔNG có: khoá API, tts.url/token (chống đổi đích gọi), đường dẫn.
ALLOWED = {
    "render": {"width", "height", "fps", "font", "font_size", "wrap_chars", "margin_v", "voice_volume",
               "bgm_volume", "bgm_fade_seconds", "crf"},
    "tts": {"provider", "voice", "rate", "vieneu_voice"},
    "materials": {"provider", "orientation", "min_side", "max_clip_seconds"},
    "flowbridge": {"clip_seconds", "aspect", "retries", "enrich", "style", "negative"},
    "novelty": {"similarity_threshold", "window"},
    "disclosure": {"ai_vi", "affiliate_vi"},
}
ENUMS = {("tts", "provider"): {"stub", "edge", "vieneu", "http"},
         ("materials", "provider"): {"placeholder", "pexels", "flowbridge"}}
VIEW_FILES = {"brief.json", "script.json", "compliance.json", "terms.json", "audio.json", "materials.json",
              "metadata.json", "result.json", "status.json", "flow_jobs.json", "subtitle.ass", "subtitle_cues.json",
              "overrides.json"}


def _type_ok(sec, key, val):
    default = config.DEFAULTS.get(sec, {}).get(key)
    if isinstance(default, bool):
        return isinstance(val, bool)
    if isinstance(default, (int, float)):
        return isinstance(val, (int, float)) and not isinstance(val, bool)
    return isinstance(val, str)


def validate_overrides(ov):
    if not isinstance(ov, dict):
        raise HTTPException(422, "config phải là object")
    for sec, vals in ov.items():
        if sec not in ALLOWED:
            raise HTTPException(422, f"mục '{sec}' không được ghi đè (cho phép: {sorted(ALLOWED)})")
        if not isinstance(vals, dict):
            raise HTTPException(422, f"config.{sec} phải là object")
        for k, v in vals.items():
            if k not in ALLOWED[sec]:
                raise HTTPException(422, f"khoá '{sec}.{k}' không được ghi đè (cho phép: {sorted(ALLOWED[sec])})")
            if not _type_ok(sec, k, v):
                raise HTTPException(422, f"'{sec}.{k}' sai kiểu dữ liệu")
            if (sec, k) in ENUMS and v not in ENUMS[(sec, k)]:
                raise HTTPException(422, f"'{sec}.{k}' phải là một trong {sorted(ENUMS[(sec, k)])}")


def build_cfg(overrides):
    cfg = config.load()  # đọc config.toml MỖI task: sửa file là có hiệu lực từ task kế tiếp, khỏi khởi động lại
    for sec, vals in (overrides or {}).items():
        cfg[sec].update(vals)
    return cfg


class TaskIn(BaseModel):
    task_id: Optional[str] = None
    brief: dict
    stop_at: Optional[str] = None
    config: dict = Field(default_factory=dict)


class RerunIn(BaseModel):
    from_stage: str
    stop_at: Optional[str] = None
    config: Optional[dict] = None


class ImportIn(BaseModel):
    kind: Optional[str] = None
    rows: list[dict]


class CheckIn(BaseModel):
    """Kiểm tra kịch bản ĐỒNG BỘ, không tạo task, không ghi file, không tốn credit (dùng cho n8n)."""
    segments: list[dict]                                   # [{"text": "..."}]
    claims: list[dict] = Field(default_factory=list)      # tuỳ chọn: {id, text, source_id, health}
    sources: list[dict] = Field(default_factory=list)     # tuỳ chọn: {id, title, url}
    health: bool = False
    history: list[dict] = Field(default_factory=list)     # kịch bản đã làm trước đó: {id, text, sources?}
    require_new_sources: bool = False                      # True: bắt buộc có nguồn mới so với history
    update_of: Optional[str] = None


class ScriptIn(BaseModel):
    title: str = ""
    segments: list[dict]
    claims: list[dict] = Field(default_factory=list)


class Runner:
    """Hàng đợi một worker: task chạy lần lượt."""

    def __init__(self):
        self.q = queue.Queue()

    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while True:
            job = self.q.get()
            try:
                job()
            except Exception as e:  # noqa: BLE001  (run_pipeline đã bắt lỗi stage; đây là lưới an toàn)
                print(f"[runner] job lỗi: {e!r}")


def normalized(task):
    st = task.read("status.json", {})
    res = task.read("result.json")
    s = st.get("state")
    state = s if s in ACTIVE else (res.get("state") if res else s)
    return {"task_id": task.id, "state": state, "stage": st.get("stage"), "status": st, "result": res}


def create_app(token=None, start_worker=True):
    token = token or os.environ.get("ENGINE_TOKEN", "")
    if not token:
        raise RuntimeError("Phải đặt ENGINE_TOKEN (mật khẩu Bearer) trước khi chạy dịch vụ")
    app = FastAPI(title="content-engine", version="1")
    runner = Runner()
    app.state.runner = runner

    def auth(authorization: Optional[str] = Header(None)):
        if not authorization or not authorization.lower().startswith("bearer ") or \
                not hmac.compare_digest(authorization[7:].strip(), token):
            raise HTTPException(401, "thiếu hoặc sai Bearer token")

    def get_task(task_id):
        if not ID_RE.match(task_id):
            raise HTTPException(422, "task_id không hợp lệ")
        t = Task(task_id, create=False)
        if not t.dir.exists():
            raise HTTPException(404, f"không có task '{task_id}'")
        return t

    def queue_run(task, brief, cfg, stop_at, resume):
        task.set_status("queue", "queued")
        runner.q.put(lambda: pipeline.run_pipeline(task.id, brief, cfg, stop_at, resume))

    def check_stage(s):
        if s is not None and s not in pipeline.STAGES:
            raise HTTPException(422, f"stage không hợp lệ: {s}. Hợp lệ: {pipeline.STAGES}")

    # đánh dấu task đang dở khi dịch vụ khởi động lại (tiến trình cũ đã chết)
    root = config.ROOT / "storage" / "tasks"
    if root.exists():
        for d in root.iterdir():
            if d.is_dir() and ID_RE.match(d.name):
                t = Task(d.name, create=False)
                if t.read("status.json", {}).get("state") in ACTIVE:
                    t.set_status("recovery", "interrupted", note="dịch vụ khởi động lại khi task đang chạy; dùng /rerun")
    if start_worker:
        runner.start()

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.post("/tasks", status_code=202, dependencies=[Depends(auth)])
    def create_task(body: TaskIn):
        check_stage(body.stop_at)
        validate_overrides(body.config)
        tid = body.task_id or re.sub(r"[^A-Za-z0-9_.-]", "-", f"{body.brief.get('id', 'task')}-{int(time.time())}")[:64]
        if not ID_RE.match(tid):
            raise HTTPException(422, "task_id không hợp lệ")
        if (root / tid).exists():
            raise HTTPException(409, f"task '{tid}' đã tồn tại; dùng POST /tasks/{tid}/rerun")
        task = Task(tid)
        task.write("brief.json", body.brief)
        task.write("overrides.json", body.config)
        queue_run(task, body.brief, build_cfg(body.config), body.stop_at, resume=False)
        return {"task_id": tid, "state": "queued"}

    @app.get("/tasks", dependencies=[Depends(auth)])
    def list_tasks(limit: int = Query(30, ge=1, le=200)):
        dirs = sorted([d for d in root.iterdir() if d.is_dir() and ID_RE.match(d.name)] if root.exists() else [],
                      key=lambda d: d.stat().st_mtime, reverse=True)[:limit]
        return [{k: v for k, v in normalized(Task(d.name, create=False)).items() if k in ("task_id", "state", "stage")}
                for d in dirs]

    @app.get("/tasks/{task_id}", dependencies=[Depends(auth)])
    def task_status(task_id: str):
        return normalized(get_task(task_id))

    @app.get("/tasks/{task_id}/files/{name}", dependencies=[Depends(auth)])
    def task_file(task_id: str, name: str):
        t = get_task(task_id)
        if name not in VIEW_FILES or not t.exists(name):
            raise HTTPException(404, "không có file này")
        return FileResponse(t.p(name))

    @app.get("/tasks/{task_id}/video", dependencies=[Depends(auth)])
    def task_video(task_id: str):
        t = get_task(task_id)
        if not t.exists("final.mp4"):
            raise HTTPException(404, "video chưa render xong")
        return FileResponse(t.p("final.mp4"), media_type="video/mp4", filename=f"{task_id}.mp4")

    @app.put("/tasks/{task_id}/script", dependencies=[Depends(auth)])
    def edit_script(task_id: str, body: ScriptIn):
        """Người duyệt sửa kịch bản; sau đó gọi /rerun từ 'compliance' để kiểm tra lại."""
        t = get_task(task_id)
        if normalized(t)["state"] in ACTIVE:
            raise HTTPException(409, "task đang chạy")
        try:
            script = scriptmod.normalize(body.model_dump())
        except StageError as e:
            raise HTTPException(422, str(e)) from e
        t.write("script.json", script)
        return {"ok": True, "segments": len(script["segments"]), "next": f"POST /tasks/{task_id}/rerun {{from_stage: 'compliance'}}"}

    @app.post("/tasks/{task_id}/rerun", status_code=202, dependencies=[Depends(auth)])
    def rerun(task_id: str, body: RerunIn):
        check_stage(body.from_stage)
        check_stage(body.stop_at)
        t = get_task(task_id)
        if normalized(t)["state"] in ACTIVE:
            raise HTTPException(409, "task đang chạy hoặc đang chờ")
        if t.exists("approval.json"):
            raise HTTPException(409, "task đã duyệt và ghi vào sổ; hãy tạo task mới")
        ov = t.read("overrides.json", {})
        if body.config is not None:
            validate_overrides(body.config)
            for sec, vals in body.config.items():
                ov.setdefault(sec, {}).update(vals)
            t.write("overrides.json", ov)
        brief = t.read("brief.json")
        pipeline.invalidate_from(t, body.from_stage)
        queue_run(t, brief, build_cfg(ov), body.stop_at, resume=True)
        return {"task_id": task_id, "state": "queued", "from_stage": body.from_stage, "overrides": ov}

    @app.post("/tasks/{task_id}/approve", dependencies=[Depends(auth)])
    def approve(task_id: str):
        t = get_task(task_id)
        try:
            return pipeline.approve(t.id, config.load())
        except StageError as e:
            raise HTTPException(409, str(e)) from e

    @app.get("/plan", dependencies=[Depends(auth)])
    def plan(market: Optional[str] = Query(None, pattern="^(VN|US)$")):
        return planner.candidates(market=market)

    @app.post("/import", dependencies=[Depends(auth)])
    def import_rows(body: ImportIn):
        try:
            return importers.import_rows(body.rows, body.kind)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e

    @app.get("/ledger", dependencies=[Depends(auth)])
    def get_ledger():
        return [{k: e.get(k) for k in ("id", "task", "node", "title", "sources")} for e in ledger.load()]

    @app.post("/check", dependencies=[Depends(auth)])
    def check_script_now(body: CheckIn):
        """Cổng tuân thủ + chống lặp chạy riêng lẻ. Không đụng state/, storage/ hay sổ video đã đăng."""
        segs = [{k: v for k, v in sg.items() if k in ("text", "claim_ids", "visual_hint")} for sg in body.segments]
        try:
            script = scriptmod.normalize({"segments": segs, "claims": body.claims})
        except StageError as e:
            raise HTTPException(422, str(e)) from e
        brief = {"sources": body.sources, "health": body.health,
                 # không đòi "nguồn mới" nếu người gọi không yêu cầu (video bếp không có URL nguồn)
                 "update_of": body.update_of or (None if body.require_new_sources else "(không áp dụng)")}
        entries = [{"id": str(h.get("id", f"h{i}")), "text": str(h.get("text", "")),
                    "sources": list(h.get("sources", []))} for i, h in enumerate(body.history)]
        res = compliance.check_script(script, brief, config.load(), entries=entries)
        problems = [f"[{b.get('where', '?')}] {b.get('reason') or b.get('rule') or b.get('match') or b}" for b in res["blocked"]]
        notes = [f"[{r.get('where', '?')}] {r.get('reason') or r.get('rule') or r.get('match') or r}" for r in res["review"]]
        res["feedback"] = ("; ".join(problems) if problems else "")
        res["review_notes"] = notes
        return res

    return app
