"""Phụ đề = CHÍNH văn bản kịch bản (không qua ASR nên không sai dấu tiếng Việt).
Mốc thời gian lấy từ thời lượng audio của từng đoạn; trong một đoạn chia theo tỷ lệ số ký tự.
(Nếu TTS trả được word-boundary — edge-tts có — có thể nâng độ chính xác sau.)"""
import math
import re
import textwrap


def _lines(text, wrap):
    return textwrap.wrap(text, wrap) or [""]


def _balanced_split(words, k, wrap, max_lines):
    """Chia danh sách từ thành đúng k đoạn liên tiếp, mỗi đoạn vừa max_lines dòng,
    sao cho đoạn dài nhất ngắn nhất có thể (chia đều). Trả None nếu không chia được."""
    n = len(words)
    if k > n:
        return None
    seg = lambda i, j: " ".join(words[i:j])
    fits = lambda i, j: len(_lines(seg(i, j), wrap)) <= max_lines
    INF = float("inf")
    # best[g][j] = (độ dài đoạn dài nhất nhỏ nhất khi chia j từ đầu thành g đoạn, điểm cắt cuối)
    best = [[(INF, -1)] * (n + 1) for _ in range(k + 1)]
    best[0][0] = (0, -1)
    for g in range(1, k + 1):
        for j in range(g, n + 1):
            for i in range(g - 1, j):
                if best[g - 1][i][0] == INF or not fits(i, j):
                    continue
                cost = max(best[g - 1][i][0], len(seg(i, j)))
                if cost < best[g][j][0]:
                    best[g][j] = (cost, i)
    if best[k][n][0] == INF:
        return None
    cuts, j = [], n
    for g in range(k, 0, -1):
        i = best[g][j][1]
        cuts.append(seg(i, j))
        j = i
    return cuts[::-1]


def split_chunks(text, wrap, max_lines=2):
    """Tách theo câu; chỉ chia nhỏ câu dài hơn max_lines dòng, chia ĐỀU để không có mảnh vụn."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?…])\s+", text.strip()) if s.strip()]
    chunks = []
    for sent in sentences:
        n_lines = len(_lines(sent, wrap))
        if n_lines <= max_lines:
            chunks.append(sent)
            continue
        words = sent.split()
        k = math.ceil(n_lines / max_lines)
        parts = None
        while parts is None and k <= len(words):
            parts = _balanced_split(words, k, wrap, max_lines)
            k += 1
        chunks.extend(parts or [sent])
    return chunks


def ass_time(t):
    h, m, s = int(t // 3600), int(t % 3600 // 60), t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def build(script, durations, cfg):
    r = cfg["render"]
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {r['width']}
PlayResY: {r['height']}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{r['font']},{r['font_size']},&H00FFFFFF,&H000000FF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,4,1,2,60,60,{r['margin_v']},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines, cues, t0 = [], [], 0.0
    for seg in script["segments"]:
        dur = durations[seg["id"]]
        chunks = split_chunks(seg["text"], r["wrap_chars"])
        total_chars = sum(len(c) for c in chunks) or 1
        t = t0
        for c in chunks:
            d = dur * len(c) / total_chars
            text = "\\N".join(textwrap.wrap(c.replace("{", "(").replace("}", ")"), r["wrap_chars"]))
            lines.append(f"Dialogue: 0,{ass_time(t)},{ass_time(t + d)},Default,,0,0,0,,{text}")
            cues.append({"start": round(t, 2), "end": round(t + d, 2), "text": c})
            t += d
        t0 += dur
    return header + "\n".join(lines) + "\n", cues
