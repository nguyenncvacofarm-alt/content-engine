"""Adapter flowbridge: engine -> server flowbridge (hàng đợi SQLite + extension Chrome) -> Google Flow.

Giao diện engine cần:
    generate_clip(prompt, out_path, seconds, aspect) -> ghi MỘT clip mp4 vào out_path, hoặc ném lỗi.

Cách nối (khớp API server flowbridge, bản radar):
    GET  /api/health              (không cần khoá)  -> extension đã kết nối chưa, hàng đợi có đang PAUSE không
    POST /api/create-task         (x-api-key)       -> {prompt, settings, force, meta}; trả task_id, status, video_url
    GET  /api/status/{id}         (x-api-key)       -> PENDING | PROCESSING | SUCCESS | FAILED
    GET  /files/<tên file>        (không cần khoá)  -> mp4 hoặc ảnh (webp/png/jpg)
Kết quả là ẢNH (chế độ "Hình ảnh") thì đổi thành clip mp4 có zoom chậm bằng FFmpeg.

BẢO VỆ CREDIT (mỗi lần Flow bấm tạo là tốn lượt): mọi lỗi sau khi đã gửi lệnh đều ném FlowNoRetry,
engine KHÔNG tự thử lại. Muốn thử lại thì kiểm tra lịch sử Flow rồi chạy lại: cùng prompt sẽ trúng cache
của server (không tốn thêm) hoặc nhận lại task đang chạy.

Cấu hình ([flowbridge] trong config.toml; khoá API chỉ lấy từ biến môi trường, KHÔNG ghi vào file):
    url         mặc định "http://host.docker.internal:8102"   (hoặc biến môi trường FLOWBRIDGE_URL)
    mode        "video" (mặc định) | "image"
    settings_video  mặc định ["Video", "{aspect}", "x1"]
    settings_image  mặc định ["Hình ảnh", "{aspect}", "x1"]
    timeout_s   mặc định 1200 (tổng thời gian chờ MỘT clip)   poll_s  mặc định 5
    FLOWBRIDGE_API_KEY (biến môi trường, bắt buộc)"""
import os
import shutil
import time
from pathlib import Path
from urllib.parse import urlparse

from ..util import StageError, run

DEFAULT_URL = "http://host.docker.internal:8102"
IMG_EXTS = {".webp", ".png", ".jpg", ".jpeg"}
MIN_BYTES = 20_000          # khớp ngưỡng của server: nhỏ hơn thì coi là tải hỏng


class FlowNoRetry(StageError):
    """Lỗi mà engine KHÔNG được tự thử lại (có thể đã tốn credit hoặc cần người xử lý)."""


