# content-engine

Bộ skill + engine để tự động hoá video ngắn: **nghiên cứu ngách → kế hoạch → kịch bản → asset → render → duyệt → đăng → đo số liệu**,
có cổng tuân thủ và chống lặp nội dung. Học kiến trúc từ MoneyPrinterTurbo và MoneyPrinterV2, nhưng sửa những điểm yếu đã đọc thấy trong code của họ.

## Chạy thử (không cần API key, không cần mạng)
```bash
pip install pyyaml          # cần ffmpeg có libass
python cli.py tts-test "Xin chào"   # (trên VPS, sau khi đặt provider=vieneu) thử một câu qua TTS thật
python cli.py demo --keep-tts       # toàn bộ pipeline với giọng thật + hình giả
python cli.py demo          # TTS giả + hình giả -> storage/tasks/demo-*/final.mp4 (1080x1920)
python -m unittest discover -s tests -t . -v
```
Cấu hình thật: `cp config.example.toml config.toml`, đặt `ANTHROPIC_API_KEY`, `PEXELS_API_KEY`, chọn `tts.provider`.

## Trạng thái từng phần
| Phần | Trạng thái |
|---|---|
| Pipeline theo stage, resume, `--stop-at`, kết quả `RESULT_JSON` | **Đã chạy và kiểm thử** (53 test) |
| Render FFmpeg: nền mờ, phụ đề ASS tiếng Việt, concat, mix nhạc | **Đã chạy và kiểm thử** (video giả) |
| Cổng tuân thủ tầng 1 + chống lặp theo nội dung + sổ video | **Đã kiểm thử** |
| Dịch vụ HTTP cho n8n (auth, whitelist cấu hình, rerun, duyệt, sửa script, import JSON) | **Đã test** (12 test). Docker/compose + workflow mẫu chưa chạy thật |
| Nhập CSV từ workflow n8n (niche_store, viral, scorecard) → `state/`; cổng bằng chứng PubMed; chặn ngách nhạy cảm thiếu bằng chứng | **Đã test với dữ liệu tổng hợp**; PubMed thật chưa gọi |
| Brief validation, planner (đồ thị + insight) | **Đã kiểm thử** (phần mã); phần chọn ứng viên là việc của Claude trong skill 02 |
| Viết kịch bản / từ khoá bằng LLM, `llm_review.py` | **Chưa chạy với API thật** (chỉ kiểm thử nhánh lỗi thiếu key) |
| TTS `vieneu` | **Hợp đồng đã xác nhận bằng curl trên server thật** (form-urlencoded; trả WAV PCM 16-bit mono 48 kHz). Adapter mới test với server giả lập; chạy `python cli.py tts-test` và `python cli.py demo --keep-tts` trên VPS để xác nhận cuối |
| TTS `edge`, `http`; hình `pexels`; `policies/refresh.py` | **Viết theo tài liệu, chưa kiểm thử** (không có mạng ngoài khi dựng) |
| `flowbridge`: prompt cảnh theo từng đoạn, gọi/thử lại/kiểm tra clip, chạy tiếp không tạo lại clip, lọc hình y tế | **Đã test** với extension giả (cùng giao diện `generate_clip`) |
| `flowbridge`: transport thật (n8n → extension Chromium → clip về) | **Chưa viết** — cần biết cách n8n gọi extension và nhận clip |
| Đăng bài (skill 06), n8n | **Chưa có script**; xem `n8n/README.md` |

## Học gì từ hai repo, khác gì
| Từ MoneyPrinterTurbo (đã đọc `task.py`, `llm.py`, `video.py`) | Ở đây |
|---|---|
| Một hàm điều phối tuần tự, `stop_at`, thư mục task, `script.json` | Giữ; thêm resume theo artifact, trạng thái cấu trúc, mã thoát |
| Script dựng sẵn thì bỏ qua LLM | Giữ (`brief.script`) |
| Từ khoá footage 1-3 từ tiếng Anh, gỡ JSON lẫn chữ, retry | Giữ; sinh **theo từng đoạn** |
| Lỗi báo bằng chuỗi `"Error: "`; xoá `[...]`/`(...)` khỏi kịch bản; footage xáo ngẫu nhiên; viền đen; MoviePy encode lại từng cặp clip | Thay: kết quả có cấu trúc; giữ ngoặc; hình theo đoạn; nền mờ; FFmpeg concat + một lượt encode |
| **Từ MoneyPrinterV2** (đọc README, DeepWiki, tài liệu API, một đánh giá độc lập) | |
| "Tài khoản" gồm ngách/ngôn ngữ/lịch sử | Mở rộng thành sổ video + sổ luận điểm/nguồn |
| Đăng bằng Selenium trên profile đăng nhập sẵn | **Không dùng**: API chính thức |
Các skill 01, 02, 07, 08 là thiết kế riêng, hai repo không có phần tương ứng.

