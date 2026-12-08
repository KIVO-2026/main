"""ค้นหา Keyword ใน Transcript: Exact Match และ Similar Match (ไทย/อังกฤษ)

หลักการ:
- Exact  = พบคำตรงตัว (ไม่สนตัวพิมพ์เล็ก/ใหญ่, ยอมให้ช่องว่างต่างกัน, คำภาษาอังกฤษต้องเป็นคำเต็ม)
- Similar = ใกล้เคียง เช่น Download กับ Downloaded หรือฟังเพี้ยนเล็กน้อย ต้องให้คนตรวจซ้ำ
"""
import re
import unicodedata

from rapidfuzz import fuzz

THAI = re.compile(r"[\u0E00-\u0E7F]")
ZERO_WIDTH = {"\u200b", "\u200c", "\u200d", "\ufeff"}


def normalize_with_map(text: str) -> tuple[str, list[int]]:
    """ทำให้เป็นตัวพิมพ์เล็ก/NFKC พร้อมแผนที่ตำแหน่งกลับไปยังข้อความเดิม"""
    out, idx = [], []
    for i, ch in enumerate(text):
        if ch in ZERO_WIDTH:
            continue
        n = unicodedata.normalize("NFKC", ch).casefold()
        for c in n:
            out.append(c)
            idx.append(i)
    return "".join(out), idx


def normalize(text: str) -> str:
    return normalize_with_map(text)[0]


def _exact_pattern(kw: str) -> re.Pattern:
    kw = kw.strip()
    if THAI.search(kw):
        # ASR ภาษาไทยมักแทรกช่องว่างแปลก ๆ จึงยอมให้มีช่องว่างระหว่างตัวอักษร
        chars = [re.escape(c) for c in kw if not c.isspace()]
        return re.compile(r"\s*".join(chars))
    parts = [re.escape(p) for p in kw.split()]
    body = r"\s*".join(parts) if len(parts) > 1 else parts[0]
    pre = r"(?<![a-z0-9])" if kw[:1].isascii() and kw[:1].isalnum() else ""
    post = r"(?![a-z0-9])" if kw[-1:].isascii() and kw[-1:].isalnum() else ""
    return re.compile(pre + body + post)


def _threshold(kw: str) -> int:
    return 80 if len(kw) >= 6 else 85


def find_matches(text: str, keyword: str) -> list[dict]:
    """คืนรายการ {type, start, end, score} โดย start/end อ้างอิงข้อความเดิม"""
    kw = normalize(keyword).strip()
    if not kw or not text:
        return []
    ntext, idx = normalize_with_map(text)
    hits: list[dict] = []
    masked = list(ntext)

    def to_orig(s: int, e: int) -> tuple[int, int]:
        return idx[s], idx[e - 1] + 1

    for m in _exact_pattern(kw).finditer(ntext):
        if m.end() == m.start():
            continue
        s, e = to_orig(m.start(), m.end())
        hits.append({"type": "exact", "start": s, "end": e, "score": 100})
        for i in range(m.start(), m.end()):
            masked[i] = "\0"

    if len(kw) >= 4:
        cutoff = _threshold(kw)
        for _ in range(10):
            cur = "".join(masked)
            al = fuzz.partial_ratio_alignment(kw, cur, score_cutoff=cutoff)
            if al is None or al.dest_end <= al.dest_start:
                break
            if "\0" in cur[al.dest_start:al.dest_end]:
                break
            s, e = to_orig(al.dest_start, al.dest_end)
            hits.append({"type": "similar", "start": s, "end": e, "score": round(al.score, 1)})
            for i in range(al.dest_start, al.dest_end):
                masked[i] = "\0"
    hits.sort(key=lambda h: h["start"])
    return hits


def _compact_len(text: str) -> int:
    return len("".join(ch for ch in normalize(text) if not ch.isspace()))


def refine_time(seg: dict, start_char: int) -> float:
    """หาเวลาระดับคำ ถ้าคำจาก ASR ตรงกับข้อความของ segment ไม่เช่นนั้นใช้เวลาเริ่มของ segment"""
    words = seg.get("words") or []
    if not words:
        return seg["start"]
    total = sum(_compact_len(w.get("word", "")) for w in words)
    if total != _compact_len(seg["text"]):
        return seg["start"]
    k = _compact_len(seg["text"][:start_char])
    acc = 0
    for w in words:
        acc += _compact_len(w.get("word", ""))
        if acc > k:
            return float(w.get("start", seg["start"]))
    return seg["start"]


def analyze_keyword(segments: list[dict], keyword: str) -> dict:
    hits: list[dict] = []
    for i, seg in enumerate(segments):
        text = seg["text"]
        for h in find_matches(text, keyword):
            hits.append(_make_hit(segments, i, h, text))
        # คำที่ถูกตัดคาบเกี่ยวระหว่าง 2 segment
        if i + 1 < len(segments):
            nxt = segments[i + 1]["text"]
            joined = text + " " + nxt
            for h in find_matches(joined, keyword):
                if h["start"] < len(text) < h["end"] - 0 and h["end"] > len(text) + 1:
                    h = {**h, "end": len(text)}
                    hit = _make_hit(segments, i, h, text)
                    hit["straddles"] = True
                    hits.append(hit)
    exact = sum(1 for h in hits if h["type"] == "exact")
    similar = len(hits) - exact
    status = "found" if exact else ("similar_only" if similar else "not_found")
    return {"keyword": keyword, "status": status, "exact_count": exact,
            "similar_count": similar, "hits": hits}


def _make_hit(segments, i, h, text):
    seg = segments[i]
    return {
        "type": h["type"], "score": h["score"], "segment_index": i,
        "time": round(refine_time(seg, h["start"]), 2),
        "segment_start": seg["start"], "segment_end": seg["end"],
        "start": h["start"], "end": min(h["end"], len(text)),
        "match_text": text[h["start"]:min(h["end"], len(text))],
        "text": text,
    }


def analyze_keywords(segments: list[dict], keywords: list[str]) -> list[dict]:
    seen, out = set(), []
    for kw in keywords:
        kw = (kw or "").strip()
        if not kw or kw.casefold() in seen:
            continue
        seen.add(kw.casefold())
        out.append(analyze_keyword(segments, kw))
    return out
