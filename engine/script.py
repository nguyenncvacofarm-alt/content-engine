"""Stage kịch bản. Nhận brief -> script.json. Có thể nhận script dựng sẵn (học từ Turbo:
nếu đã có script thì bỏ qua LLM). Kịch bản có cấu trúc từng đoạn để ghép hình/phụ đề theo đoạn."""
from . import llm
from .util import StageError

SYSTEM = ("Bạn là biên tập viên nội dung khoa học đại chúng bằng tiếng Việt. "
          "Mọi khẳng định về sức khỏe chỉ được dựa trên NGUỒN được cung cấp.")


def build_prompt(brief, cfg):
    words = int(brief.get("target_seconds", 45) * 2.6)
    src = "\n".join(f"- [{s['id']}] {s['title']} ({s.get('year', '')}): {s.get('summary', '')}" for s in brief["sources"])
    return f"""Viết kịch bản video ngắn dọc.

Câu hỏi người xem: {brief['question']}
Đối tượng: {brief['audience']}
Luận điểm cần truyền đạt: {'; '.join(brief['thesis'])}
Điểm KHÁC so với các video trước: {brief['differs_from']}
Ngôn ngữ: {brief['language']}. Độ dài khoảng {words} từ.

NGUỒN (chỉ được dùng các nguồn này cho khẳng định sức khỏe):
{src or '(không có)'}

Ràng buộc:
1. Chỉ trả về JSON đúng schema bên dưới, không thêm chữ nào khác.
2. "text" mỗi đoạn là văn nói thuần: không markdown, không emoji, không nhãn người đọc, không mở đầu kiểu "chào mừng", không nhắc tới prompt. Giữ nguyên tên khoa học trong ngoặc.
3. Cấu trúc: 1 câu hook cụ thể -> 2-4 ý -> nêu giới hạn của bằng chứng (nghiên cứu trên người/động vật/tế bào) -> kết ngắn.
4. Mọi khẳng định về tác dụng phải có trong "claims" với source_id thuộc danh sách nguồn. Không thêm khẳng định ngoài nguồn.
5. Không hứa chữa bệnh, không bảo thay thuốc, không xưng bác sĩ/chuyên gia y tế.
6. "visual_hint": 1-3 từ tiếng Anh mô tả hình minh hoạ phù hợp đoạn đó (không dùng tên bệnh nhân/người thật).

Schema:
{{"title": "...", "segments": [{{"text": "...", "claim_ids": ["c1"], "visual_hint": "mushroom forest"}}],
  "claims": [{{"id": "c1", "text": "...", "source_id": "s1", "evidence_level": "human|animal|in_vitro|review", "health": true}}]}}"""


def normalize(raw):
    if not isinstance(raw, dict) or not raw.get("segments"):
        raise StageError("kịch bản thiếu 'segments'")
    segs = []
    for i, s in enumerate(raw["segments"], 1):
        text = str(s.get("text", "")).strip()
        if not text:
            raise StageError(f"đoạn {i} rỗng")
        segs.append({"id": f"seg{i:02d}", "text": text,
                     "claim_ids": list(s.get("claim_ids", [])),
                     "visual_hint": str(s.get("visual_hint", "")).strip()})
    return {"title": str(raw.get("title", "")).strip(), "segments": segs,
            "claims": list(raw.get("claims", []))}


def generate(brief, cfg):
    if brief.get("script"):
        return normalize(brief["script"])
    res = llm.chat(build_prompt(brief, cfg), system=SYSTEM, cfg=cfg, max_tokens=3000)
    if not res.ok:
        raise StageError(f"LLM lỗi khi viết kịch bản: {res.error}")
    data = llm.extract_json(res.text)
    if data is None:
        raise StageError("LLM không trả JSON hợp lệ cho kịch bản")
    return normalize(data)


def full_text(script):
    return "\n".join(s["text"] for s in script["segments"])
