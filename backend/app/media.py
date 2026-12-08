"""จัดการไฟล์: FFmpeg แยกเสียง/แบ่งท่อน, hash, ดาวน์โหลดจาก Google Drive"""
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx


class MediaError(Exception):
    """ข้อผิดพลาดที่มีข้อความภาษาไทยพร้อมแสดงให้ผู้ใช้"""

    def __init__(self, message: str, retryable: bool = False):
        super().__init__(message)
        self.message = message
        self.retryable = retryable


def have_ffmpeg() -> bool:
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def probe_duration(path: Path) -> float:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
        capture_output=True, text=True, timeout=60,
    )
    try:
        return float(json.loads(r.stdout)["format"]["duration"])
    except Exception:
        raise MediaError("อ่านความยาวไฟล์ไม่ได้ ไฟล์อาจเสียหายหรือไม่ใช่ไฟล์เสียง/วิดีโอ")


def extract_and_split(src: Path, out_dir: Path, chunk_seconds: int = 600) -> list[dict]:
    """แยกเสียง -> mono 16kHz mp3 32kbps -> แบ่งท่อนละ chunk_seconds
    คืน [{path, offset, duration}] โดย offset คำนวณจากความยาวจริงของแต่ละท่อน"""
    if not have_ffmpeg():
        raise MediaError("เซิร์ฟเวอร์ไม่มี FFmpeg")
    out_dir.mkdir(parents=True, exist_ok=True)
    pattern = str(out_dir / "chunk_%03d.mp3")
    r = subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000",
         "-c:a", "libmp3lame", "-b:a", "32k", "-f", "segment",
         "-segment_time", str(chunk_seconds), "-reset_timestamps", "1", pattern],
        capture_output=True, text=True, timeout=3600,
    )
    files = sorted(out_dir.glob("chunk_*.mp3"))
    if r.returncode != 0 or not files:
        err = (r.stderr or "")[-300:]
        if "does not contain any stream" in err or "Output file #0 does not contain" in err:
            raise MediaError("ไม่พบแทร็กเสียงในไฟล์นี้")
        raise MediaError("แปลงไฟล์เสียงไม่สำเร็จ ไฟล์อาจเสียหายหรือไม่รองรับ")
    chunks, offset = [], 0.0
    for f in files:
        d = probe_duration(f)
        chunks.append({"path": f, "offset": offset, "duration": d})
        offset += d
    return chunks


# ---------- Google Drive ----------
_ID_PATTERNS = [r"/file/d/([A-Za-z0-9_-]{10,})", r"/d/([A-Za-z0-9_-]{10,})"]


def parse_drive_url(url: str) -> str:
    u = urlparse((url or "").strip())
    if u.scheme not in ("http", "https") or u.netloc not in ("drive.google.com", "docs.google.com"):
        raise MediaError("ลิงก์ไม่ใช่ Google Drive กรุณาวางลิงก์จาก drive.google.com")
    if "/folders/" in u.path:
        raise MediaError("ลิงก์นี้เป็นโฟลเดอร์ กรุณาวางลิงก์ของไฟล์วิดีโอแต่ละไฟล์")
    for p in _ID_PATTERNS:
        m = re.search(p, u.path)
        if m:
            return m.group(1)
    q = parse_qs(u.query).get("id")
    if q and re.fullmatch(r"[A-Za-z0-9_-]{10,}", q[0]):
        return q[0]
    raise MediaError("อ่านรหัสไฟล์จากลิงก์ไม่ได้ กรุณาใช้ลิงก์แบบ drive.google.com/file/d/…")


