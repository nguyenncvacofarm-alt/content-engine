"""Adapter TTS. Mọi provider trả về đường dẫn file audio; stage `audio` chuẩn hoá sang wav và đo thời lượng.

  stub   : tạo im lặng theo độ dài chữ — chỉ để chạy thử pipeline (đã kiểm thử).
  edge   : edge-tts (miễn phí). CHƯA kiểm thử ở đây vì không có mạng.
  http   : POST JSON {"text","voice"} tới URL, nhận bytes audio. Hợp đồng GIẢ ĐỊNH (chưa xác nhận với
           gateway nào) — sửa HTTPTTS.synthesize nếu dịch vụ của bạn khác.
  vieneu : VieNeu-TTS server.py trên VPS (POST /tts form-urlencoded). Đã test với server giả lập đúng API.
"""
import asyncio
from pathlib import Path

from ..util import StageError, run


class StubTTS:
    ext = "wav"

    def synthesize(self, text, out):
        seconds = max(1.5, len(text) / 14.0)
        run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono",
             "-t", f"{seconds:.2f}", "-c:a", "pcm_s16le", str(out)])
        return out


class EdgeTTS:
    ext = "mp3"

    def __init__(self, cfg):
        self.voice, self.rate = cfg["voice"], cfg.get("rate", "+0%")

    def synthesize(self, text, out):
        try:
            import edge_tts
        except ImportError as e:
            raise StageError("chưa cài edge-tts: pip install edge-tts") from e
        asyncio.run(edge_tts.Communicate(text, self.voice, rate=self.rate).save(str(out)))
        return out


class HTTPTTS:
    ext = "mp3"

    def __init__(self, cfg):
        if not cfg.get("url"):
            raise StageError("tts.provider=http cần tts.url")
        self.cfg = cfg

    def synthesize(self, text, out):
        import requests
        headers = {"Authorization": f"Bearer {self.cfg['token']}"} if self.cfg.get("token") else {}
        r = requests.post(self.cfg["url"], json={"text": text, "voice": self.cfg["voice"]},
                          headers=headers, timeout=120)
        if r.status_code != 200 or not r.content:
            raise StageError(f"TTS HTTP lỗi {r.status_code}: {r.text[:200]}")
        Path(out).write_bytes(r.content)
        return out


def sniff_audio(body):
    """Nhận dạng định dạng audio từ vài byte đầu (server không nhất thiết đặt Content-Type đúng)."""
    if body[:4] == b"RIFF" and body[8:12] == b"WAVE":
        return "wav"
    if body[:3] == b"ID3" or (len(body) > 1 and body[0] == 0xFF and (body[1] & 0xE0) == 0xE0):
        return "mp3"
    if body[:4] == b"OggS":
        return "ogg"
    if body[:4] == b"fLaC":
        return "flac"
    return None


class VieNeuTTS:
    """VieNeu-TTS server.py (FastAPI) trên VPS. Hợp đồng lấy từ /openapi.json của chính server:
         POST /tts  (application/x-www-form-urlencoded)  text (bắt buộc), voice (tuỳ chọn)
         GET  /voices   GET /health
       ĐÃ XÁC NHẬN bằng curl trên server thật (2026-12-14): /tts trả audio/wav, PCM 16-bit mono 48 kHz
       (FileResponse, mỗi lần gọi server tạo một file .wav). Adapter vẫn nhận dạng audio theo byte đầu
       và báo lỗi kèm nội dung nếu server trả thứ khác."""
    ext = "wav"

    def __init__(self, cfg):
        self.base = (cfg.get("vieneu_url") or "http://127.0.0.1:8090").rstrip("/")
        self.voice = cfg.get("vieneu_voice") or ""
        self._checked = False

    def _check_voice(self):
        """Kiểm tra id giọng theo /voices (danh sách {label,id}); id có dấu và khoảng trắng như "Phạm Tuyên"."""
        if self._checked or not self.voice:
            return
        self._checked = True
        import requests
        try:
            r = requests.get(f"{self.base}/voices", timeout=15)
        except requests.RequestException:
            return  # /voices lỗi mạng thì để /tts tự báo
        if r.status_code != 200:
            return
        ids = None
        try:
            data = r.json()
            items = data if isinstance(data, list) else data.get("voices", [])
            ids = [v.get("id") if isinstance(v, dict) else str(v) for v in items]
        except Exception:  # noqa: BLE001
            pass
        if ids is not None and self.voice not in ids:
            raise StageError(f"giọng '{self.voice}' không có trong /voices. Hiện có: {', '.join(i for i in ids if i)[:600]}")
        if ids is None and self.voice not in r.text:
            raise StageError(f"giọng '{self.voice}' không thấy trong /voices: {r.text[:300]}")

    def voices(self):
        import requests
        return requests.get(f"{self.base}/voices", timeout=15).json()

    def synthesize(self, text, out):
        import requests
        self._check_voice()
        data = {"text": text}
        if self.voice:
            data["voice"] = self.voice
        try:
            r = requests.post(f"{self.base}/tts", data=data, timeout=300)
        except requests.RequestException as e:
            raise StageError(f"không gọi được VieNeu tại {self.base}: {e}") from e
        if r.status_code != 200:
            raise StageError(f"VieNeu /tts lỗi {r.status_code}: {r.text[:300]}")
        kind = sniff_audio(r.content)
        if not kind:
            raise StageError("VieNeu /tts không trả audio (content-type "
                             f"{r.headers.get('content-type')}): {r.content[:200]!r}")
        path = Path(out).with_suffix(f".{kind}")
        path.write_bytes(r.content)
        return path


def get(cfg):
    prov = cfg["tts"]["provider"]
    if prov == "stub":
        return StubTTS()
    if prov == "edge":
        return EdgeTTS(cfg["tts"])
    if prov == "http":
        return HTTPTTS(cfg["tts"])
    if prov == "vieneu":
        return VieNeuTTS(cfg["tts"])
    raise StageError(f"tts.provider không hợp lệ: {prov}")
