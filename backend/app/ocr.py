"""Proof Read ข้อความบนวิดีโอ (ไทย + อังกฤษ) — ใช้ของฟรีทั้งหมด

ขั้นตอน
1. FFmpeg ดึงภาพนิ่งทุก ๆ OCR_INTERVAL วินาที (ไม่เกิน OCR_MAX_FRAMES ภาพ)
2. ข้ามภาพที่แทบไม่เปลี่ยนจากภาพก่อนหน้า (ประหยัดเวลา)
3. Tesseract OCR (โอเพนซอร์ส ฟรี ไม่มีโควตา) อ่านตัวหนังสือภาษาไทย + อังกฤษ
4. รวมภาพติดกันที่ข้อความเหมือนกันเป็นช่วงเวลาเดียว
5. ให้ LLM (Groq ฟรี) ชี้คำที่น่าจะสะกดผิด โดยต้องอ้างข้อความที่มีอยู่จริงใน OCR เท่านั้น

ข้อจำกัด: OCR อ่านฟอนต์ตกแต่ง/ตัวอักษรเล็ก/พื้นหลังลายผิดได้ ผลจึงเป็น "จุดที่ควรตรวจ" ให้คนดูภาพจริงยืนยัน
"""
import json
import logging
import re
import shutil
import subprocess
import time
from functools import lru_cache
from pathlib import Path
from typing import Callable

from PIL import Image, ImageChops, ImageStat
from rapidfuzz import fuzz

from .media import MediaError, have_ffmpeg

log = logging.getLogger("ocr")
THAI = re.compile(r"[฀-๿]")
WORDY = re.compile(r"[A-Za-z0-9ก-ฮ]")
LLM = Callable[[str, str], str]


@lru_cache
def tesseract_langs() -> tuple[str, ...]:
    if not shutil.which("tesseract"):
        return ()
    try:
        r = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True, timeout=20)
    except Exception:
        return ()
    return tuple(l.strip() for l in (r.stdout + r.stderr).splitlines()[1:] if l.strip())


def have_ocr() -> bool:
    langs = tesseract_langs()
    return "tha" in langs and "eng" in langs


# ---------- 1-2: ดึงภาพ ----------
def extract_frames(src: Path, out_dir: Path, duration: float, interval: float, max_frames: int) -> list[dict]:
    if not have_ffmpeg():
        raise MediaError("เซิร์ฟเวอร์ไม่มี FFmpeg")
    step = max(interval, (duration or 0) / max(1, max_frames))
    out_dir.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(
        # ไม่ย่อภาพเกิน 1920 — ภาษาไทยมีสระ/วรรณยุกต์ตัวเล็ก ย่อมากแล้ว OCR อ่านเพี้ยน
        ["ffmpeg", "-y", "-v", "error", "-i", str(src), "-an", "-vf", f"fps=1/{step:.3f},scale='min(1920,iw)':-2",
         "-q:v", "3", str(out_dir / "f_%05d.jpg")],
        capture_output=True, text=True, timeout=3600,
    )
    files = sorted(out_dir.glob("f_*.jpg"))
    if r.returncode != 0 and not files:
        if "does not contain any stream" in (r.stderr or "") or "matches no streams" in (r.stderr or ""):
            return []  # ไฟล์เสียงล้วน ไม่มีภาพ
        raise MediaError("ดึงภาพจากวิดีโอเพื่ออ่านข้อความไม่สำเร็จ")
    return [{"path": f, "time": round(i * step, 2), "step": step} for i, f in enumerate(files[:max_frames])]


def _thumb(path: Path) -> Image.Image:
    with Image.open(path) as im:
        return im.convert("L").resize((96, 54))


def changed_frames(frames: list[dict], threshold: float = 1.2) -> list[dict]:
    """เก็บเฉพาะภาพที่ต่างจากภาพที่เก็บล่าสุด (ค่าเฉลี่ยความต่างของพิกเซล > threshold)"""
    out, last = [], None
    for f in frames:
        t = _thumb(f["path"])
        if last is None or ImageStat.Stat(ImageChops.difference(t, last)).mean[0] > threshold:
            out.append(f)
            last = t
        elif out:
            out[-1]["same_until"] = f["time"]
    return out


