#!/usr/bin/env python3
"""Thu tín hiệu: gợi ý tìm kiếm, tin tức, (nếu có API key) video + bình luận YouTube."""
import json, os, hashlib, urllib.parse as up, urllib.request as ur, xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
DATA = Path(__file__).resolve().parent.parent / "data"
KEY = os.getenv("YOUTUBE_API_KEY")

def get(url, **q):
    with ur.urlopen(url + "?" + up.urlencode(q), timeout=20) as r:
        return r.read()

def suggest(kw):
    for seed in (kw, kw + " cách", kw + " có"):
        raw = get("https://suggestqueries.google.com/complete/search", client="firefox", ds="yt", hl="vi", q=seed, ie="utf-8", oe="utf-8")
        for t in json.loads(raw.decode("utf-8"))[1]:
            yield "goi_y", t, {}

def news(kw):
    raw = get("https://news.google.com/rss/search", q=kw + " when:30d", hl="vi", gl="VN", ceid="VN:vi")
    for i in ET.fromstring(raw).findall(".//item")[:8]:
        yield "tin_tuc", i.findtext("title", ""), {"url": i.findtext("link", "")}

def youtube(kw):
    api = "https://www.googleapis.com/youtube/v3/"
    after = (datetime.now(timezone.utc) - timedelta(days=90)).strftime("%Y-%m-%dT%H:%M:%SZ")
    s = json.loads(get(api + "search", part="snippet", q=kw, type="video", order="viewCount", publishedAfter=after, regionCode="VN", relevanceLanguage="vi", maxResults=5, key=KEY))
    for v in s.get("items", []):
        vid = v["id"]["videoId"]
        yield "video", v["snippet"]["title"], {"url": "https://youtu.be/" + vid}
        try:
            c = json.loads(get(api + "commentThreads", part="snippet", videoId=vid, maxResults=50, order="relevance", textFormat="plainText", key=KEY))
        except Exception:
            continue  # video tắt bình luận
        for x in c.get("items", []):
            t = x["snippet"]["topLevelComment"]["snippet"]["textDisplay"]
            if "?" in t and len(t) < 300:  # chỉ lấy câu hỏi, không lưu tên người viết
                yield "binh_luan", t, {"url": "https://youtu.be/" + vid}

def main():
    path = DATA / "signals.json"
    old = json.loads(path.read_text("utf-8")) if path.exists() else []
    seen = {s["id"] for s in old}
    sources = [suggest, news] + ([youtube] if KEY else [])
    for kw in (DATA / "keywords.txt").read_text("utf-8").split("\n"):
        if not kw.strip(): continue
        for fn in sources:
            try:
                for kind, text, extra in fn(kw.strip()):
                    i = hashlib.sha1(text.lower().encode()).hexdigest()[:8]
                    if i not in seen:
                        seen.add(i)
                        old.append({"id": i, "kind": kind, "keyword": kw.strip(), "text": text, "date": datetime.now().date().isoformat(), **extra})
            except Exception as e:
                print(f"LỖI {fn.__name__} [{kw}]: {type(e).__name__}")  # không in URL vì có key
    path.write_text(json.dumps(old, ensure_ascii=False, indent=1), "utf-8")
    print(len(old), "tín hiệu")

if __name__ == "__main__":
    main()
