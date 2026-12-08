import asyncio
import json
import logging
import shutil
import uuid
from contextlib import asynccontextmanager
from datetime import date
from urllib.parse import quote

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import defer

from . import exports, media, ocr, worker
from . import auth
from .auth import current_account, current_admin, current_user
from .config import get_settings
from .db import AppUser, KeywordTemplate, Video, create_all, get_session, init_engine

ALLOWED_EXT = {".mp4", ".mov", ".webm", ".mp3", ".m4a", ".wav", ".ogg", ".aac"}
PRIORITY = ["fail", "needs_review", "partial", "pass"]


# ---------- ตัวช่วยตรวจข้อมูลนำเข้า ----------
class Rule(BaseModel):
    type: str = Field(pattern="^(keyword_count|phrase|semantic)$")
    label: str = Field(default="", max_length=200)
    keyword: str = Field(default="", max_length=200)
    min_count: int = Field(default=1, ge=1, le=1000)
    phrase: str = Field(default="", max_length=500)
    description: str = Field(default="", max_length=1000)


def clean_keywords(items) -> list[str]:
    out, seen = [], set()
    for k in items or []:
        k = str(k).strip()[:200]
        if k and k.casefold() not in seen:
            seen.add(k.casefold())
            out.append(k)
    if len(out) > 200:
        raise HTTPException(400, "ใส่ Keyword ได้ไม่เกิน 200 คำต่อคลิป")
    return out


def clean_rules(items) -> list[dict]:
    if len(items or []) > 50:
        raise HTTPException(400, "ใส่เงื่อนไขได้ไม่เกิน 50 ข้อต่อคลิป")
    out = []
    for r in items or []:
        try:
            rule = Rule(**r).model_dump()
        except Exception:
            raise HTTPException(400, "รูปแบบเงื่อนไขตรวจสอบไม่ถูกต้อง")
        need = {"keyword_count": "keyword", "phrase": "phrase", "semantic": "description"}[rule["type"]]
        if not rule[need].strip():
            raise HTTPException(400, "เงื่อนไขตรวจสอบต้องไม่ว่าง")
        out.append(rule)
    return out


def parse_json_field(raw: str | None, default):
    if not raw:
        return default
    try:
        return json.loads(raw)
    except Exception:
        raise HTTPException(400, "รูปแบบข้อมูลไม่ถูกต้อง")


def overall(results) -> str | None:
    sts = {c["status"] for c in results or []}
    for p in PRIORITY:
        if p in sts:
            return p
    return None


def summary(v: Video) -> dict:
    kr = v.keyword_results or []
    return {
        "id": v.id, "kol_name": v.kol_name, "campaign_name": v.campaign_name, "clip_title": v.clip_title,
        "review_date": v.review_date, "source_type": v.source_type, "source_url": v.source_url,
        "original_filename": v.original_filename,
        "status": v.status, "stage": v.stage, "progress": v.progress, "error_message": v.error_message,
        "attempts": v.attempts, "duration_sec": v.duration_sec, "detected_language": v.detected_language,
        "keywords_found": sum(1 for k in kr if k["status"] != "not_found"),
        "keywords_total": len(kr), "compliance_overall": overall(v.compliance_results),
        "proofread": bool(v.proofread),
        "proofread_issues": sum(1 for it in (v.ocr_results or {}).get("items", []) if it.get("issues")),
        "created_at": v.created_at.isoformat() if v.created_at else None,
    }


def detail(v: Video) -> dict:
    return {**summary(v), "transcript": v.transcript, "keywords": v.keywords, "rules": v.rules,
            "keyword_results": v.keyword_results, "compliance_results": v.compliance_results,
            "ocr_results": v.ocr_results}


def owned(db, video_id: str, user: str) -> Video:
    try:
        v = db.get(Video, video_id)
    except Exception:
        v = None
    if not v or v.user_id != user:
        raise HTTPException(404, "ไม่พบคลิปนี้")
    return v


def valid_date(d: str | None) -> str | None:
    if not d:
        return date.today().isoformat()
    try:
        return date.fromisoformat(d).isoformat()
    except ValueError:
        raise HTTPException(400, "รูปแบบวันที่ไม่ถูกต้อง (ใช้ ปปปป-ดด-วว)")


def new_video(user, kol, campaign, clip, review_date, language, keywords, rules, proofread=True, **extra) -> Video:
    return Video(id=str(uuid.uuid4()), user_id=user, kol_name=kol.strip()[:200], campaign_name=campaign.strip()[:200],
                 clip_title=clip.strip()[:300], review_date=valid_date(review_date),
                 language_hint=(language or None) if language in ("th", "en", None, "") else None,
                 keywords=clean_keywords(keywords), rules=clean_rules(rules), proofread=bool(proofread), **extra)