# ---------- 3: OCR ----------
def parse_tsv(tsv: str, min_conf: float = 55, min_word_conf: float = 40) -> tuple[str, float]:
    """แปลงผล TSV ของ Tesseract เป็นข้อความทีละบรรทัด + ค่าความมั่นใจเฉลี่ย
    ตัดคำที่ความมั่นใจต่ำมาก (มักเป็นลวดลาย/ขอบภาพที่ OCR เดาเป็นตัวอักษร) และบรรทัดที่เฉลี่ยต่ำ"""
    lines: dict[tuple, list] = {}
    for row in tsv.splitlines()[1:]:
        c = row.split("\t")
        if len(c) < 12 or c[0] != "5":
            continue
        word = c[11].strip()
        try:
            conf = float(c[10])
        except ValueError:
            continue
        if not word or conf < min_word_conf:
            continue
        key = (int(c[2]), int(c[3]), int(c[4]))
        lines.setdefault(key, []).append((int(c[6]), int(c[8]), int(c[9]), word, conf))
    out, confs = [], []
    for key in sorted(lines):
        ws = sorted(lines[key])
        mean = sum(w[4] for w in ws) / len(ws)
        text = ""
        for i, (left, width, height, word, _) in enumerate(ws):
            if i:
                pl, pw, ph = ws[i - 1][0], ws[i - 1][1], ws[i - 1][2]
                gap = left - (pl + pw)
                # ภาษาไทยไม่เว้นวรรคระหว่างคำ: เว้นวรรคเฉพาะเมื่อช่องห่างกว้างจริง
                text += " " if gap > 0.35 * max(height, ph, 1) else ""
            text += word
        letters = len(WORDY.findall(text))
        if mean < min_conf or letters < 3 or letters < 0.6 * len(text.replace(" ", "")):
            continue  # น่าจะเป็นลวดลาย/สัญลักษณ์ ไม่ใช่ข้อความ
        out.append(text)
        confs.append(mean)
    return "\n".join(out), (sum(confs) / len(confs) if confs else 0.0)


def prepare_image(path: Path) -> Path:
    """เตรียมภาพให้ OCR อ่านง่ายขึ้น: ขาวดำ + ยืดคอนทราสต์ + เน้นขอบตัวอักษร
    ภาพแนวตั้ง/เล็ก (ด้านยาว < 1600) ขยาย 1.5 เท่า ให้สระและวรรณยุกต์ไทยใหญ่พอ"""
    from PIL import ImageFilter, ImageOps
    out = path.with_name(path.stem + "_p.png")
    with Image.open(path) as im:
        g = ImageOps.autocontrast(im.convert("L"), cutoff=1)
        if max(g.size) < 1600:
            g = g.resize((int(g.width * 1.5), int(g.height * 1.5)), Image.LANCZOS)
        g.filter(ImageFilter.SHARPEN).save(out)
    return out


def ocr_image(path: Path) -> tuple[str, float]:
    try:
        src = prepare_image(path)
    except Exception:
        log.exception("prepare_image failed, ใช้ภาพเดิม")
        src = path
    r = subprocess.run(["tesseract", str(src), "stdout", "-l", "tha+eng", "--psm", "11", "tsv"],
                       capture_output=True, text=True, timeout=180)
    if r.returncode != 0:
        log.warning("tesseract failed: %s", r.stderr[-200:])
        return "", 0.0
    return parse_tsv(r.stdout)


# ---------- 4: รวมช่วงเวลา ----------
def merge_items(frames: list[dict], max_items: int = 400) -> list[dict]:
    items: list[dict] = []
    for f in frames:
        text, conf = f.get("text", ""), f.get("conf", 0.0)
        end = round(f.get("same_until", f["time"]) + f["step"], 2)
        if not text:
            continue
        prev = items[-1] if items else None
        if prev and fuzz.ratio(prev["text"], text) >= 88:
            prev["end"] = end
            if conf > prev["conf"]:
                prev["text"], prev["conf"] = text, conf
            continue
        items.append({"start": f["time"], "end": end, "text": text, "conf": conf})
        if len(items) >= max_items:
            break
    for it in items:
        it["conf"] = round(it["conf"], 1)
        it["low_confidence"] = it["conf"] < 70
        it["lang"] = "th" if THAI.search(it["text"]) else "en"
        it["issues"] = []
        it["checked"] = False
    return items


# ---------- 5: ตรวจคำผิด ----------
SYSTEM = (
    "คุณเป็นผู้ตรวจคำผิด (proofreader) ภาษาไทยและภาษาอังกฤษ สำหรับข้อความที่ปรากฏบนวิดีโอโฆษณา "
    "ข้อความได้มาจาก OCR จึงอาจมีตัวอักษรที่ OCR อ่านเพี้ยน ให้ชี้เฉพาะคำที่สะกดผิด พิมพ์ผิด วรรณยุกต์/สระผิด "
    "หรือชื่อแบรนด์/ชื่อเกมที่สะกดไม่ตรงกับรายการคำที่ถูกต้อง ห้ามแก้สำนวน ห้ามเสนอเขียนใหม่ทั้งประโยค "
    "ค่า wrong ต้องคัดลอกมาจากข้อความเดิมตรงตัวทุกตัวอักษร ถ้าไม่มีจุดผิดให้ issues เป็น [] "
    'ตอบเป็น JSON เท่านั้น: {"items":[{"i":0,"issues":[{"wrong":"...","suggest":"...","reason":"อธิบายสั้น ๆ ภาษาไทย","ocr_suspect":true}]}]} '
    "ใส่ ocr_suspect เป็น true ถ้าจุดนั้นน่าจะเกิดจาก OCR อ่านผิดมากกว่าผู้ทำวิดีโอพิมพ์ผิด"
)