## Cấu trúc
```
cli.py            engine/ (pipeline, compliance, similarity, planner, render, adapters/)
skills/01..08     policies/ (ghi chú luật, blocklist, gates, refresh.py)
state/            published.json, knowledge_nodes.json, insights.json, niches.json, metrics.json
storage/tasks/    mỗi task một thư mục artifact
```

## Quản lý bằng n8n (dịch vụ HTTP)
`engine/server.py` bọc engine thành API để n8n điều khiển: tạo task, hỏi trạng thái, tải video, duyệt, sửa kịch bản, **chạy lại từ một stage với thông số khác**, nhập dòng từ Google Sheets.
Bảo mật mặc định: bắt buộc `ENGINE_TOKEN`, chỉ ghi đè một danh sách khoá an toàn, chạy trong mạng Docker của n8n không mở cổng. Xem `n8n/README.md`, `Dockerfile`, `deploy/docker-compose.engine.yml`.
Đã test API bằng TestClient (12 test, gồm luồng tạo → tinh chỉnh → chạy lại → duyệt). **Chưa test:** Docker/compose trên VPS, workflow mẫu trên n8n thật.

## Nối với workflow nghiên cứu ngách (n8n "US Niche Research")
Workflow của bạn đo thị trường (kênh nhỏ nổ video, nguồn cung, viral hằng tuần); repo này làm phần sau đó. Cách nối:
1. Tải file Google Sheets về dạng `.xlsx` (hoặc từng tab ra CSV) → `python cli.py import-sheet Viral_Finds.xlsx` (đọc mọi tab, tự nhận loại bảng theo tên cột; cần `pip install openpyxl`).
   `market` lấy từ CỘT `market`, không phụ thuộc tên tab. Cột `velocity` trống thì ước lượng = lượt xem / số ngày (đánh dấu `velocity_estimated`).
2. `python cli.py plan --market VN` cho thấy insight nào đã đủ điều kiện, insight nào còn thiếu câu hỏi/nguồn.
3. Ngách sức khỏe phải qua cổng bằng chứng (`skills/01-niche-research/scripts/pubmed_count.py`, `score_niche.py` chặn ngách nhạy cảm thiếu bằng chứng).
Đã test với CSV/xlsx tổng hợp và đã chạy thử trên `Viral_Finds.xlsx` thật của bạn (ghi vào thư mục tạm); `pubmed_count.py` chưa gọi PubMed thật (chỉ test logic với dữ liệu giả).
Cột `angle`/`steps` của viral log cố ý không được nhập (video viral chỉ là tín hiệu chủ đề, không phải khuôn kịch bản).

## Flow chỉ cho hình
`materials.provider = "flowbridge"`: mỗi đoạn lời → 1 clip Flow (prompt tiếng Anh, luôn "no dialogue, no text, no people"); giọng vẫn là TTS (VieNeu).
Mỗi video tốn bấy nhiêu lượt tạo clip của Flow (số đoạn/video) — hãy kiểm tra hạn mức của bạn. Prompt có hình bác sĩ/bệnh viện/dụng cụ y tế bị thay bằng cảnh trung tính
(`policies/visual-blocklist.txt`, ghi trong `materials.json` và `result.json`); hình dạng viên thuốc chỉ bị gắn cờ để người duyệt xem.
Mình chưa tra điều khoản của Google Flow về việc tự động hoá giao diện web; nên đọc trước vì rủi ro là tài khoản bị khoá.

## Giả định cần bạn xác nhận
- `tts.provider = "vieneu"`: đặt `vieneu_voice` bằng id lấy từ `GET /voices`. Cổng 8090 của VieNeu không có xác thực trong `openapi.json`; engine nên gọi qua `127.0.0.1`.
- `tts.provider = "http"` là hợp đồng JSON chung chung, chưa gắn với dịch vụ nào của bạn.
- Dòng tiết lộ AI/affiliate trong `config.toml [disclosure]` là câu chữ mình viết; hãy rà theo quy định quảng cáo ở Việt Nam (chưa tra).
- Ngưỡng chống lặp (`novelty.similarity_threshold = 0.45`) chỉ là điểm khởi đầu; nền tảng không công bố ngưỡng của họ.
