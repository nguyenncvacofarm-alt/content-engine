---
name: publisher
description: Đăng video đã duyệt lên TikTok, YouTube, Facebook kèm tiêu đề, mô tả, nguồn, nhãn AI và tiết lộ affiliate. Dùng khi video đã render xong và cần đăng, lên lịch đăng, hoặc nối n8n/TuNguyenHub để tự đăng. Chỉ dùng cho video đã qua duyệt.
---

# Đăng bài

## Điều kiện bắt buộc
1. `result.json` có `state` là `ready` hoặc `awaiting_review` **và** người duyệt đã chạy `python cli.py approve <task_id>` (ghi sổ video chống lặp).
2. `metadata.json`: dùng NGUYÊN mô tả (đã có dòng nguồn, tiết lộ AI, tiết lộ affiliate nếu có) và bật cờ nhãn AI của từng nền tảng khi đăng.
3. Trần số video/ngày/kênh theo kế hoạch của skill 02.

## Cách đăng
- Dùng API chính thức/OAuth (ví dụ TuNguyenHub cho TikTok nếu đã hỗ trợ đăng, YouTube Data API, Meta Graph API) qua n8n.
- Không điều khiển trình duyệt trên profile đã đăng nhập (kiểu Selenium của MoneyPrinterV2): dễ vỡ và rủi ro tài khoản.
- Đăng xong, lưu id video trên nền tảng cùng `id` trong sổ để skill 07 đối chiếu số liệu.

Chưa có script đăng trong repo này: phần nối tới nền tảng cần bạn chọn công cụ và cấp quyền.
