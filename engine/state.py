"""Thư mục task + trạng thái từng stage (học từ Turbo: storage/tasks/<id>/...)."""
import json
import time
from pathlib import Path

from . import config
from .util import read_json, write_json


class Task:
    def __init__(self, task_id, root=None, create=True):
        self.id = task_id
        self.root = Path(root or config.ROOT)
        self.dir = self.root / "storage" / "tasks" / task_id
        if create:
            self.dir.mkdir(parents=True, exist_ok=True)

    def p(self, name):
        return self.dir / name

    def exists(self, name):
        return self.p(name).exists()

    def read(self, name, default=None):
        return read_json(self.p(name), default)

    def write(self, name, obj):
        write_json(self.p(name), obj)

    def set_status(self, stage, state, **extra):
        st = self.read("status.json", {"history": []})
        st.update({"stage": stage, "state": state, "updated": time.strftime("%Y-%m-%dT%H:%M:%S"), **extra})
        st["history"].append({"stage": stage, "state": state, "t": st["updated"], **({"note": extra["note"]} if "note" in extra else {})})
        self.write("status.json", st)
        return st

    def emit_result(self, payload):
        """Một dòng máy đọc được cho n8n/agent: RESULT_JSON: {...}"""
        self.write("result.json", payload)
        print("RESULT_JSON: " + json.dumps(payload, ensure_ascii=False))
