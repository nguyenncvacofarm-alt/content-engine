---
name: niche-research
description: Chọn và xếp hạng ngách nội dung để kiếm tiền, dựa trên dữ liệu quét thị trường từ workflow n8n (niche_store, scorecard) cộng bằng chứng PubMed. Dùng khi người dùng muốn chọn ngách, so sánh ngách, xem ngách nào nên làm tiếp, hoặc hỏi "nên làm kênh về gì", kể cả khi không nói chữ "ngách".
---

# Chọn ngách = dữ liệu thị trường + bằng chứng + khả năng kiếm tiền

Workflow n8n "US Niche Research" của bạn đã làm phần ĐO thị trường (YouTube Data API, Apify). Skill này không lặp lại việc đó;
nó dùng kết quả đó và bổ sung những gì workflow không đo: **bằng chứng khoa học, khả năng bán affiliate, mức phù hợp stack, rủi ro chính sách**.

## Quy trình
1. **Nhập dữ liệu.** Người dùng xuất Google Sheets ra CSV rồi: `python cli.py import-sheet niche_store.csv`, `... scorecard.csv`, `... viral.csv`
   (tự nhận loại bảng theo tên cột). Kết quả: `state/niches.json`, `state/market_scorecard.json`, `state/insights.json`.
2. **Chọn ứng viên:** ngách `active`/`candidate` trong `niches.json`. Đọc `market_scorecard.json` cho bucket gần nhất của ngách.
3. **Chấm 6 tiêu chí 1-5, mỗi điểm kèm bằng chứng:**
   - `demand`, `competition`: trích số từ scorecard (`breakout_channels`, `small_breakouts`, `top_channel_share`, `median_outlier`) và từ viral log
     (lượt xem, tốc độ/ngày). Gợi ý khởi đầu: `passes_auto_gates` và `breakout_channels` >= 5 → demand >= 4; `top_channel_share` > 30 → competition >= 4 (càng cao càng xấu).
   - `evidence_available` (ngách sức khỏe): chạy `python skills/01-niche-research/scripts/pubmed_count.py "<thuật ngữ tiếng Anh>"` và dùng `suggested_evidence_score` + `evidence_text`.
   - `affiliate_fit`, `stack_fit`, `policy_risk`: tự đánh giá, nêu lý do và URL (sản phẩm affiliate thực tế, chính sách nền tảng đã ghi trong `policies/`).
4. Ghi `niches.json` đầu vào cho chấm điểm (đặt `"sensitive": true` cho sức khỏe/tài chính/pháp lý) rồi `python skills/01-niche-research/scripts/score_niche.py in.json --save`
   → `state/niche_ranking.json`. Ngách nhạy cảm có `evidence_available < 3` bị **BLOCKED** và xếp cuối.
5. Trình bày top 3: điểm, bằng chứng, rủi ro, việc cần xác minh.

## Giới hạn của dữ liệu workflow (nói thẳng với người dùng)
- Scorecard chỉ đo **YouTube** (cả video dài lẫn Shorts, không lọc độ dài); TikTok/Facebook chỉ có qua viral log. Mẫu mỗi bucket khoảng 60 video → bộ lọc sơ bộ, chưa phải bằng chứng chắc.
- "Mức bình thường" của kênh là lượt xem trung bình cả đời, nên bị kéo lên bởi chính video nổ; điểm nổ có thể bị đánh giá thấp.
- RPM và khả năng lặp lại (gate3, gate4) là cổng thủ công: đừng tự điền.
- Số bài PubMed là số lượng, không phải chất lượng; ngách nấm dược liệu nhiều nghiên cứu tế bào/động vật. Ngưỡng điểm do tác giả repo chọn, hãy chỉnh theo kinh nghiệm.

## Không làm
Không bịa số liệu thu nhập; không chấm điểm không có bằng chứng (script từ chối); không dùng video viral làm khuôn kịch bản.
