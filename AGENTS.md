# content-engine — hướng dẫn cho agent

Repo này tự động hoá: nghiên cứu ngách → kế hoạch → kịch bản → asset → render → (người duyệt) → đăng → đo số liệu.
Skill nằm ở `skills/01..08`; phần xác định được bằng code nằm ở `engine/`; CLI là `cli.py`.

## Hợp đồng
- Mỗi stage để lại một file trong `storage/tasks/<id>/`; kết quả cuối in một dòng `RESULT_JSON: {...}` (cũng ghi `result.json`).
- Mã thoát: 0 xong/dừng chủ đích, 1 lỗi hệ thống, 3 bị cổng tuân thủ chặn (cần sửa nội dung, không phải thử lại).
- Chạy lại an toàn: stage đã có artifact bị bỏ qua (`--no-resume` để ép).

## Quy tắc cứng
1. Không đăng khi chưa `python cli.py approve <task_id>`. Video sức khỏe luôn cần người duyệt.
2. Không sửa `state/published.json` bằng tay; chỉ `approve` ghi.
3. Không nới `policies/claims-blocklist-vi.txt` hay `gates.yaml` để cho video qua; sửa nội dung.
4. Mọi khẳng định sức khỏe phải có nguồn trong brief. Không bịa nguồn, số liệu, thu nhập.
5. Không tự động hoá trình duyệt trên tài khoản đã đăng nhập; dùng API chính thức.
6. Chủ đề video đến từ insight có bằng chứng nhu cầu + câu hỏi + nguồn kiểm chứng, và nút trong đồ thị kiến thức; không ghép trục ngẫu nhiên.
7. Video viral (từ workflow quét) chỉ là tín hiệu chủ đề; không dựng kịch bản theo khuôn của chúng. Cột `angle`/`steps` không được nhập.

## Điều khiển từ n8n
Dịch vụ HTTP ở `engine/server.py` (xem `n8n/README.md`). Không nới danh sách `ALLOWED` ghi đè cấu hình, không bỏ bắt buộc `ENGINE_TOKEN`, không publish cổng ra internet.

## Điều chưa nối (đừng giả vờ đã có)
transport thật của `flowbridge` (phần prompt/thử lại/kiểm tra clip đã test với extension giả), script đăng bài; `vieneu` mới test với server giả lập (chưa gọi server thật); các nhánh `edge`/`http`/`pexels` chưa kiểm thử ở môi trường dựng repo.
