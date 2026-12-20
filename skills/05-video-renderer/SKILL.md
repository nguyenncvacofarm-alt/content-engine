---
name: video-renderer
description: Render video dọc 1080x1920 bằng FFmpeg từ asset đã có - chuẩn hoá clip, nền mờ, phụ đề ASS, trộn giọng và nhạc nền. Dùng khi cần render lại, đổi font/cỡ chữ/âm lượng nhạc, sửa lỗi ffmpeg, hoặc video ra sai độ dài/sai khung hình.
---

# Render (FFmpeg trực tiếp)

Stage `render`: mỗi đoạn → các clip ≤ `max_clip_seconds`, chuẩn hoá về WxH (tỷ lệ gần thì crop phủ kín, lệch thì **nền mờ** thay viền đen) → nối bằng concat demuxer (copy, không encode lại) → một lượt encode cuối gồm phụ đề ASS + giọng + nhạc.

## Tham số (`config.toml [render]`)
`font` (phải có dấu tiếng Việt; thêm file vào `assets/fonts/`), `font_size`, `wrap_chars`, `margin_v` (chừa vùng UI), `voice_volume`, `bgm_volume`, `bgm_fade_seconds`, `crf`.
Nhạc nền: bỏ file mp3/wav vào `assets/bgm/` (chỉ dùng nhạc bạn có quyền sử dụng); không có file thì không mix nhạc.

## Gỡ lỗi
`status.json` cho biết stage nào lỗi; lỗi ffmpeg nằm trong `error`. Chạy lại không tốn công cũ: engine bỏ qua stage đã có artifact (`--no-resume` để ép chạy lại).
Kiểm tra nhanh: `ffprobe storage/tasks/<id>/final.mp4` phải 1080x1920, độ dài ≈ `audio.json.total`.
