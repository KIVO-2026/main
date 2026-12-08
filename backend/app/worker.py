"""ตัวประมวลผลคิว: ดึงคลิปสถานะ queued ทีละคลิป -> แยกเสียง -> ถอดเสียง -> วิเคราะห์
- คิวอยู่ในฐานข้อมูล ไม่ต้องใช้ Redis
- ไฟล์ชั่วคราวอยู่ในดิสก์ของเซิร์ฟเวอร์ (Render ฟรีไม่มีดิสก์ถาวร) จึงลบทิ้งทันทีหลังถอดเสียงเสร็จ
"""
import asyncio
import logging
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select

from . import media, ocr, providers
from .compliance import evaluate_rules
from .config import get_settings
from .db import Video, get_session
from .keywords import analyze_keywords

log = logging.getLogger("worker")


def video_dir(video_id: str) -> Path:
    return Path(get_settings().data_dir) / video_id


def source_file(video_id: str) -> Path:
    return video_dir(video_id) / "source.bin"


def _update(video_id: str, **fields):
    with get_session() as db:
        v = db.get(Video, video_id)
        if v:
            for k, val in fields.items():
                setattr(v, k, val)
            db.commit()


def _llm():
    return providers.llm_complete if get_settings().groq_api_key else None


def run_analysis(video_id: str, retry_proofread: bool = True):
    """วิเคราะห์ Keyword + Compliance จาก transcript ที่มีอยู่ (ไม่ต้องถอดเสียงใหม่)
    และตรวจคำผิดข้อความบนวิดีโอส่วนที่ยังไม่ได้ตรวจ (ไม่ OCR ซ้ำ)"""
    with get_session() as db:
        v = db.get(Video, video_id)
        segs, kws, rules = v.transcript or [], list(v.keywords or []), list(v.rules or [])
        ocr_res = dict(v.ocr_results) if v.ocr_results else None
        language = v.detected_language
    # คำนวณป้าย "ไม่มั่นใจ" ใหม่ตามเกณฑ์ปัจจุบัน (ไม่ต้องถอดเสียงซ้ำ)
    relabeled = False
    for sg in segs:
        low = providers.is_low_confidence(sg.get("avg_logprob"), sg.get("no_speech_prob"),
                                          sg.get("compression_ratio"), language)
        if sg.get("low_confidence") != low:
            sg["low_confidence"], relabeled = low, True
    llm = _llm()
    kres = analyze_keywords(segs, kws)
    cres = evaluate_rules(segs, rules, llm)
    extra = {}
    if retry_proofread and ocr_res and any(not it.get("checked") for it in ocr_res.get("items", [])):
        items = ocr_res["items"]
        todo = [it for it in items if not it.get("checked")]
        notes = ocr.proofread(todo, llm, kws)
        ocr_res["notes"] = [n for n in ocr_res.get("notes", []) if not n.startswith("ตรวจคำผิดไม่ครบ")
                            and not n.startswith("ยังไม่ได้เชื่อมต่อ AI")] + notes
        extra["ocr_results"] = ocr_res
    if relabeled:
        extra["transcript"] = [dict(sg) for sg in segs]
    _update(video_id, keyword_results=kres, compliance_results=cres, **extra)


def run_proofread(video_id: str, src: Path, work: Path, duration: float, kws: list[str]):
    """อ่านข้อความบนวิดีโอ (OCR) แล้วตรวจคำผิด เก็บผลใน ocr_results"""
    s = get_settings()
    if not ocr.have_ocr():
        _update(video_id, ocr_results={"items": [], "notes": [
            "เซิร์ฟเวอร์ยังไม่ได้ติดตั้ง Tesseract OCR ภาษาไทย/อังกฤษ จึงยังตรวจข้อความบนวิดีโอไม่ได้"]})
        return
    _update(video_id, stage="ocr", progress=75)
    try:
        items = ocr.run_ocr(src, work, duration, s.ocr_interval, s.ocr_max_frames,
                            lambda p: _update(video_id, progress=75 + int(10 * p)))
    except Exception as e:  # OCR พังไม่ควรทำให้ผลถอดเสียงทั้งคลิปล้มเหลว
        log.exception("ocr failed")
        msg = e.message if isinstance(e, media.MediaError) else "อ่านข้อความบนวิดีโอไม่สำเร็จ"
        _update(video_id, ocr_results={"items": [], "notes": [msg]})
        return
    _update(video_id, stage="proofreading", progress=86)
    notes = ocr.proofread(items, _llm(), kws, lambda p: _update(video_id, progress=86 + int(3 * p)))
    _update(video_id, ocr_results={"items": items, "notes": notes})


def _fetch_source(video_id: str, source_type: str, source_url: str, dest: Path):
    s = get_settings()
    _update(video_id, stage="downloading", progress=5)
    dest.parent.mkdir(parents=True, exist_ok=True)
    max_bytes = s.max_upload_mb * 1024 * 1024
    if source_type == "drive":
        media.download_drive(media.parse_drive_url(source_url), dest, max_bytes)
    else:
        media.download_social(source_url, dest, max_bytes)


