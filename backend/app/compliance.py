"""ตรวจ Campaign Compliance

ชนิดของเงื่อนไข (rule):
- keyword_count : {type, label, keyword, min_count}  นับคำตรง ๆ
- phrase        : {type, label, phrase}              ต้องพูดข้อความตามนี้
- semantic      : {type, label, description}         ต้องพูดถึงเรื่องนี้ (ใช้ AI วิเคราะห์ความหมาย)

สถานะ: pass | fail | partial | needs_review
หลักการ: เงื่อนไขเชิงความหมายใช้ AI แต่ต้องมีประโยคอ้างอิงที่ตรวจสอบได้จาก Transcript จริง
ถ้า AI ไม่ให้หลักฐานที่ตรวจสอบได้ จะไม่ตัดสินว่าผ่าน แต่ส่งให้คนตรวจ
"""
import json
import re
from typing import Callable

from .keywords import analyze_keyword

LLM = Callable[[str, str], str]
MAX_PROMPT_CHARS = 24000


def fmt_ts(sec: float) -> str:
    sec = int(max(0, sec))
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def _evidence_from_hits(hits: list[dict]) -> list[dict]:
    return [{"segment_index": h["segment_index"], "time": h["time"], "text": h["text"],
             "match_text": h["match_text"], "type": h["type"]} for h in hits]


def _eval_keyword_rule(segments, rule) -> dict:
    res = analyze_keyword(segments, rule.get("keyword", ""))
    need = max(1, int(rule.get("min_count") or 1))
    e, s = res["exact_count"], res["similar_count"]
    if e >= need:
        status, note = "pass", f"พบ {e} ครั้ง (ต้องการอย่างน้อย {need})"
    elif e + s >= need:
        status, note = "needs_review", f"พบตรงตัว {e} + ใกล้เคียง {s} ครั้ง ต้องฟังซ้ำเพื่อยืนยัน"
    elif e + s > 0:
        status, note = "partial", f"พบ {e + s} ครั้ง จากที่ต้องการ {need}"
    else:
        status, note = "fail", "ไม่พบคำนี้ใน Transcript"
    return {"status": status, "note": note, "evidence": _evidence_from_hits(res["hits"]),
            "ai_judged": False}


def _eval_phrase_rule(segments, rule) -> dict:
    res = analyze_keyword(segments, rule.get("phrase", ""))
    if res["exact_count"]:
        status, note = "pass", "พบข้อความตรงตามที่กำหนด"
    elif res["similar_count"]:
        status, note = "needs_review", "พบข้อความใกล้เคียง ต้องฟังซ้ำเพื่อยืนยัน"
    else:
        status, note = "fail", "ไม่พบข้อความนี้"
    return {"status": status, "note": note, "evidence": _evidence_from_hits(res["hits"]),
            "ai_judged": False}


SYSTEM = (
    "คุณเป็นผู้ช่วยตรวจงาน KOL ให้ตรวจว่า Transcript ที่ให้มาครอบคลุมเงื่อนไขหรือไม่ "
    "ห้ามแต่งหรือเดาเนื้อหาที่ไม่มีใน Transcript อ้างอิงได้เฉพาะหมายเลขบรรทัด [n] ที่มีอยู่จริง "
    "ตอบเป็น JSON เท่านั้น รูปแบบ: "
    '{"verdict":"pass|partial|fail|unclear","evidence":[n,...],"reason":"อธิบายสั้น ๆ เป็นภาษาไทย"}'
)


def _eval_semantic_rule(segments, rule, llm: LLM | None) -> dict:
    desc = rule.get("description") or rule.get("label") or ""
    if llm is None:
        return {"status": "needs_review", "note": "ยังไม่ได้เชื่อมต่อ AI สำหรับวิเคราะห์ความหมาย",
                "evidence": [], "ai_judged": True}
    lines, used = [], 0
    for i, s in enumerate(segments):
        ln = f"[{i}] {fmt_ts(s['start'])} {s['text']}"
        used += len(ln)
        if used > MAX_PROMPT_CHARS:
            return {"status": "needs_review", "note": "Transcript ยาวเกินกว่าที่ AI วิเคราะห์ได้ในครั้งเดียว ต้องตรวจเอง",
                    "evidence": [], "ai_judged": True}
        lines.append(ln)
    user = f"เงื่อนไข: {desc}\n\nTranscript:\n" + "\n".join(lines)
    try:
        raw = llm(SYSTEM, user)
        m = re.search(r"\{.*\}", raw, re.S)
        data = json.loads(m.group(0))
    except Exception:
        return {"status": "needs_review", "note": "AI ตอบกลับไม่สำเร็จหรือรูปแบบไม่ถูกต้อง ต้องตรวจเอง",
                "evidence": [], "ai_judged": True}
    ev = []
    for n in data.get("evidence") or []:
        if isinstance(n, int) and 0 <= n < len(segments):
            sg = segments[n]
            ev.append({"segment_index": n, "time": sg["start"], "text": sg["text"],
                       "match_text": "", "type": "ai"})
    verdict = str(data.get("verdict", "unclear")).lower()
    reason = str(data.get("reason", ""))[:500]
    if verdict in ("pass", "partial") and not ev:
        status = "needs_review"
        reason = (reason + " (AI ไม่ได้ให้ประโยคอ้างอิงที่ตรวจสอบได้ จึงไม่ตัดสินว่าผ่าน)").strip()
    else:
        status = {"pass": "pass", "partial": "partial", "fail": "fail"}.get(verdict, "needs_review")
    return {"status": status, "note": reason, "evidence": ev, "ai_judged": True}


def evaluate_rules(segments: list[dict], rules: list[dict], llm: LLM | None = None) -> list[dict]:
    out = []
    for r in rules or []:
        t = r.get("type")
        if t == "keyword_count":
            res = _eval_keyword_rule(segments, r)
        elif t == "phrase":
            res = _eval_phrase_rule(segments, r)
        elif t == "semantic":
            res = _eval_semantic_rule(segments, r, llm)
        else:
            res = {"status": "needs_review", "note": "ไม่รู้จักชนิดของเงื่อนไข", "evidence": [], "ai_judged": False}
        out.append({"rule": r, **res})
    return out
