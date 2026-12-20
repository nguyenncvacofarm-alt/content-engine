---
name: asset-builder
description: Tạo asset cho video theo từng đoạn kịch bản - giọng đọc TTS, từ khoá tìm footage, chọn hình (Pexels hoặc flowbridge), phụ đề. Dùng khi cần chạy hoặc sửa các stage audio, terms, materials, subtitle, đổi giọng/nguồn hình, hoặc khi hình không khớp lời.
---

# Asset theo đoạn

Một đoạn = một lần TTS = một khoảng thời gian cố định → hình và phụ đề bám sát lời đọc (khác Turbo: từ khoá theo cả kịch bản + xáo trộn ngẫu nhiên).

- **TTS** (`engine/adapters/tts.py`, `config.toml [tts]`): `stub` (thử), `edge`, `vieneu` (server VieNeu trên VPS, đã có adapter), `http` (chung chung). Đổi provider không đụng logic khác.
- **Từ khoá** (`terms.json`): 1-3 từ tiếng Anh/đoạn, tả cảnh cụ thể. Không có LLM thì dùng `visual_hint`.
- **Hình** (`materials.provider`): `pexels` (cần `PEXELS_API_KEY`), `placeholder` (chỉ thử), `flowbridge` (Flow cho hình; transport chưa nối). Mỗi video Pexels chỉ dùng 1 lần/task. Loại clip < `min_side`.
- **Phụ đề**: lấy từ CHÍNH văn bản kịch bản, tối đa 2 dòng/cue — không ASR nên không sai dấu.

## Khi hình không khớp lời
Xem `terms.json` và `materials.json`; sửa `visual_hint` ở đoạn đó trong `script.json` hoặc thêm từ khoá cụ thể hơn, rồi chạy lại với `--no-resume` các stage terms/materials (xoá `terms.json`, `materials.json` rồi chạy lại).
Hình không được ám chỉ điều kịch bản không nói (ví dụ hình bệnh viện/áo blouse ngụ ý điều trị).

## flowbridge (Google Flow cho hình, VieNeu cho giọng)
Mỗi đoạn lời = 1 clip Flow; `flow_jobs.json` lưu clip đã tạo để chạy lại không tốn thêm lượt. Prompt dựng từ `visual_hint` + `config.toml [flowbridge]`
(`style`, `negative`; `enrich = true` nhờ LLM viết cảnh chi tiết). Hình y tế bị thay bằng cảnh trung tính — xem `visual_adjusted` trong `result.json`, đừng ép giữ lại.
Clip Flow dài hơn clip stock nên render dùng `clip_seconds` thay vì `max_clip_seconds`.
