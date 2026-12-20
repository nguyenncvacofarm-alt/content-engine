# Quản lý content-engine bằng n8n

**Mô hình:** n8n lo lịch, nối Google Sheets, duyệt tay, đăng bài; engine là một dịch vụ HTTP (cổng 8100) làm phần nặng (kịch bản, TTS, render, cổng tuân thủ).
n8n gọi engine bằng node **HTTP Request** — không cần Execute Command, không cần Python trong container n8n.

## 1. Triển khai (n8n tự host trên VPS)
Làm theo các bước ghi ở đầu `deploy/docker-compose.engine.yml`. Điểm chính: engine nằm **cùng mạng Docker với n8n**, **không publish cổng** ra host/internet;
mật khẩu là `ENGINE_TOKEN` (không đặt thì engine không khởi động). Kiểm tra từ n8n: `docker exec n8n-n8n-1 wget -qO- http://content-engine:8100/health`
(nếu container không có wget, thử dùng node HTTP Request gọi `/health`). Trong n8n tạo credential **Header Auth**: Name `Authorization`, Value `Bearer <ENGINE_TOKEN>`.
Nếu bạn dùng **n8n Cloud** thì Cloud không thấy mạng Docker của VPS: phải đưa engine ra qua nginx + HTTPS + token — chưa khuyến nghị, hãy dùng n8n tự host.
Dockerfile và compose **chưa kiểm thử** trên VPS của bạn (môi trường dựng repo không có Docker); API đã test bằng TestClient (12 test).

## 2. API (đều cần `Authorization: Bearer ...`, trừ `/health`)
| Gọi | Việc |
|---|---|
| `POST /tasks` `{task_id?, brief, stop_at?, config?}` | Tạo task, chạy nền, trả `202`. `config` = ghi đè riêng task này |
| `GET /tasks/{id}` | `state`: queued, running, **awaiting_review**, ready, **blocked**, failed, stopped, interrupted; kèm `result` |
| `GET /tasks/{id}/video` | Tải final.mp4 (để gửi cho người duyệt) |
| `GET /tasks/{id}/files/{tên}` | Xem script.json, compliance.json, metadata.json, materials.json, subtitle.ass... |
| `PUT /tasks/{id}/script` | Người duyệt sửa kịch bản (rồi gọi `rerun` từ `compliance`) |
| `POST /tasks/{id}/rerun` `{from_stage, stop_at?, config?}` | Chạy lại từ một stage, giữ phần trước đó; đây là nút **tinh chỉnh** |
| `POST /tasks/{id}/approve` | Duyệt: ghi vào sổ video đã đăng (chống lặp). Sau đó không rerun được nữa |
| `POST /import` `{rows:[...], kind?}` | Nhận dòng từ node Google Sheets (khỏi xuất CSV) |
| `GET /plan?market=VN` | Ứng viên + insight còn thiếu question/sources |
| `GET /tasks`, `GET /ledger` | Danh sách task gần đây, sổ video đã duyệt |
Stage hợp lệ: `brief, script, compliance, terms, audio, subtitle, materials, render, finalize`. Cổng tuân thủ chặn → `state = blocked` kèm lý do trong `result.detail`.
Một worker, task chạy lần lượt. Dịch vụ khởi động lại khi task đang chạy → task thành `interrupted`, dùng `rerun` để chạy tiếp.

## 3. Vòng làm việc gợi ý (mỗi mục là một nhóm node)
- **A. Nhập dữ liệu:** Schedule → Google Sheets (đọc các tab niche_store, VN, US, niche_scorecard) → Code gom `{ rows: $input.all().map(i => i.json) }` → `POST /import`.
- **B. Chọn việc:** `GET /plan?market=VN` → insight còn thiếu `question`/`sources` thì chuyển cho bước tìm nguồn (PubMed...). Bước **tạo brief bằng LLM** hiện làm cùng Claude trong chat;
  sau này có thể gắn node AI Agent/Anthropic. Brief phải có nguồn thì cổng mới cho qua.
- **C. Sản xuất:** `POST /tasks` → Wait → `GET /tasks/{id}` → IF xong chưa (mẫu: `engine-pipeline.workflow.json`).
- **D. Duyệt:** state `awaiting_review` → gửi video (`GET .../video`, kèm `review_reasons`, `visual_flags`) qua Telegram/Email → người duyệt chọn: duyệt (`approve`), sửa chữ (`PUT script` + `rerun` từ `compliance`), hoặc đổi thông số (`rerun`).
- **E. Đăng:** dùng API chính thức (xem skills/06-publisher). Chưa có node mẫu.
- **F. Hằng tháng:** chạy `docker exec content-engine python policies/refresh.py` bằng cron trên máy chủ; mã thoát 2 = có trang chính sách đổi.

## 4. Tinh chỉnh ở đâu
| Muốn đổi | Cách | Hiệu lực |
|---|---|---|
| Cỡ chữ, ngắt dòng, âm lượng nhạc, độ dài clip... của MỘT video | `rerun` với `config: {"render": {...}}` từ `subtitle` hoặc `render` | Ngay, chỉ video đó |
| Giọng đọc | `config: {"tts": {"vieneu_voice": "Trúc Ly"}}` rồi `rerun` từ `audio` | Ngay |
| Mặc định cho mọi video | Sửa `config.toml` | Task kế tiếp, không cần khởi động lại |
| Luật chặn claim, cổng, ngưỡng chống lặp | Sửa `policies/*.txt`, `gates.yaml`, `novelty.*` | Task kế tiếp |
| Câu chữ tiết lộ AI/affiliate | `config.toml [disclosure]` | Task kế tiếp |
| Kịch bản của một video | `PUT /tasks/{id}/script` rồi `rerun` từ `compliance` | Ngay |
Khoá được ghi đè theo task bị **giới hạn** (xem `ALLOWED` trong `engine/server.py`): không có khoá API, `tts.url`, đường dẫn — để workflow lỡ sai không đổi được nơi engine gọi tới.
`rerun` giữ lại clip Flow đã tạo nếu prompt không đổi (mỗi clip tốn lượt Flow).

## 5. Workflow mẫu
`engine-pipeline.workflow.json`: Chạy thử → Brief mẫu → Tạo task → vòng Chờ/Hỏi trạng thái → Tóm tắt. **Chưa import thử trên n8n thật** (không có n8n ở môi trường dựng).
Sau khi import: chọn credential Header Auth cho hai node HTTP có dấu cảnh báo.