class FlowBridge:
    def __init__(self, cfg):
        self.cfg = cfg
        self.base = (os.environ.get("FLOWBRIDGE_URL") or cfg.get("url") or DEFAULT_URL).rstrip("/")
        self.key = os.environ.get("FLOWBRIDGE_API_KEY", "")
        if not self.key:
            raise StageError("thiếu FLOWBRIDGE_API_KEY: thêm vào deploy/.env rồi chạy `docker compose up -d`")
        self.mode = cfg.get("mode", "video")
        if self.mode not in ("video", "image"):
            raise StageError(f"[flowbridge] mode phải là \"video\" hoặc \"image\", đang là {self.mode!r}")
        self.timeout_s = float(cfg.get("timeout_s", 1200))
        self.poll_s = float(cfg.get("poll_s", 5))

    # ---- HTTP -------------------------------------------------------------------------------
    def _req(self, method, path, **kw):
        import requests
        kw.setdefault("timeout", 20)
        headers = kw.pop("headers", {})
        if path.startswith("/api/") and path != "/api/health":
            headers["x-api-key"] = self.key
        return requests.request(method, self.base + path, headers=headers, **kw)

    def _check_health(self):
        import requests
        try:
            h = self._req("GET", "/api/health").json()
        except (requests.RequestException, ValueError) as e:
            raise FlowNoRetry(f"không kết nối được flowbridge tại {self.base} ({e}). "
                              "Container flowbridge có đang chạy không?") from e
        if not h.get("extension_connected"):
            raise FlowNoRetry("flowbridge chưa có Chrome/extension kết nối: mở noVNC kiểm tra tab Flow đã đăng nhập chưa")
        if h.get("paused"):
            raise FlowNoRetry(f"hàng đợi flowbridge đang PAUSE ({h['paused']}): xử lý tay qua noVNC rồi POST /api/resume")
        if int(h.get("spent_today", 0)) + int(h.get("queued", 0)) >= int(h.get("daily_limit", 10 ** 9)):
            raise FlowNoRetry("đã hết hạn mức DAILY_LIMIT của flowbridge hôm nay")

    def _settings(self, aspect):
        key = "settings_image" if self.mode == "image" else "settings_video"
        default = ["Hình ảnh", "{aspect}", "x1"] if self.mode == "image" else ["Video", "{aspect}", "x1"]
        return [str(s).replace("{aspect}", aspect) for s in self.cfg.get(key, default)]

    # ---- Luồng chính -------------------------------------------------------------------------
    def generate_clip(self, prompt, out_path, seconds, aspect):  # -> out_path
        import requests
        out_path = Path(out_path)
        self._check_health()
        try:
            r = self._req("POST", "/api/create-task", json={
                "prompt": prompt, "settings": self._settings(aspect), "force": False,
                "meta": {"source": "content-engine"}})
        except requests.RequestException as e:
            raise FlowNoRetry(f"gửi lệnh tới flowbridge lỗi: {e}") from e
        if r.status_code == 401:
            raise FlowNoRetry("flowbridge từ chối khoá API (sai FLOWBRIDGE_API_KEY?)")
        if r.status_code == 429:
            raise FlowNoRetry("flowbridge báo đã hết hạn mức DAILY_LIMIT hôm nay")
        if r.status_code >= 300:
            raise FlowNoRetry(f"flowbridge trả HTTP {r.status_code}: {r.text[:200]}")
        task = r.json()
        tid = task["task_id"]

        deadline, errors = time.time() + self.timeout_s, 0
        while task["status"] != "SUCCESS":
            if task["status"] == "FAILED":
                raise FlowNoRetry(f"Flow lỗi {task.get('error_code')}: {task.get('error')}. "
                                  f"Kiểm tra lịch sử Flow trước khi thử lại (task {tid})")
            if time.time() > deadline:
                raise FlowNoRetry(f"quá {int(self.timeout_s)}s mà task {tid} chưa xong; chạy lại sau để nhận kết quả "
                                  "(không tốn thêm credit)")
            time.sleep(self.poll_s)
            try:
                task = self._req("GET", f"/api/status/{tid}").json()
                errors = 0
            except (requests.RequestException, ValueError):
                errors += 1
                if errors >= 6:
                    raise FlowNoRetry(f"mất kết nối flowbridge khi chờ task {tid}")
                continue
            if task["status"] == "PENDING":       # chưa được gửi đi: nếu hàng đợi PAUSE thì dừng sớm
                try:
                    h = self._req("GET", "/api/health").json()
                except (requests.RequestException, ValueError):
                    continue
                if h.get("paused"):
                    raise FlowNoRetry(f"hàng đợi flowbridge PAUSE khi chờ task {tid} ({h['paused']})")
        return self._fetch(task, out_path, seconds, aspect)

    # ---- Tải và chuẩn hoá về mp4 ----------------------------------------------------------------
    def _fetch(self, task, out_path, seconds, aspect):
        import requests
        name = Path(urlparse(task.get("video_url") or "").path).name
        if not name:
            raise FlowNoRetry(f"task {task['task_id']} thành công nhưng không có link file")
        ext = Path(name).suffix.lower() or ".mp4"
        tmp = out_path.with_name(out_path.stem + ".dl" + ext)
        try:                                # dựng link từ địa chỉ engine gọi được, không tin PUBLIC_BASE của server
            with self._req("GET", f"/files/{name}", stream=True, timeout=120) as r:
                if r.status_code != 200:
                    raise FlowNoRetry(f"tải {name} lỗi HTTP {r.status_code}")
                with open(tmp, "wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        f.write(chunk)
        except requests.RequestException as e:
            tmp.unlink(missing_ok=True)
            raise FlowNoRetry(f"tải {name} lỗi: {e}") from e
        if tmp.stat().st_size < MIN_BYTES:
            tmp.unlink(missing_ok=True)
            raise FlowNoRetry(f"file {name} quá nhỏ, có thể tải hỏng")
        if ext in IMG_EXTS:
            try:
                self._image_to_clip(tmp, out_path, seconds, aspect)
            finally:
                tmp.unlink(missing_ok=True)
        else:
            shutil.move(str(tmp), str(out_path))
        return out_path

    @staticmethod
    def _size(aspect):
        try:
            w, h = [int(x) for x in str(aspect).split(":")]
        except ValueError:
            w, h = 9, 16
        W = 1080
        return W, int(round(W * h / w / 2)) * 2

    def _image_to_clip(self, img, out_path, seconds, aspect, fps=30):
        """Ảnh -> clip có zoom chậm vào giữa (Ken Burns nhẹ), đúng khung hình dọc của engine."""
        W, H = self._size(aspect)
        frames = max(1, int(float(seconds) * fps))
        vf = (f"scale={2 * W}:{2 * H}:force_original_aspect_ratio=increase,crop={2 * W}:{2 * H},"
              f"zoompan=z='min(zoom+0.0006,1.12)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
              f"d={frames}:s={W}x{H}:fps={fps},format=yuv420p")
        run(["ffmpeg", "-y", "-i", str(img), "-vf", vf, "-frames:v", str(frames),
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(out_path)])


def get(cfg):
    return FlowBridge(cfg["flowbridge"])
