"""เชื่อมต่อ Groq: ถอดเสียง (Whisper) และ LLM สำหรับวิเคราะห์ความหมาย
สลับผู้ให้บริการได้โดยแก้ที่ไฟล์นี้ (อินเทอร์เฟซ: transcribe_chunk / llm_complete)"""
import logging

import httpx

from .config import get_settings

log = logging.getLogger("providers")


class ProviderError(Exception):
    def __init__(self, message: str, retryable: bool = False, retry_after: float | None = None):
        super().__init__(message)
        self.message = message
        self.retryable = retryable
        self.retry_after = retry_after


def _headers() -> dict:
    key = get_settings().groq_api_key
    if not key:
        raise ProviderError("ยังไม่ได้ตั้งค่า GROQ_API_KEY บนเซิร์ฟเวอร์")
    return {"Authorization": f"Bearer {key}"}


def _check(r: httpx.Response):
    if r.status_code == 200:
        return
    ra = r.headers.get("retry-after")
    retry_after = float(ra) if ra and ra.replace(".", "", 1).isdigit() else None
    if r.status_code == 429:
        raise ProviderError("โควตาถอดเสียงฟรีเต็มชั่วคราว ระบบจะลองใหม่อัตโนมัติ", True, retry_after)
    if r.status_code in (401, 403):
        raise ProviderError("API Key ของ Groq ไม่ถูกต้องหรือไม่มีสิทธิ์")
    if r.status_code >= 500:
        raise ProviderError("บริการถอดเสียงขัดข้องชั่วคราว", True)
    raise ProviderError(f"บริการ AI ตอบกลับผิดพลาด ({r.status_code}): {r.text[:200]}")


def is_low_confidence(lp, ns, cr, language=None) -> bool:
    """ช่วงไหนควรติดป้าย "ไม่มั่นใจ/ฟังไม่ชัด"
    - avg_logprob ต่ำกว่า -1.0  = โมเดลไม่มั่นใจคำที่ถอด
    - no_speech_prob สูง นับเฉพาะเมื่อ avg_logprob ต่ำด้วย (แบบเดียวกับที่ Whisper ใช้ตัดช่วงเงียบ)
    - compression_ratio สูง = ข้อความวนซ้ำ (อาการถอดมั่ว) แต่ภาษาไทยมีค่านี้สูงโดยธรรมชาติ
      จึงใช้เกณฑ์ 3.5 สำหรับไทย และ 2.4 สำหรับภาษาอื่น"""
    thai = str(language or "").lower() in ("thai", "th")
    if lp is not None and lp < -1.0:
        return True
    if ns is not None and ns > 0.6 and (lp is None or lp < -0.6):
        return True
    if cr is not None and cr > (3.5 if thai else 2.4):
        return True
    return False


def parse_verbose_json(data: dict) -> dict:
    """แปลงผลลัพธ์ verbose_json ของ Whisper เป็นโครงสร้างของระบบ"""
    # (ดูเกณฑ์ความมั่นใจที่ is_low_confidence)
    words = data.get("words") or []
    language = data.get("language")
    segs = []
    for s in data.get("segments") or []:
        text = (s.get("text") or "").strip()
        if not text:
            continue
        lp, ns, cr = s.get("avg_logprob"), s.get("no_speech_prob"), s.get("compression_ratio")
        segs.append({"start": float(s["start"]), "end": float(s["end"]), "text": text,
                     "low_confidence": is_low_confidence(lp, ns, cr, language),
                     "avg_logprob": lp, "no_speech_prob": ns, "compression_ratio": cr, "words": []})
    for w in words:
        ws = float(w.get("start", 0))
        for sg in segs:
            if sg["start"] - 0.05 <= ws < sg["end"] + 0.05:
                sg["words"].append({"word": w.get("word", ""), "start": ws, "end": float(w.get("end", ws))})
                break
    return {"language": data.get("language"), "segments": segs}


def transcribe_chunk(path, language: str | None = None, prompt: str | None = None) -> dict:
    s = get_settings()
    # httpx ต้องการ data เป็น dict (ค่าที่ส่งซ้ำหลายครั้งให้ใส่เป็น list)
    data = {"model": s.stt_model, "response_format": "verbose_json", "temperature": "0",
            "timestamp_granularities[]": ["word", "segment"]}
    if language:
        data["language"] = language
    if prompt:
        data["prompt"] = prompt[:400]
    try:
        with open(path, "rb") as f:
            r = httpx.post(f"{s.groq_base_url}/audio/transcriptions", headers=_headers(),
                           data=data, files={"file": (path.name, f, "audio/mpeg")}, timeout=300)
    except httpx.HTTPError:
        raise ProviderError("เชื่อมต่อบริการถอดเสียงไม่สำเร็จ", True)
    _check(r)
    return parse_verbose_json(r.json())


def llm_complete(system: str, user: str) -> str:
    s = get_settings()
    body = {"model": s.llm_model, "temperature": 0,
            # ทุกจุดที่เรียกใช้ขอผลเป็น JSON (prompt มีคำว่า JSON ตามที่โหมดนี้กำหนด)
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    if s.llm_model.startswith("openai/gpt-oss"):
        body["reasoning_effort"] = "low"   # ลดโทเคนที่ใช้คิด ประหยัดโควตาฟรี
    try:
        r = httpx.post(f"{s.groq_base_url}/chat/completions", headers=_headers(), timeout=120, json=body)
    except httpx.HTTPError:
        raise ProviderError("เชื่อมต่อ AI ไม่สำเร็จ", True)
    if r.status_code >= 400:
        log.warning("LLM error %s (model %s): %s", r.status_code, s.llm_model, r.text[:500])
    _check(r)
    return r.json()["choices"][0]["message"]["content"] or ""
