---
name: content-planner
description: Lên kế hoạch nội dung và tạo brief cho video, đồng thời chống lặp nội dung. Dùng skill này khi cần quyết định video tiếp theo làm gì, lên lịch tuần/tháng, biến một câu hỏi người xem hoặc một nghiên cứu mới thành brief, hoặc khi lo kênh bị coi là sản xuất hàng loạt.
---

# Planner (đồ thị kiến thức + insight, KHÔNG dùng ma trận ghép trục)

## Nguyên tắc
Mỗi video bắt đầu từ một **insight có thật** và nằm ở một **nút trong đồ thị kiến thức**. Chống lặp bằng *luận điểm và nguồn đã dùng*, không bằng quota đa dạng bề mặt.

## Quy trình
1. `python cli.py plan [--market VN|US]` → `ready_nodes` (nút chưa làm, mọi tiền đề đã có video), `insights` (sẵn sàng: có `asked_by` + `question` + `sources`)
   và `insights_incomplete` (có tín hiệu nhu cầu nhưng còn thiếu `question`/`sources`).
   - Đồ thị nằm ở `state/knowledge_nodes.json` (đồng bộ từ Knowledge Graph của bạn). Insight ở `state/insights.json`, nhập từ viral log của workflow bằng `python cli.py import-sheet viral.csv`.
   - **Insight nhập từ viral chỉ là TÍN HIỆU CHỦ ĐỀ** (có người đang xem, kèm lượt xem/tốc độ). Cột `angle`/`steps` của workflow cố ý không được nhập: đừng dựng kịch bản theo khuôn video viral.
   - Với `insights_incomplete`: (a) viết `question` cụ thể người xem hỏi, (b) tìm nguồn kiểm chứng (PubMed/Semantic Scholar) và điền `sources` [{id,title,url,summary,year}], (c) gán `node` trong đồ thị nếu có.
     Không tìm được nguồn đủ tin cậy → bỏ insight đó, đừng ra brief.
2. Chọn 1 ứng viên. Với nó phải trả lời được 3 câu, và ghi vào brief:
   - Ai đang hỏi điều này, bằng chứng gì? → `question`, `demand_evidence`
   - Nguồn nào chống lưng? → `sources` (id, title, url, summary)
   - Khác gì các video đã đăng? → `differs_from` (nêu luận điểm/nguồn mới, đối chiếu `state/published.json`)
   Không trả lời được câu nào → bỏ ứng viên, chọn cái khác.
3. Viết brief theo schema (xem `cli.py` biến `DEMO_BRIEF`), rồi `python cli.py brief-check brief.json`.
4. Nhịp đăng: đặt trần số video/ngày/kênh; ưu tiên ít video có chất lượng. Mở rộng một góc đang hiệu quả bằng nút lân cận hoặc luận điểm mới, không nhân bản video.

## Không làm
- Không tạo chủ đề bằng cách ghép đối tượng × góc × format.
- Không sửa `state/published.json` bằng tay (chỉ `cli.py approve` ghi).
- Không giao brief sức khỏe mà không có nguồn.