def process_video(video_id: str):
    s = get_settings()
    with get_session() as db:
        v = db.get(Video, video_id)
        has_transcript = bool(v.transcript)
        source_type, source_url = v.source_type, v.source_url
        lang, kws = v.language_hint, list(v.keywords or [])
        need_ocr = bool(v.proofread) and v.ocr_results is None
        duration = v.duration_sec or 0
    d = video_dir(video_id)
    try:
        if has_transcript:  # ใช้ผลถอดเสียงเดิม (ไม่ประมวลผลซ้ำ)
            src = source_file(video_id)
            if need_ocr and not src.exists() and source_type in ("drive", "social"):
                _fetch_source(video_id, source_type, source_url, src)  # ดึงใหม่เพื่ออ่านข้อความบนวิดีโอ
            if need_ocr and src.exists():
                run_proofread(video_id, src, d / "frames", duration, kws)
            elif need_ocr:
                _update(video_id, ocr_results={"items": [], "notes": [
                    "ไม่มีไฟล์วิดีโอบนเซิร์ฟเวอร์แล้ว จึงอ่านข้อความบนวิดีโอไม่ได้ กรุณาอัปโหลดคลิปนี้ใหม่"]})
            _update(video_id, stage="analyzing", progress=90)
            run_analysis(video_id, retry_proofread=not need_ocr)
            _update(video_id, status="done", stage="done", progress=100, error_message=None)
            shutil.rmtree(d, ignore_errors=True)
            return
        src = source_file(video_id)
        if source_type in ("drive", "social") and not src.exists():
            _fetch_source(video_id, source_type, source_url, src)
        if not src.exists():
            raise media.MediaError("ไฟล์ชั่วคราวหายไป (เซิร์ฟเวอร์ถูกรีสตาร์ท) กรุณาอัปโหลดใหม่", retryable=False)

        _update(video_id, stage="extracting", progress=15)
        chunks = media.extract_and_split(src, d / "chunks", s.chunk_seconds)
        total = sum(c["duration"] for c in chunks)
        extra = {"file_hash": media.sha256_file(src)} if source_type in ("drive", "social") else {}
        _update(video_id, duration_sec=total, **extra)

        prompt = ", ".join(kws)
        segments, language = [], None
        for i, c in enumerate(chunks):
            _update(video_id, stage="transcribing", progress=20 + int(55 * i / len(chunks)))
            res = providers.transcribe_chunk(c["path"], lang, prompt or None)
            language = language or res["language"]
            for sg in res["segments"]:
                sg["start"] = round(sg["start"] + c["offset"], 2)
                sg["end"] = round(sg["end"] + c["offset"], 2)
                for w in sg["words"]:
                    w["start"] = round(w["start"] + c["offset"], 2)
                    w["end"] = round(w["end"] + c["offset"], 2)
                segments.append(sg)
        _update(video_id, transcript=segments, detected_language=language)
        if need_ocr:
            run_proofread(video_id, src, d / "frames", total, kws)
        _update(video_id, stage="analyzing", progress=90)
        run_analysis(video_id, retry_proofread=not need_ocr)
        _update(video_id, status="done", stage="done", progress=100, error_message=None)
        shutil.rmtree(d, ignore_errors=True)
    except (media.MediaError, providers.ProviderError) as e:
        _handle_failure(video_id, e.message, getattr(e, "retryable", False), getattr(e, "retry_after", None))
    except Exception:
        log.exception("process_video crashed")
        _handle_failure(video_id, "เกิดข้อผิดพลาดที่ไม่คาดคิดระหว่างประมวลผล", True, None)


def _handle_failure(video_id: str, message: str, retryable: bool, retry_after: float | None):
    s = get_settings()
    with get_session() as db:
        v = db.get(Video, video_id)
        attempts = v.attempts
    if retryable and attempts < s.max_attempts:
        time.sleep(min(retry_after or 5 * attempts, 60))
        _update(video_id, status="queued", stage="queued", progress=0, error_message=f"ลองใหม่อัตโนมัติ: {message}")
    else:
        _update(video_id, status="failed", stage="failed", error_message=message)
        shutil.rmtree(video_dir(video_id), ignore_errors=True)


def claim_next() -> str | None:
    with get_session() as db:
        v = db.scalar(select(Video).where(Video.status == "queued").order_by(Video.created_at).limit(1))
        if not v:
            return None
        v.status, v.stage, v.attempts = "processing", "starting", v.attempts + 1
        db.commit()
        return v.id


def recover_on_startup():
    """คลิกที่ค้างตอนเซิร์ฟเวอร์รีสตาร์ท: ถ้าไฟล์ชั่วคราวหายและยังไม่มีผลถอดเสียง ให้แจ้งอัปโหลดใหม่"""
    with get_session() as db:
        for v in db.scalars(select(Video).where(Video.status.in_(["queued", "processing"]))):
            if not v.transcript and v.source_type == "upload" and not source_file(v.id).exists():
                v.status, v.stage = "failed", "failed"
                v.error_message = "ไฟล์ชั่วคราวหายเพราะเซิร์ฟเวอร์รีสตาร์ท กรุณาอัปโหลดใหม่"
            elif v.status == "processing":
                v.status, v.stage = "queued", "queued"
        db.commit()


async def worker_loop(stop: asyncio.Event):
    """วนหยิบงานจากคิว — error ใด ๆ ต้องไม่ทำให้ตัววนหยุด (ไม่งั้นคลิปจะค้าง "รอคิว" ตลอดไป)"""
    log.info("worker started")
    try:
        await asyncio.to_thread(recover_on_startup)
    except Exception:
        log.exception("recover_on_startup failed")
    while not stop.is_set():
        vid = None
        try:
            vid = await asyncio.to_thread(claim_next)
            if vid:
                log.info("processing video %s", vid)
                await asyncio.to_thread(process_video, vid)
                continue
        except Exception:
            log.exception("worker loop error (video %s)", vid)
            if vid:
                try:
                    await asyncio.to_thread(_update, vid, status="failed", stage="failed",
                                            error_message="เกิดข้อผิดพลาดที่ไม่คาดคิดระหว่างประมวลผล")
                except Exception:
                    log.exception("could not mark video failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=2)
        except asyncio.TimeoutError:
            pass
