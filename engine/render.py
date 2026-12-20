"""Render bằng FFmpeg trực tiếp (thay MoviePy của Turbo): chuẩn hoá từng clip, nối bằng concat demuxer
(không encode lại nhiều lần), nền mờ thay viền đen, một lượt encode cuối gồm phụ đề + trộn nhạc."""
import math
from pathlib import Path

from .util import StageError, probe_duration, probe_size, run


def _vf_for(sw, sh, W, H, fps):
    if abs((sw / sh) / (W / H) - 1) < 0.15:  # gần đúng tỷ lệ khung -> cắt phủ kín
        core = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"
        return f"{core},fps={fps},format=yuv420p,setsar=1"
    return (f"split=2[bg][fg];"
            f"[bg]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},gblur=sigma=30,eq=brightness=-0.08[b];"
            f"[fg]scale={W}:{H}:force_original_aspect_ratio=decrease[f];"
            f"[b][f]overlay=(W-w)/2:(H-h)/2,fps={fps},format=yuv420p,setsar=1")


def build_segment_clips(task, script, audio, materials, cfg):
    r, maxc = cfg["render"], float(cfg["materials"]["max_clip_seconds"])
    W, H, fps = r["width"], r["height"], r["fps"]
    rdir = task.p("render")
    rdir.mkdir(exist_ok=True)
    files = []
    for seg in script["segments"]:
        D = audio["segments"][seg["id"]]["duration"]
        clips = materials[seg["id"]]["clips"]
        seg_max = float(materials[seg["id"]].get("max_clip_seconds") or maxc)  # clip AI dài hơn, không cắt vụn
        n = max(1, math.ceil(D / seg_max))
        d = D / n
        for j in range(n):
            src = clips[j % len(clips)]
            sw, sh = probe_size(src)
            sdur = probe_duration(src)
            out = rdir / f"{seg['id']}_{j:02d}.mp4"
            cmd = ["ffmpeg", "-y"]
            if sdur < d + 0.1:
                cmd += ["-stream_loop", "-1"]
            else:
                cmd += ["-ss", f"{min(sdur - d, (j // len(clips)) * d):.2f}"]
            cmd += ["-i", str(src), "-t", f"{d:.3f}", "-an",
                    "-filter_complex" if "[" in _vf_for(sw, sh, W, H, fps) else "-vf",
                    _vf_for(sw, sh, W, H, fps),
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", str(r["crf"]),
                    "-pix_fmt", "yuv420p", "-r", str(fps), str(out)]
            run(cmd)
            files.append(out)
    return files


def concat_copy(files, out, list_path):
    Path(list_path).write_text("".join(f"file '{Path(f).resolve()}'\n" for f in files), encoding="utf-8")
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(list_path), "-c", "copy", str(out)])


def final_mix(task, total, cfg, bgm=None):
    r = cfg["render"]
    fonts = Path(cfg["_root"]) / "assets" / "fonts"
    fontsdir = f":fontsdir={fonts}" if any(fonts.glob("*.[to]tf")) else ""
    fc = (f"[0:v]tpad=stop_mode=clone:stop_duration=2,ass=subtitle.ass{fontsdir}[v];"
          f"[1:a]volume={r['voice_volume']}[va]")
    cmd = ["ffmpeg", "-y", "-i", "video_raw.mp4", "-i", "voice.wav"]
    if bgm:
        fade = float(r["bgm_fade_seconds"])
        cmd += ["-stream_loop", "-1", "-i", str(bgm)]
        fc += (f";[2:a]volume={r['bgm_volume']},afade=t=out:st={max(total - fade, 0):.2f}:d={fade}[ba];"
               f"[va][ba]amix=inputs=2:duration=first:normalize=0[a]")
        amap = "[a]"
    else:
        amap = "[va]"
    cmd += ["-filter_complex", fc, "-map", "[v]", "-map", amap, "-t", f"{total:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", str(r["crf"]), "-pix_fmt", "yuv420p",
            "-r", str(r["fps"]), "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "final.mp4"]
    run(cmd, cwd=str(task.dir))
    if not task.exists("final.mp4"):
        raise StageError("không tạo được final.mp4")
