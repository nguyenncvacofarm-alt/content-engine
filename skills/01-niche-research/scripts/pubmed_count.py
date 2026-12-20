#!/usr/bin/env python3
"""Cổng bằng chứng cho ngách sức khỏe: đếm bài PubMed theo loại, gợi ý điểm `evidence_available` (1-5).
Dùng:  python pubmed_count.py "cordyceps militaris" [--years 5] [--email you@x.com]   (khoá tuỳ chọn: biến NCBI_API_KEY)
Chỉ dùng thư viện chuẩn. CHƯA chạy với PubMed thật ở môi trường dựng repo (không có mạng ngoài); logic đã test bằng dữ liệu giả.

Lưu ý: SỐ BÀI không phải CHẤT LƯỢNG. Ngách nấm dược liệu có rất nhiều nghiên cứu tế bào/động vật, nên điểm
dựa nhiều vào số thử nghiệm lâm sàng/RCT và bài tổng quan; ngưỡng bên dưới là điểm khởi đầu do tác giả repo chọn."""
import argparse
import json
import os
import sys
import time
import urllib.parse
import urllib.request

BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"


def fetch_json(url):
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def count(term, years, extra="", email="", api_key="", fetch=fetch_json):
    q = f"({term})" + (f" AND {extra}" if extra else "")
    params = {"db": "pubmed", "term": q, "retmode": "json", "retmax": "0", "datetype": "pdat",
              "mindate": str(time.gmtime().tm_year - years), "maxdate": str(time.gmtime().tm_year),
              "tool": "content-engine"}
    if email:
        params["email"] = email
    if api_key:
        params["api_key"] = api_key
    data = fetch(f"{BASE}?{urllib.parse.urlencode(params)}")
    return int(data["esearchresult"]["count"])


def rate(total, reviews, rcts):
    if rcts >= 10 and reviews >= 20:
        return 5
    if rcts >= 3 and reviews >= 10:
        return 4
    if reviews >= 5 or total >= 50:
        return 3
    return 2 if total >= 10 else 1


def summarize(term, years, email="", api_key="", fetch=fetch_json):
    total = count(term, years, "", email, api_key, fetch)
    reviews = count(term, years, "review[pt]", email, api_key, fetch)
    rcts = count(term, years, '"randomized controlled trial"[pt]', email, api_key, fetch)
    trials = count(term, years, '"clinical trial"[pt]', email, api_key, fetch)
    link = "https://pubmed.ncbi.nlm.nih.gov/?" + urllib.parse.urlencode({"term": term})
    return {"term": term, "years": years, "total": total, "reviews": reviews, "rcts": rcts, "clinical_trials": trials,
            "suggested_evidence_score": rate(total, reviews, rcts),
            "evidence_text": f"PubMed {years} năm: {total} bài, {reviews} tổng quan, {rcts} RCT, {trials} thử nghiệm lâm sàng",
            "url": link}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("term")
    ap.add_argument("--years", type=int, default=5)
    ap.add_argument("--email", default="")
    a = ap.parse_args()
    try:
        print(json.dumps(summarize(a.term, a.years, a.email, os.environ.get("NCBI_API_KEY", "")), ensure_ascii=False, indent=2))
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"error": str(e)}, ensure_ascii=False))
        sys.exit(1)


if __name__ == "__main__":
    main()
