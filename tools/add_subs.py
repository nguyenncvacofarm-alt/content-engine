#!/usr/bin/env python3
"""Vẽ PHỤ ĐỀ theo lời đọc + CHỮ TỪ KHOÁ (on_screen) lên video đã ghép. Chạy trên máy VPS, không cần Docker.

Đọc một JSON từ stdin, in ĐÚNG MỘT dòng JSON kết quả (cùng kiểu với compose_cli.py), luôn thoát mã 0:
  vào : {"file": "/.../compose_X.mp4", "width": 720, "height": 1280,
         "scenes": [{"duration": 4, "voiceover": "...", "on_screen": "..."}, ...],
         "subtitles": true, "headline": true, "font": "DejaVu Sans"}      (các trường sau "scenes" là tuỳ chọn)
  ra  : {"status": "SUCCESS", "file": "/.../compose_X_subs.mp4", "warnings": [...]}
        {"status": "FAILED", "error_code": "...", "error": "..."}        (khi đó giữ nguyên file gốc, không mất gì)
Chữ luôn được chuẩn hoá NFC (tránh lệch dấu tiếng Việt). Âm thanh được giữ nguyên (copy), chỉ mã hoá lại hình."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from engine.subtitle import ass_time, split_chunks  # noqa: E402  (chia câu đã được test của engine)

FONT_DIRS = [str(ROOT / "assets" / "fonts"), "/usr/share/fonts/truetype/dejavu"]


class Fail(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code, self.msg = code, msg


def nfc(s):
    return unicodedata.normalize("NFC", str(s or "")).strip()


def esc(s):
    return s.replace("\\", "/").replace("{", "(").replace("}", ")")


def balanced_lines(text, max_one_line=16):
    """Tiêu đề ngắn: <= max_one_line ký tự thì một dòng, dài hơn thì tách 2 dòng CÂN NHAU (không để chữ lẻ)."""
    words = text.split()
    if len(text) <= max_one_line or len(words) < 2:
        return [text]
    best = min(range(1, len(words)), key=lambda i: max(len(" ".join(words[:i])), len(" ".join(words[i:]))))
    return [" ".join(words[:best]), " ".join(words[best:])]


# Kiểu hiển thị. Màu ASS là &HAABBGGRR (AA=00 đặc, FF trong suốt). Kích thước là tỉ lệ theo chiều cao video.
# BorderStyle 3 = nền hộp (màu hộp lấy từ OutlineColour). Font Be Vietnam Pro nằm trong assets/fonts.
PRESETS = {
    "classic": dict(
        wrap=26, needs=(),
        sub=dict(font="DejaVu Sans", bold=-1, size=0.0323, bs=1, outline=0.0021, shadow=1, color="&H00FFFFFF", box="&H00000000"),
        head=dict(font="DejaVu Sans", bold=-1, size=0.0404, bs=1, outline=0.0031, shadow=2, color="&H0000E1FF", box="&H00000000"),
        pop=False),
    "box": dict(
        wrap=24, needs=("BeVietnamPro-Bold.ttf", "BeVietnamPro-ExtraBold.ttf"),
        sub=dict(font="Be Vietnam Pro", bold=-1, size=0.0345, bs=3, outline=0.0100, shadow=0, color="&H00FFFFFF", box="&H55000000"),
        head=dict(font="Be Vietnam Pro ExtraBold", bold=0, size=0.0440, bs=3, outline=0.0120, shadow=0, color="&H00182535", box="&H0000D7FF"),
        pop=False),
    "bold": dict(
        wrap=22, needs=("BeVietnamPro-ExtraBold.ttf", "BeVietnamPro-Black.ttf"),
        sub=dict(font="Be Vietnam Pro ExtraBold", bold=0, size=0.0400, bs=1, outline=0.0065, shadow=2, color="&H00FFFFFF", box="&H00000000"),
        head=dict(font="Be Vietnam Pro Black", bold=0, size=0.0540, bs=1, outline=0.0085, shadow=3, color="&H0000E1FF", box="&H00000000"),
        pop=True),
    # tiêu đề dạng nhãn vàng (kiểu box) + phụ đề chữ to viền dày (kiểu bold)
    "mix": dict(
        wrap=22, needs=("BeVietnamPro-ExtraBold.ttf", "BeVietnamPro-Bold.ttf"),
        sub=dict(font="Be Vietnam Pro ExtraBold", bold=0, size=0.0400, bs=1, outline=0.0065, shadow=2, color="&H00FFFFFF", box="&H00000000"),
        head=dict(font="Be Vietnam Pro ExtraBold", bold=0, size=0.0440, bs=3, outline=0.0120, shadow=0, color="&H00182535", box="&H0000D7FF"),
        pop=True),
}


DEFAULT_STYLE = "mix"


def pick_preset(name):
    """Trả (tên thật dùng, preset, cảnh báo). Thiếu file font của kiểu được chọn thì lùi về 'classic' kèm cảnh báo."""
    name = name if name in PRESETS else DEFAULT_STYLE
    missing = [f for f in PRESETS[name]["needs"] if not (ROOT / "assets" / "fonts" / f).is_file()]
    if missing:
        return "classic", PRESETS["classic"], f"thiếu font {', '.join(missing)} trong assets/fonts: dùng kiểu classic"
    return name, PRESETS[name], None


def _style(name, st, W, H, mv, side):
    px = lambda v: max(1, round(H * v)) if v else 0
    return (f"Style: {name},{st['font']},{px(st['size'])},{st['color']},&H000000FF,"
            f"{st['box'] if st['bs'] == 3 else '&H00000000'},&H64000000,{st['bold']},0,0,0,100,100,0,0,{st['bs']},"
            f"{px(st['outline'])},{st['shadow']},{2 if name == 'Sub' else 8},{side},{side},{mv},1")


def build_ass(spec, total):
    """Trả (nội dung .ass, số cue). Thời lượng cảnh danh nghĩa được co giãn cho khớp tổng thời lượng video thật."""
    W, H = int(spec.get("width", 720)), int(spec.get("height", 1280))
    scenes = spec["scenes"]
    nominal = [max(0.5, float(s.get("duration") or 0)) for s in scenes]
    k = total / sum(nominal)
    _, pr, _ = pick_preset(spec.get("style"))
    wrap = int(spec.get("wrap_chars") or pr["wrap"])
    mv = int(spec.get("margin_v") or round(H * 0.135))
    hm, side = int(round(H * 0.14)), int(W * 0.035)
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
{_style("Sub", pr["sub"], W, H, mv, side)}
{_style("Head", pr["head"], W, H, hm, side)}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    pop = r"{\fad(70,70)\fscx90\fscy90\t(0,140,\fscx100\fscy100)}" if pr["pop"] else ""
    lines, t0 = [], 0.0
    for sc, nd in zip(scenes, nominal):
        dur = nd * k
        vo, head_txt = nfc(sc.get("voiceover")), nfc(sc.get("on_screen"))
        if spec.get("headline", True) and head_txt:
            htxt = "\\N".join(balanced_lines(esc(head_txt)))
            lines.append(f"Dialogue: 1,{ass_time(t0 + 0.05)},{ass_time(t0 + dur - 0.05)},Head,,0,0,0,,{{\\fad(150,150)}}{htxt}")
        if spec.get("subtitles", True) and vo:
            chunks = split_chunks(vo, wrap)
            total_chars = sum(len(c) for c in chunks) or 1
            a, b = t0 + 0.10, t0 + dur - 0.15          # chừa chút đầu/cuối cảnh cho giọng vào và ra
            t = a
            for c in chunks:
                d = (b - a) * len(c) / total_chars
                txt = "\\N".join(balanced_lines(esc(c), wrap))
                lines.append(f"Dialogue: 0,{ass_time(t)},{ass_time(t + d)},Sub,,0,0,0,,{pop}{txt}")
                t += d
        t0 += dur
    return head + "\n".join(lines) + "\n", len(lines)


def probe_duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        raise Fail("PROBE", "không đọc được thời lượng video: " + (r.stderr or r.stdout)[:200])


def font_warning(font):
    try:
        out = subprocess.run(["fc-match", font, "family"], capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        return None
    return None if out.split(",")[0].lower() == font.lower() else f"font '{font}' không có, hệ thống sẽ dùng '{out}'"


def run(spec):
    src = str(spec.get("file") or "")
    if not src or not os.path.isfile(src):
        raise Fail("NO_INPUT", "không thấy file video: %s" % src)
    if not isinstance(spec.get("scenes"), list) or not spec["scenes"]:
        raise Fail("BAD_SPEC", "thiếu scenes")
    total = probe_duration(src)
    ass, n = build_ass(spec, total)
    warnings = []
    chosen, _, w = pick_preset(spec.get("style"))
    if w:
        warnings.append(w)
    elif chosen == "classic":
        w = font_warning("DejaVu Sans")
        if w:
            warnings.append(w)
    if n == 0:
        raise Fail("NOTHING_TO_DRAW", "không có chữ nào để vẽ")
    stem = re.sub(r"\.mp4$", "", src)
    out = spec.get("out") or stem + "_subs.mp4"
    fonts = next((d for d in FONT_DIRS if Path(d).is_dir() and any(Path(d).glob("*.[to]tf"))), None)
    with tempfile.TemporaryDirectory(prefix="subs_") as tmp:
        Path(tmp, "subs.ass").write_text(ass, encoding="utf-8")
        flt = "ass=subs.ass" + (f":fontsdir={fonts}" if fonts else "")
        tmp_out = os.path.join(tmp, "out.mp4")
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-vf", flt, "-c:v", "libx264",
                            "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "copy",
                            "-movflags", "+faststart", tmp_out], cwd=tmp, capture_output=True, text=True, timeout=600)
        if r.returncode or not os.path.isfile(tmp_out) or os.path.getsize(tmp_out) < 10_000:
            raise Fail("FFMPEG", (r.stderr or "ffmpeg không tạo được file")[-400:])
        d2 = probe_duration(tmp_out)
        if abs(d2 - total) > 0.5:
            raise Fail("DURATION_MISMATCH", f"thời lượng lệch: gốc {total:.2f}s, mới {d2:.2f}s")
        shutil.move(tmp_out, out)
    return {"status": "SUCCESS", "file": out, "cues": n, "duration_s": round(d2, 2), "warnings": warnings,
            "error_code": None, "error": None}


def main():
    try:
        spec = json.loads(sys.stdin.read())
        print(json.dumps(run(spec), ensure_ascii=False))
    except Fail as e:
        print(json.dumps({"status": "FAILED", "error_code": e.code, "error": e.msg, "file": None}, ensure_ascii=False))
    except Exception as e:  # noqa: BLE001  (script phụ: không bao giờ làm sập dây chuyền)
        print(json.dumps({"status": "FAILED", "error_code": "UNEXPECTED", "error": str(e)[:300], "file": None}, ensure_ascii=False))


if __name__ == "__main__":
    main()
