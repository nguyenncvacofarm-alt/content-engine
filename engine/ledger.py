"""Sổ video đã đăng: nguồn dữ liệu duy nhất cho chống lặp. Chỉ ghi qua `cli.py approve`."""
from . import config
from .util import read_json, write_json

PATH = config.ROOT / "state" / "published.json"


def load(path=None):
    return read_json(path or PATH, [])


def add(entry, path=None):
    data = load(path)
    data = [e for e in data if e.get("id") != entry["id"]]
    data.append(entry)
    write_json(path or PATH, data)
    return data
