---
name: script-writer
description: Viết kịch bản video ngắn tiếng Việt từ một brief đã có nguồn, ra JSON theo từng đoạn kèm danh sách khẳng định và nguồn. Dùng khi cần viết/sửa kịch bản, hook, lời đọc cho TikTok/Shorts/Reels, hoặc khi stage script của pipeline lỗi hoặc ra kịch bản kém.
---

# Viết kịch bản

Chạy: `python cli.py run brief.json --task-id <id> --stop-at compliance` (viết rồi qua cổng, dừng trước khi tốn tài nguyên render).
Đầu ra: `storage/tasks/<id>/script.json` = `{title, segments[{id,text,claim_ids,visual_hint}], claims[{id,text,source_id,evidence_level,health}]}`.

## Quy tắc nội dung
- Cấu trúc: hook cụ thể → 2-4 ý → giới hạn của bằng chứng → kết ngắn. Không mở đầu kiểu "chào mừng".
- Văn nói thuần để TTS đọc: không markdown, không emoji, không nhãn người đọc, không ký hiệu khó đọc. Giữ tên khoa học trong ngoặc.
- Mọi khẳng định sức khỏe vào `claims` với `source_id` có thật; nêu mức bằng chứng (`human|animal|in_vitro|review`) và nói đúng mức đó trong lời đọc.
- Không hứa chữa bệnh, không bảo bỏ/thay thuốc, không xưng bác sĩ/chuyên gia.
- `visual_hint`: 1-3 từ tiếng Anh, mô tả cảnh quay, không có người thật/bệnh nhân.

## Nếu script bị chặn
Đọc `compliance.json` → sửa đúng đoạn bị nêu, đừng đổi từ để lách blocklist: cách diễn đạt phải đổi về bản chất (ví dụ "chứng minh" → "một số nghiên cứu trên tế bào gợi ý").
Brief có trường `script` thì engine dùng luôn script đó và bỏ qua LLM.