def download_drive(file_id: str, dest: Path, max_bytes: int) -> None:
    """ดาวน์โหลดไฟล์ที่แชร์แบบ 'ทุกคนที่มีลิงก์' เท่านั้น
    ไฟล์ส่วนตัวต้องใช้ OAuth ซึ่งระบบเวอร์ชันนี้ยังไม่รองรับ จึงแจ้งผู้ใช้ให้เปลี่ยนสิทธิ์หรืออัปโหลดเอง"""
    url = f"https://drive.usercontent.google.com/download?id={file_id}&export=download&confirm=t"
    try:
        with httpx.stream("GET", url, follow_redirects=True, timeout=60) as r:
            if r.status_code in (401, 403, 404):
                raise MediaError("เข้าถึงไฟล์ไม่ได้ ไฟล์อาจเป็นส่วนตัวหรือถูกลบ "
                                 "กรุณาตั้งสิทธิ์เป็น 'ทุกคนที่มีลิงก์' หรือดาวน์โหลดแล้วอัปโหลดเอง")
            ctype = r.headers.get("content-type", "")
            if "text/html" in ctype:
                body = r.read().decode("utf-8", "ignore").lower()
                if "quota" in body or "too many users" in body:
                    raise MediaError("Google Drive จำกัดการดาวน์โหลดไฟล์นี้ชั่วคราว กรุณาลองใหม่ภายหลังหรืออัปโหลดเอง",
                                     retryable=True)
                raise MediaError("ไฟล์นี้ไม่ได้แชร์แบบ 'ทุกคนที่มีลิงก์' ระบบจึงดาวน์โหลดไม่ได้ "
                                 "กรุณาปรับสิทธิ์การแชร์หรืออัปโหลดไฟล์จากเครื่อง")
            size = 0
            with open(dest, "wb") as f:
                for chunk in r.iter_bytes(1024 * 256):
                    size += len(chunk)
                    if size > max_bytes:
                        raise MediaError(f"ไฟล์ใหญ่เกินกำหนด ({max_bytes // 1024 // 1024} MB)")
                    f.write(chunk)
    except httpx.HTTPError:
        raise MediaError("เชื่อมต่อ Google Drive ไม่สำเร็จ กรุณาลองใหม่", retryable=True)
    if size == 0:
        raise MediaError("ดาวน์โหลดได้ไฟล์ว่าง ตรวจสอบสิทธิ์การแชร์ของลิงก์")


# ---------- ลิงก์โซเชียล (YouTube / TikTok / Instagram / Facebook) ผ่าน yt-dlp ----------
SOCIAL_HOSTS = {
    "youtube.com": "YouTube", "youtu.be": "YouTube",
    "tiktok.com": "TikTok",
    "instagram.com": "Instagram",
    "facebook.com": "Facebook", "fb.watch": "Facebook", "fb.com": "Facebook",
}


def social_platform(url: str) -> str:
    """คืนชื่อแพลตฟอร์ม ถ้าไม่ใช่ลิงก์ที่รองรับให้แจ้ง error"""
    u = urlparse((url or "").strip())
    host = (u.hostname or "").lower()
    if u.scheme in ("http", "https"):
        for h, name in SOCIAL_HOSTS.items():
            if host == h or host.endswith("." + h):
                return name
    raise MediaError("รองรับลิงก์จาก YouTube, TikTok, Instagram และ Facebook เท่านั้น")


def _social_error(platform: str, msg: str) -> MediaError:
    m = msg.lower()
    tail = " กรุณาดาวน์โหลดคลิปแล้วอัปโหลดจากเครื่อง หรือขอไฟล์/ลิงก์ Google Drive จาก KOL"
    if any(k in m for k in ("sign in", "log in", "login", "not a bot", "cookies", "authentication", "rate-limit", "429")):
        return MediaError(f"{platform} ไม่อนุญาตให้เซิร์ฟเวอร์ดึงคลิปนี้อัตโนมัติ (ต้องล็อกอิน/ถูกบล็อก)." + tail)
    if any(k in m for k in ("private", "unavailable", "removed", "not available", "does not exist", "404")):
        return MediaError(f"เข้าถึงคลิปบน {platform} ไม่ได้ คลิปอาจเป็นส่วนตัว ถูกลบ หรือจำกัดภูมิภาค." + tail)
    if "unsupported url" in m:
        return MediaError(f"ลิงก์นี้ไม่ใช่ลิงก์คลิปวิดีโอของ {platform} ที่ระบบรู้จัก (เช่น ลิงก์โปรไฟล์หรือเพลย์ลิสต์)")
    return MediaError(f"ดึงคลิปจาก {platform} ไม่สำเร็จ." + tail)


