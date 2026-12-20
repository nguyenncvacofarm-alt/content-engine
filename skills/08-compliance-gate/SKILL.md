---
name: compliance-gate
description: Kiểm tra tuân thủ tiêu chuẩn cộng đồng và chống nội dung lặp trước khi tạo asset và trước khi đăng, cho YouTube, TikTok, Facebook, đặc biệt nội dung sức khỏe/thực phẩm bổ sung. Dùng khi review kịch bản, khi video bị chặn bởi cổng, khi cập nhật luật nền tảng, hoặc khi cần rà soát claim y tế và tiết lộ AI/affiliate.
---

# Cổng tuân thủ — 4 tầng

| Tầng | Ở đâu | Việc |
|---|---|---|
| 1. Cứng | `engine/compliance.py` (stage `compliance`, `finalize`) | blocklist claim, nguồn cho claim sức khỏe, persona chuyên gia, cờ nhãn AI, tiết lộ AI/affiliate |
| 2. LLM | `scripts/llm_review.py <task_id>` + `references/rubric.md` | phát hiện nói quá nguồn, giọng giật gân, chung chung |
| 3. Cấp kênh | `engine/similarity.py` | giống video gần đây, hay không có nguồn mới → chặn |
| 4. Người | `needs_human_review` trong kết quả | luôn bật với video sức khỏe |

## Quy trình
- `result.json`/`compliance.json` có `blocked` → sửa nội dung (xem skill 03), không sửa blocklist để cho qua.
- Chạy tầng 2 cho video sức khỏe trước khi người duyệt; đưa `issues` cho người duyệt cùng video.
- Hằng tháng: `python policies/refresh.py` — mã thoát 2 nghĩa là có trang chính sách đổi. Đọc trang gốc, cập nhật `policies/*.md` (ghi ngày) và blocklist.

## Phải nhớ
- `policies/*.md` là ghi chú rút gọn từ nguồn đã tra, không phải bản sao luật; luôn đối chiếu trang gốc.
- Blocklist là bộ khởi đầu; bạn cần rà theo ngách và quy định quảng cáo thực phẩm chức năng ở Việt Nam (chưa tra).
- Gate giảm rủi ro, không đảm bảo kênh không bị xử lý.