def _batches(items: list[dict], limit: int = 2000):  # ก้อนเล็ก: ภาษาไทยกินโทเคนเยอะ โควตาฟรีต่อนาทีมีจำกัด
    cur, size = [], 0
    for i, it in enumerate(items):
        ln = f"[{i}] {it['text']}"
        if cur and size + len(ln) > limit:
            yield cur
            cur, size = [], 0
        cur.append((i, ln))
        size += len(ln)
    if cur:
        yield cur


def proofread(items: list[dict], llm: LLM | None, glossary: list[str] | None = None,
              on_progress: Callable[[float], None] | None = None) -> list[str]:
    """เติม issues ให้แต่ละรายการ คืนรายการหมายเหตุที่ต้องแจ้งผู้ใช้"""
    from .providers import ProviderError

    if not items:
        return []
    if llm is None:
        return ["ยังไม่ได้เชื่อมต่อ AI จึงแสดงเฉพาะข้อความที่อ่านได้ ยังไม่ได้ตรวจคำผิด"]
    gl = ", ".join(g for g in (glossary or []) if g)[:1500]
    batches = list(_batches(items))
    failed = 0
    for bi, batch in enumerate(batches):
        user = (f"รายการคำที่สะกดถูกต้องของแคมเปญ (ใช้อ้างอิง): {gl}\n\n" if gl else "") + \
            "ข้อความบนวิดีโอ:\n" + "\n".join(ln for _, ln in batch)
        data = None
        for attempt in range(4):
            try:
                raw = llm(SYSTEM, user)
                m = re.search(r"\{.*\}", raw, re.S)
                data = json.loads(m.group(0)) if m else None
                if data is None:
                    log.warning("proofread batch %d: AI ตอบไม่เป็น JSON: %r", bi, raw[:300])
                break
            except ProviderError as e:
                log.warning("proofread batch %d attempt %d: %s", bi, attempt + 1, e.message)
                if not e.retryable or attempt == 3:
                    break
                time.sleep(min(e.retry_after or 15 * (attempt + 1), 60))
            except Exception:
                log.exception("proofread batch %d: อ่านผลจาก AI ไม่ได้", bi)
                break
        if data is None:
            failed += len(batch)
        else:
            valid = {i for i, _ in batch}
            for row in data.get("items") or []:
                i = row.get("i") if isinstance(row, dict) else None
                if i not in valid:
                    continue
                text = items[i]["text"]
                issues = []
                for iss in row.get("issues") or []:
                    if not isinstance(iss, dict):
                        continue
                    wrong, sug = str(iss.get("wrong", "")).strip(), str(iss.get("suggest", "")).strip()
                    # ไม่เชื่อ AI ถ้าคำที่อ้างว่าผิดไม่มีอยู่จริงในข้อความ
                    if not wrong or wrong not in text or wrong == sug or len(issues) >= 10:
                        continue
                    reason = str(iss.get("reason", ""))[:200]
                    if iss.get("ocr_suspect"):
                        reason = (reason + " (อาจเป็น OCR อ่านผิด ดูภาพจริงยืนยัน)").strip()
                    issues.append({"wrong": wrong[:100], "suggest": sug[:100], "reason": reason})
                items[i]["issues"] = issues
            for i, _ in batch:
                items[i]["checked"] = True
        if on_progress:
            on_progress((bi + 1) / len(batches))
    if failed:
        return [f"ตรวจคำผิดไม่ครบ {failed} ช่วง (โควตา AI ฟรีเต็มหรือ AI ตอบผิดรูปแบบ) กด \"วิเคราะห์ใหม่\" ภายหลังเพื่อตรวจส่วนที่เหลือ"]
    return []


def run_ocr(src: Path, work: Path, duration: float, interval: float, max_frames: int,
            on_progress: Callable[[float], None] | None = None) -> list[dict]:
    """ขั้นที่ 1-4: คืนรายการข้อความบนวิดีโอพร้อมช่วงเวลา"""
    frames = changed_frames(extract_frames(src, work, duration, interval, max_frames))
    for n, f in enumerate(frames):
        f["text"], f["conf"] = ocr_image(f["path"])
        if on_progress and (n % 5 == 0 or n == len(frames) - 1):
            on_progress((n + 1) / max(1, len(frames)))
    shutil.rmtree(work, ignore_errors=True)
    return merge_items(frames)