# ---------- แอป ----------
@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    init_engine()
    if s.database_url.startswith("sqlite"):
        create_all()
    try:
        made = auth.bootstrap_admins()
        if made:
            logging.getLogger("auth").info("created admin accounts: %s", ", ".join(made))
    except Exception:
        logging.getLogger("auth").exception("bootstrap admins failed (ได้รัน schema.sql แล้วหรือยัง?)")
    stop = asyncio.Event()
    task = asyncio.create_task(worker.worker_loop(stop)) if s.run_worker else None
    yield
    stop.set()
    if task:
        await task


app = FastAPI(title="KIVO API", lifespan=lifespan)


# จับ error ที่ไม่คาดคิดให้ตอบ 500 แบบมี CORS header (ไม่งั้นเบราว์เซอร์จะเห็นเป็น "เชื่อมต่อไม่ได้")
# ต้องประกาศก่อน CORSMiddleware เพื่อให้อยู่ "ข้างใน" CORS
@app.middleware("http")
async def catch_errors(request, call_next):
    try:
        return await call_next(request)
    except Exception:
        logging.getLogger("api").exception("unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse({"detail": "เซิร์ฟเวอร์ขัดข้อง"}, status_code=500)


app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_list, allow_methods=["*"],
                   allow_headers=["Authorization", "Content-Type"])
logging.basicConfig(level=logging.INFO)


@app.get("/api/health")
def health():
    s = get_settings()
    return {"ok": True, "ffmpeg": media.have_ffmpeg(), "stt_configured": bool(s.groq_api_key),
            "llm_model": s.llm_model, "stt_model": s.stt_model, "max_upload_mb": s.max_upload_mb,
            "ocr": ocr.have_ocr()}


# ---------- บัญชีผู้ใช้ ----------
def user_out(u: AppUser) -> dict:
    return {"id": u.id, "username": u.username, "is_admin": bool(u.is_admin), "disabled": bool(u.disabled),
            "created_at": u.created_at.isoformat() if u.created_at else None}


class LoginIn(BaseModel):
    username: str = Field(max_length=100)
    password: str = Field(max_length=200)


@app.post("/api/auth/login")
def do_login(body: LoginIn):
    token, u = auth.login(body.username, body.password)
    return {"token": token, "user": user_out(u), "expires_in": get_settings().token_hours * 3600}


@app.get("/api/me")
def me(account: AppUser = Depends(current_account)):
    return user_out(account)


