"""Chống lặp theo NỘI DUNG (luận điểm + nguồn), không theo ô ma trận.
Không cần embedding: Jaccard trên shingle từ 3-gram là đủ để bắt kịch bản trùng ý."""
import re
import unicodedata


def _norm(text):
    text = unicodedata.normalize("NFKC", text).lower()
    return re.sub(r"[^\w\s]", " ", text)


def shingles(text, n=3):
    words = _norm(text).split()
    if len(words) < n:
        return {" ".join(words)} if words else set()
    return {" ".join(words[i:i + n]) for i in range(len(words) - n + 1)}


def jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def novelty(script_text, source_urls, ledger, threshold, window=40, update_of=None):
    """Đạt khi: không quá giống video gần đây VÀ (có nguồn mới HOẶC là bản cập nhật có chủ đích)."""
    mine = shingles(script_text)
    best, best_id = 0.0, None
    seen_sources = set()
    for entry in ledger[-window:]:
        s = jaccard(mine, shingles(entry.get("text", "")))
        if s > best:
            best, best_id = s, entry.get("id")
    for entry in ledger:
        seen_sources.update(entry.get("sources", []))
    new_sources = sorted(set(source_urls) - seen_sources)
    reasons = []
    if best >= threshold:
        reasons.append(f"quá giống video '{best_id}' (độ giống {best:.2f} >= {threshold})")
    if not new_sources and not update_of and ledger:
        reasons.append("không có nguồn/bằng chứng mới so với các video đã đăng và không khai báo 'update_of'")
    return {"pass": not reasons, "max_similarity": round(best, 3), "nearest": best_id,
            "new_sources": new_sources, "reasons": reasons}