YT_COOKIE_SECRET = Path("/etc/secrets/youtube-cookies.txt")


def _youtube_cookie_copy(work: Path) -> Path | None:
    """Render เก็บ Secret File แบบอ่านอย่างเดียว แต่ yt-dlp ต้องเขียน cookies กลับ จึงคัดลอกไปไฟล์ชั่วคราว"""
    if not YT_COOKIE_SECRET.is_file():
        return None
    dst = work / "cookies-yt.txt"
    shutil.copyfile(YT_COOKIE_SECRET, dst)
    return dst


def download_social(url: str, dest: Path, max_bytes: int) -> None:
    """ดาวน์โหลดคลิปสาธารณะด้วย yt-dlp (ไม่ล็อกอินบัญชีใด ๆ)
    บางแพลตฟอร์มบล็อกเซิร์ฟเวอร์คลาวด์ จึงต้องแจ้งผู้ใช้ให้อัปโหลดเองเมื่อดึงไม่ได้"""
    import logging

    import yt_dlp

    log = logging.getLogger("media")
    platform = social_platform(url)
    base = dest.with_name("social")
    opts = {
        "outtmpl": str(base) + ".%(ext)s",
        # ไม่เกิน 720p พอสำหรับถอดเสียงและอ่านข้อความ ประหยัดเวลา/พื้นที่
        "format": "bv*[height<=720]+ba/b[height<=720]/bv*+ba/b",
        "merge_output_format": "mp4",
        "max_filesize": max_bytes,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "socket_timeout": 30,
        "retries": 2,
        "cachedir": False,
        "noprogress": True,
    }
    attempts = [dict(opts)]
    if platform == "YouTube":
        # (1) ไม่ใช้บัญชี: ลองเข้าแบบไคลเอนต์อื่น (ทีวี/มือถือ/Safari) บางแบบอาจไม่ถูกขอให้ล็อกอิน
        for clients in (["tv_simply"], ["mweb"], ["web_safari"], ["android_vr"]):
            attempts.append({**opts, "extractor_args": {"youtube": {"player_client": clients}}})
        # (2) ไม่บังคับ: cookies จากบัญชี Google สำรองที่ผู้ดูแลเลือกเพิ่มเองเป็น Secret File ใน Render
        ck = _youtube_cookie_copy(dest.parent)
        if ck:
            attempts.append({**opts, "cookiefile": str(ck)})
    last_err = ""
    for i, o in enumerate(attempts):
        try:
            with yt_dlp.YoutubeDL(o) as ydl:
                ydl.extract_info(url.strip(), download=True)
            if i:
                log.info("yt-dlp %s succeeded on attempt %d (%s)", platform, i + 1,
                         "cookies" if "cookiefile" in o else o.get("extractor_args"))
            last_err = ""
            break
        except Exception as e:  # yt_dlp.utils.DownloadError และอื่น ๆ
            last_err = str(e)
            log.warning("yt-dlp failed for %s (attempt %d/%d): %s", platform, i + 1, len(attempts), last_err[:400])
            for f in dest.parent.glob("social.*"):
                f.unlink(missing_ok=True)
            m = last_err.lower()
            if any(k in m for k in ("private", "removed", "does not exist", "unsupported url")):
                break  # ลองแบบอื่นก็ไม่ช่วย
    for f in dest.parent.glob("cookies-*.txt"):
        f.unlink(missing_ok=True)
    if last_err:
        raise _social_error(platform, last_err)
    files = [f for f in dest.parent.glob("social.*") if not f.name.endswith((".part", ".ytdl"))]
    if not files:
        raise MediaError(f"ไฟล์จาก {platform} ใหญ่เกินกำหนด ({max_bytes // 1024 // 1024} MB) หรือดาวน์โหลดไม่สำเร็จ")
    best = max(files, key=lambda f: f.stat().st_size)
    if best.stat().st_size > max_bytes:
        raise MediaError(f"ไฟล์ใหญ่เกินกำหนด ({max_bytes // 1024 // 1024} MB)")
    best.replace(dest)
    for f in files:
        if f != best:
            f.unlink(missing_ok=True)