class PasswordIn(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(max_length=200)


@app.post("/api/me/password")
def change_password(body: PasswordIn, account: AppUser = Depends(current_account)):
    if not auth.verify_password(body.current_password, account.password_hash):
        raise HTTPException(400, "รหัสผ่านปัจจุบันไม่ถูกต้อง")
    with get_session() as db:
        u = db.get(AppUser, account.id)
        u.password_hash = auth.hash_password(auth.check_password(body.new_password))
        db.commit()
        return {"token": auth.make_token(u), "user": user_out(u)}


class UserIn(BaseModel):
    username: str = Field(max_length=100)
    password: str = Field(max_length=200)
    is_admin: bool = False


class UserUpdate(BaseModel):
    password: str | None = Field(default=None, max_length=200)
    is_admin: bool | None = None
    disabled: bool | None = None


@app.get("/api/users")
def list_users(admin: AppUser = Depends(current_admin)):
    with get_session() as db:
        return [user_out(u) for u in db.scalars(select(AppUser).order_by(AppUser.created_at))]


@app.post("/api/users")
def create_user(body: UserIn, admin: AppUser = Depends(current_admin)):
    name = auth.clean_username(body.username)
    with get_session() as db:
        if db.scalar(select(AppUser).where(AppUser.username == name)):
            raise HTTPException(409, "มีชื่อผู้ใช้นี้แล้ว")
        u = AppUser(username=name, password_hash=auth.hash_password(auth.check_password(body.password)),
                    is_admin=body.is_admin)
        db.add(u)
        db.commit()
        return user_out(u)


def _active_admins(db) -> int:
    return sum(1 for u in db.scalars(select(AppUser).where(AppUser.is_admin.is_(True))) if not u.disabled)


@app.put("/api/users/{uid}")
def update_user(uid: str, body: UserUpdate, admin: AppUser = Depends(current_admin)):
    with get_session() as db:
        u = db.get(AppUser, uid)
        if not u:
            raise HTTPException(404, "ไม่พบผู้ใช้นี้")
        losing_admin = (body.is_admin is False and u.is_admin) or (body.disabled is True and u.is_admin and not u.disabled)
        if losing_admin and _active_admins(db) <= 1:
            raise HTTPException(409, "ต้องมีผู้ดูแลระบบอย่างน้อย 1 บัญชี")
        if u.id == admin.id and (body.disabled or body.is_admin is False):
            raise HTTPException(409, "ปิดหรือถอดสิทธิ์บัญชีของตัวเองไม่ได้")
        if body.password is not None:
            u.password_hash = auth.hash_password(auth.check_password(body.password))
        if body.is_admin is not None:
            u.is_admin = body.is_admin
        if body.disabled is not None:
            u.disabled = body.disabled
        db.commit()
        return user_out(u)


@app.delete("/api/users/{uid}")
def delete_user(uid: str, admin: AppUser = Depends(current_admin)):
    with get_session() as db:
        u = db.get(AppUser, uid)
        if not u:
            raise HTTPException(404, "ไม่พบผู้ใช้นี้")
        if u.id == admin.id:
            raise HTTPException(409, "ลบบัญชีของตัวเองไม่ได้")
        if u.is_admin and not u.disabled and _active_admins(db) <= 1:
            raise HTTPException(409, "ต้องมีผู้ดูแลระบบอย่างน้อย 1 บัญชี")
        vids = [v.id for v in db.scalars(select(Video).where(Video.user_id == u.id))]
        for v in db.scalars(select(Video).where(Video.user_id == u.id)):
            db.delete(v)
        for t in db.scalars(select(KeywordTemplate).where(KeywordTemplate.user_id == u.id)):
            db.delete(t)
        db.delete(u)
        db.commit()
    for vid in vids:
        shutil.rmtree(worker.video_dir(vid), ignore_errors=True)
    return {"deleted": True}


@app.post("/api/videos")
async def upload_video(
    file: UploadFile = File(...), kol_name: str = Form(""), campaign_name: str = Form(""),
    clip_title: str = Form(""), review_date: str = Form(""), language: str = Form(""),
    keywords: str = Form("[]"), rules: str = Form("[]"), proofread: str = Form("true"),
    user: str = Depends(current_user),
):
    s = get_settings()
    name = file.filename or "video"
    ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in ALLOWED_EXT:
        raise HTTPException(400, "ไม่รองรับไฟล์ชนิดนี้ รองรับ MP4, MOV, WebM (และไฟล์เสียง MP3, M4A, WAV)")
    v = new_video(user, kol_name, campaign_name, clip_title, review_date, language,
                  parse_json_field(keywords, []), parse_json_field(rules, []),
                  proofread=proofread.strip().lower() in ("1", "true", "yes", "on"),
                  source_type="upload", original_filename=name[:300])
    d = worker.video_dir(v.id)
    d.mkdir(parents=True, exist_ok=True)
    src, size, limit = worker.source_file(v.id), 0, s.max_upload_mb * 1024 * 1024
    try:
        with open(src, "wb") as f:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, f"ไฟล์ใหญ่เกิน {s.max_upload_mb} MB")
                f.write(chunk)
        if size == 0:
            raise HTTPException(400, "ไฟล์ว่างเปล่า")
        v.file_size, v.file_hash = size, media.sha256_file(src)
    except Exception:
        shutil.rmtree(d, ignore_errors=True)
        raise
    reused = False
    with get_session() as db:
        prev = db.scalar(select(Video).where(Video.user_id == user, Video.file_hash == v.file_hash,
                                             Video.status == "done", Video.transcript.is_not(None)).limit(1))
        if prev:  # ไฟล์เดิมเคยถอดเสียงแล้ว ใช้ผลเดิม ประหยัดโควตา
            v.transcript, v.detected_language, v.duration_sec = prev.transcript, prev.detected_language, prev.duration_sec
            if v.proofread and prev.ocr_results and prev.ocr_results.get("items"):
                v.ocr_results = prev.ocr_results
            if not v.proofread or v.ocr_results:
                shutil.rmtree(d, ignore_errors=True)  # ไม่ต้อง OCR แล้ว ลบไฟล์ทันที
            reused = True
        db.add(v)
        db.commit()
        return {**summary(v), "reused_transcript": reused}


class DriveIn(BaseModel):
    drive_url: str
    kol_name: str = ""
    campaign_name: str = ""
    clip_title: str = ""
    review_date: str = ""
    language: str = ""
    keywords: list[str] = []
    rules: list[dict] = []
    proofread: bool = True


