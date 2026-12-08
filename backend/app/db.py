"""ตารางฐานข้อมูล (SQLAlchemy) — ต้องตรงกับ schema.sql"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, Integer, String, Text, Uuid, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from .config import get_settings


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _uid() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


class AppUser(Base):
    __tablename__ = "app_users"
    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=_uid)
    username: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    disabled: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Video(Base):
    __tablename__ = "videos"
    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=_uid)
    user_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    kol_name: Mapped[str] = mapped_column(String(200), default="")
    campaign_name: Mapped[str] = mapped_column(String(200), default="")
    clip_title: Mapped[str] = mapped_column(String(300), default="")
    review_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    source_type: Mapped[str] = mapped_column(String(20), default="upload")  # upload | drive
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    original_filename: Mapped[str | None] = mapped_column(String(300), nullable=True)
    file_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    file_size: Mapped[int] = mapped_column(Integer, default=0)
    duration_sec: Mapped[float | None] = mapped_column(Float, nullable=True)
    language_hint: Mapped[str | None] = mapped_column(String(10), nullable=True)
    detected_language: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # queued | processing | done | failed
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    stage: Mapped[str] = mapped_column(String(30), default="queued")
    progress: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    transcript: Mapped[list | None] = mapped_column(JSON, nullable=True)
    keywords: Mapped[list] = mapped_column(JSON, default=list)
    rules: Mapped[list] = mapped_column(JSON, default=list)
    keyword_results: Mapped[list | None] = mapped_column(JSON, nullable=True)
    compliance_results: Mapped[list | None] = mapped_column(JSON, nullable=True)
    proofread: Mapped[bool] = mapped_column(Boolean, default=True)
    ocr_results: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class KeywordTemplate(Base):
    __tablename__ = "keyword_templates"
    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=_uid)
    user_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    name: Mapped[str] = mapped_column(String(200))
    keywords: Mapped[list] = mapped_column(JSON, default=list)
    rules: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


_engine = None
_Session = None


def init_engine(url: str | None = None):
    global _engine, _Session
    url = url or get_settings().database_url
    kwargs = {}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        # รองรับ Supabase pooler (ไม่ใช้ prepared statements)
        kwargs["connect_args"] = {"prepare_threshold": None}
        kwargs["pool_pre_ping"] = True
        kwargs["pool_size"] = 5
    _engine = create_engine(url, **kwargs)
    _Session = sessionmaker(_engine, expire_on_commit=False)
    return _engine


def get_session():
    if _Session is None:
        init_engine()
    return _Session()


def create_all():
    """ใช้เฉพาะตอนทดสอบ/SQLite — บน Supabase ให้รัน schema.sql"""
    if _engine is None:
        init_engine()
    Base.metadata.create_all(_engine)
