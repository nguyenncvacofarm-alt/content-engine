"""Adapter flowbridge: extension Chromium cầu nối n8n -> Google Flow (Veo).

Giao diện engine cần (đã chốt, đã test bằng đối tượng giả):
    generate_clip(prompt, out_path, seconds, aspect) -> ghi MỘT clip video (mp4) vào out_path, hoặc ném lỗi.
Engine chỉ lấy HÌNH; âm thanh trong clip (nếu có) bị bỏ ở bước render.

TRANSPORT THẬT CHƯA VIẾT: chưa biết n8n bắn lệnh sang extension thế nào (HTTP/WebSocket/queue),
nhận kết quả thế nào (callback/polling/file), và extension có trả TỪNG clip cảnh hay chỉ video đã ghép.
Khi có thông tin đó, chỉ cần viết lớp này; phần còn lại của engine không đổi."""
from ..util import StageError


class FlowBridge:
    def __init__(self, cfg):
        raise StageError("flowbridge chưa nối transport: cần biết n8n gọi extension thế nào và clip trả về ra sao")

    def generate_clip(self, prompt, out_path, seconds, aspect):  # -> out_path
        raise NotImplementedError


def get(cfg):
    return FlowBridge(cfg["flowbridge"])
