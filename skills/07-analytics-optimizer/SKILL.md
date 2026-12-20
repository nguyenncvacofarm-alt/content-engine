---
name: analytics-optimizer
description: Đọc số liệu video đã đăng (lượt xem, thời gian xem, click affiliate) và đề xuất điều chỉnh kế hoạch. Dùng khi người dùng đưa file số liệu, hỏi video nào hiệu quả, muốn tối ưu kênh, hoặc cần đổi hướng nội dung sau một thời gian đăng.
---

# Phân tích và tối ưu

1. Nhận CSV (cột: `id, platform, views, avg_watch_pct, likes, comments, shares, link_clicks`; `id` trùng id trong sổ).
2. `python skills/07-analytics-optimizer/scripts/ingest_metrics.py metrics.csv` → `state/metrics.json` + tóm tắt tốt/yếu.
3. Diễn giải theo NÚT kiến thức và loại luận điểm, không theo mẹo format: nút/nguồn nào giữ chân, click tốt?
4. Đề xuất cho planner: nút lân cận cần mở, câu hỏi mới rút từ bình luận → thêm vào `state/insights.json` (kèm `asked_by`, `sources`).

## Giới hạn
Cỡ mẫu nhỏ thì nói thẳng là chưa đủ kết luận. Không đề xuất bỏ nguồn, bỏ cổng tuân thủ hay hứa hẹn mạnh hơn để tăng số liệu.
