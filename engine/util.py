import json
import os
import subprocess
import threading
import time
from pathlib import Path


class StageError(Exception):
    """Lỗi có chủ đích của một stage (hiển thị gọn, không traceback)."""


def run(cmd, cwd=None):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if p.returncode != 0:
        tail = (p.stderr or p.stdout)[-1500:]
        raise StageError(f"lệnh lỗi ({cmd[0]}): {tail}")
    return p.stdout


def probe_duration(path):
    out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
               "-of", "default=nw=1:nk=1", str(path)])
    return float(out.strip())


def probe_size(path):
    out = run(["ffprobe", "-v", "error", "-select_streams", "v:0",
               "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", str(path)])
    w, h = out.strip().split("x")
    return int(w), int(h)


def read_json(path, default=None):
    p = Path(path)
    for attempt in range(3):
        if not p.exists():
            return default
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            if attempt == 2:
                raise
            time.sleep(0.05)  # lưới an toàn nếu gặp file đang được ghi bởi tiến trình khác


def write_json(path, obj):
    """Ghi NGUYÊN TỬ: ghi ra file tạm rồi đổi tên, để API đọc status.json không bao giờ thấy file ghi dở
    khi worker đang chạy (lỗi này đã gặp thật trong test)."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)