@app.post("/api/videos/drive")
def add_drive(body: DriveIn, user: str = Depends(current_user)):
    try:
        media.parse_drive_url(body.drive_url)
    except media.MediaError as e:
        raise HTTPException(400, e.message)
    v = new_video(user, body.kol_name, body.campaign_name, body.clip_title, body.review_date, body.language,
                  body.keywords, body.rules, proofread=body.proofread, source_type="drive", source_url=body.drive_url.strip())
    with get_session() as db:
        db.add(v)
        db.commit()
        return summary(v)


class LinkIn(DriveIn):
    drive_url: str = ""
    url: str


@app.post("/api/videos/link")
def add_social_link(body: LinkIn, user: str = Depends(current_user)):
    """ลิงก์คลิปจาก YouTube / TikTok / Instagram / Facebook (ดึงด้วย yt-dlp ในคิว)"""
    try:
        media.social_platform(body.url)
    except media.MediaError as e:
        raise HTTPException(400, e.message)
    v = new_video(user, body.kol_name, body.campaign_name, body.clip_title, body.review_date, body.language,
                  body.keywords, body.rules, proofread=body.proofread, source_type="social", source_url=body.url.strip())
    with get_session() as db:
        db.add(v)
        db.commit()
        return summary(v)


@app.get("/api/videos")
def list_videos(q: str = "", status: str = "", limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                user: str = Depends(current_user)):
    stmt = select(Video).where(Video.user_id == user).options(defer(Video.transcript))
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Video.kol_name.ilike(like), Video.campaign_name.ilike(like), Video.clip_title.ilike(like)))
    if status in ("queued", "processing", "done", "failed"):
        stmt = stmt.where(Video.status == status)
    with get_session() as db:
        rows = db.scalars(stmt.order_by(Video.created_at.desc()).limit(limit).offset(offset)).all()
        return [summary(v) for v in rows]


@app.get("/api/videos/{video_id}")
def get_video(video_id: str, user: str = Depends(current_user)):
    with get_session() as db:
        return detail(owned(db, video_id, user))


class ConfigIn(BaseModel):
    keywords: list[str] | None = None
    rules: list[dict] | None = None
    kol_name: str | None = None
    campaign_name: str | None = None
    clip_title: str | None = None
    review_date: str | None = None


@app.put("/api/videos/{video_id}/config")
def update_config(video_id: str, body: ConfigIn, user: str = Depends(current_user)):
    """แก้ Keyword/เงื่อนไข/ข้อมูลคลิป แล้ววิเคราะห์ใหม่โดยไม่ถอดเสียงซ้ำ"""
    with get_session() as db:
        v = owned(db, video_id, user)
        if v.status == "processing":
            raise HTTPException(409, "คลิปกำลังประมวลผล กรุณารอสักครู่")
        if body.keywords is not None:
            v.keywords = clean_keywords(body.keywords)
        if body.rules is not None:
            v.rules = clean_rules(body.rules)
        for f in ("kol_name", "campaign_name", "clip_title"):
            val = getattr(body, f)
            if val is not None:
                setattr(v, f, val.strip()[:300])
        if body.review_date is not None:
            v.review_date = valid_date(body.review_date)
        if v.transcript and (body.keywords is not None or body.rules is not None):
            v.status, v.stage, v.progress, v.attempts = "queued", "queued", 0, 0
        db.commit()
        return summary(v)


@app.post("/api/videos/{video_id}/retry")
def retry_video(video_id: str, user: str = Depends(current_user)):
    with get_session() as db:
        v = owned(db, video_id, user)
        if v.status != "failed":
            raise HTTPException(409, "ลองใหม่ได้เฉพาะคลิปที่ประมวลผลล้มเหลว")
        if not v.transcript and v.source_type == "upload" and not worker.source_file(v.id).exists():
            raise HTTPException(409, "ไฟล์ชั่วคราวหมดอายุแล้ว กรุณาอัปโหลดคลิปนี้ใหม่")
        v.status, v.stage, v.progress, v.attempts, v.error_message = "queued", "queued", 0, 0, None
        db.commit()
        return summary(v)


@app.delete("/api/videos/{video_id}")
def delete_video(video_id: str, user: str = Depends(current_user)):
    with get_session() as db:
        v = owned(db, video_id, user)
        if v.status == "processing":
            raise HTTPException(409, "คลิปกำลังประมวลผล ลบไม่ได้ในขณะนี้")
        db.delete(v)
        db.commit()
    shutil.rmtree(worker.video_dir(video_id), ignore_errors=True)
    return {"deleted": True}


# ---------- ชุด Keyword (Template) ----------
class TemplateIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    keywords: list[str] = []
    rules: list[dict] = []


def tpl_out(t: KeywordTemplate):
    return {"id": t.id, "name": t.name, "keywords": t.keywords, "rules": t.rules}


@app.get("/api/templates")
def list_templates(user: str = Depends(current_user)):
    with get_session() as db:
        return [tpl_out(t) for t in db.scalars(select(KeywordTemplate).where(KeywordTemplate.user_id == user)
                                               .order_by(KeywordTemplate.name))]


@app.post("/api/templates")
def create_template(body: TemplateIn, user: str = Depends(current_user)):
    t = KeywordTemplate(user_id=user, name=body.name.strip(), keywords=clean_keywords(body.keywords),
                        rules=clean_rules(body.rules))
    with get_session() as db:
        db.add(t)
        db.commit()
        return tpl_out(t)


def _tpl(db, tid, user):
    try:
        t = db.get(KeywordTemplate, tid)
    except Exception:
        t = None
    if not t or t.user_id != user:
        raise HTTPException(404, "ไม่พบชุด Keyword นี้")
    return t


@app.put("/api/templates/{tid}")
def update_template(tid: str, body: TemplateIn, user: str = Depends(current_user)):
    with get_session() as db:
        t = _tpl(db, tid, user)
        t.name, t.keywords, t.rules = body.name.strip(), clean_keywords(body.keywords), clean_rules(body.rules)
        db.commit()
        return tpl_out(t)


@app.delete("/api/templates/{tid}")
def delete_template(tid: str, user: str = Depends(current_user)):
    with get_session() as db:
        db.delete(_tpl(db, tid, user))
        db.commit()
    return {"deleted": True}


# ---------- ภาพรวม ----------
@app.get("/api/dashboard")
def dashboard(user: str = Depends(current_user)):
    with get_session() as db:
        rows = db.scalars(select(Video).where(Video.user_id == user).options(defer(Video.transcript))
                          .order_by(Video.created_at.desc())).all()
        found = missing = 0
        for v in rows:
            for k in v.keyword_results or []:
                if k["status"] == "not_found":
                    missing += 1
                else:
                    found += 1
        return {
            "total": len(rows), "done": sum(v.status == "done" for v in rows),
            "processing": sum(v.status in ("queued", "processing") for v in rows),
            "failed": sum(v.status == "failed" for v in rows),
            "keywords_found": found, "keywords_not_found": missing,
            "recent": [summary(v) for v in rows[:10]],
        }


# ---------- Export ----------
def _selected(db, user, ids: str):
    stmt = select(Video).where(Video.user_id == user, Video.status == "done")
    wanted = [i for i in ids.split(",") if i.strip()]
    if wanted:
        stmt = stmt.where(Video.id.in_(wanted))
    rows = db.scalars(stmt.order_by(Video.created_at.desc())).all()
    if not rows:
        raise HTTPException(404, "ไม่มีคลิปที่ตรวจสอบเสร็จแล้วสำหรับส่งออก")
    return rows


def _download(data: bytes, filename: str, mime: str):
    return Response(data, media_type=mime,
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"})


@app.get("/api/export/report")
def export_report(format: str = Query("xlsx", pattern="^(xlsx|csv)$"), sheet: str = Query("keyword", pattern="^(keyword|compliance|proofread)$"),
                  ids: str = "", user: str = Depends(current_user)):
    with get_session() as db:
        vids = _selected(db, user, ids)
        if format == "xlsx":
            return _download(exports.to_xlsx(vids), "kivo-report.xlsx",
                             "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        if sheet == "keyword":
            data = exports.to_csv(exports.KW_HEADER, exports.keyword_rows(vids))
        elif sheet == "proofread":
            data = exports.to_csv(exports.PR_HEADER, exports.proofread_rows(vids))
        else:
            data = exports.to_csv(exports.CP_HEADER, exports.compliance_rows(vids))
        return _download(data, f"kivo-{sheet}.csv", "text/csv; charset=utf-8")


@app.get("/api/videos/{video_id}/transcript.txt")
def export_transcript(video_id: str, user: str = Depends(current_user)):
    with get_session() as db:
        v = owned(db, video_id, user)
        if not v.transcript:
            raise HTTPException(409, "คลิปนี้ยังไม่มี Transcript")
        return _download(exports.transcript_txt(v), f"transcript-{v.clip_title or v.id}.txt", "text/plain; charset=utf-8")
