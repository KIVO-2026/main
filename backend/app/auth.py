"""ระบบล็อกอินด้วยชื่อผู้ใช้ + รหัสผ่าน (ไม่ใช้อีเมล)

- รหัสผ่านเก็บเป็น scrypt hash (ไลบรารีมาตรฐานของ Python) ไม่เก็บรหัสจริง
- token เซ็นด้วย HMAC-SHA256 จาก SECRET_KEY อายุ TOKEN_HOURS ชั่วโมง
- เปลี่ยนรหัสผ่านแล้ว token เก่าใช้ไม่ได้ทันที (ผูกกับ hash ของรหัสผ่าน)
- กันการเดารหัส: ผิด 5 ครั้งติด ล็อก 5 นาที
- ผู้ดูแลระบบ (admin) สร้าง/ลบผู้ใช้ และตั้งรหัสผ่านใหม่ให้ผู้อื่นได้
"""
import base64
import hashlib
import hmac
import json
import re
import secrets
import time

from fastapi import Depends, Header, HTTPException
from sqlalchemy import func, select

from .config import get_settings
from .db import AppUser, get_session

USERNAME_RE = re.compile(r"^[a-z0-9._-]{3,50}$")
MIN_PASSWORD = 6


# ---------- รหัสผ่าน ----------
def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return "scrypt$16384$8$1$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(h).decode()


def verify_password(pw: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, h = stored.split("$")
        calc = hashlib.scrypt(pw.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(calc, base64.b64decode(h))
    except Exception:
        return False


def clean_username(u: str) -> str:
    u = (u or "").strip().lower()
    if not USERNAME_RE.match(u):
        raise HTTPException(400, "ชื่อผู้ใช้ต้องยาว 3–50 ตัว ใช้ได้เฉพาะ a-z, 0-9 และ . _ -")
    return u


def check_password(pw: str) -> str:
    if len(pw or "") < MIN_PASSWORD:
        raise HTTPException(400, f"รหัสผ่านต้องมีอย่างน้อย {MIN_PASSWORD} ตัวอักษร")
    if len(pw) > 200:
        raise HTTPException(400, "รหัสผ่านยาวเกินไป")
    return pw


# ---------- token ----------
def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _secret() -> bytes:
    key = get_settings().secret_key
    if not key:
        raise HTTPException(500, "เซิร์ฟเวอร์ยังไม่ได้ตั้งค่า SECRET_KEY")
    return key.encode()


def _pv(password_hash: str) -> str:
    """ลายนิ้วมือของรหัสผ่านปัจจุบัน: เปลี่ยนรหัสแล้ว token เก่าใช้ไม่ได้"""
    return hashlib.sha256(password_hash.encode()).hexdigest()[:12]


def make_token(user: AppUser) -> str:
    payload = {"uid": user.id, "pv": _pv(user.password_hash),
               "exp": int(time.time()) + get_settings().token_hours * 3600}
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    sig = _b64(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def read_token(token: str) -> dict:
    try:
        body, sig = token.split(".")
        good = _b64(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, good):
            raise ValueError
        data = json.loads(_unb64(body))
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(401, "เซสชันไม่ถูกต้อง กรุณาเข้าสู่ระบบใหม่")
    if data.get("exp", 0) < time.time():
        raise HTTPException(401, "เซสชันหมดอายุ กรุณาเข้าสู่ระบบใหม่")
    return data


def load_user(token: str) -> AppUser:
    data = read_token(token)
    with get_session() as db:
        u = db.get(AppUser, data.get("uid"))
        if not u or u.disabled or data.get("pv") != _pv(u.password_hash):
            raise HTTPException(401, "เซสชันหมดอายุ กรุณาเข้าสู่ระบบใหม่")
        return u


def _bearer(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "กรุณาเข้าสู่ระบบ")
    return authorization[7:].strip()


def current_account(authorization: str | None = Header(default=None)) -> AppUser:
    return load_user(_bearer(authorization))


def current_user(account: AppUser = Depends(current_account)) -> str:
    """คืน user_id (ใช้กรองข้อมูลของแต่ละคน)"""
    return account.id


def current_admin(account: AppUser = Depends(current_account)) -> AppUser:
    if not account.is_admin:
        raise HTTPException(403, "เฉพาะผู้ดูแลระบบเท่านั้น")
    return account


# ---------- กันเดารหัสผ่าน ----------
_fails: dict[str, list[float]] = {}
LOCK_AFTER, LOCK_SECONDS = 5, 300


def check_lock(key: str):
    now = time.time()
    hits = [t for t in _fails.get(key, []) if now - t < LOCK_SECONDS]
    _fails[key] = hits
    if len(hits) >= LOCK_AFTER:
        wait = int(LOCK_SECONDS - (now - hits[0])) // 60 + 1
        raise HTTPException(429, f"ใส่รหัสผิดหลายครั้ง กรุณารอประมาณ {wait} นาทีแล้วลองใหม่")


def record_fail(key: str):
    if len(_fails) > 5000:
        _fails.clear()
    _fails.setdefault(key, []).append(time.time())


def clear_fails(key: str):
    _fails.pop(key, None)


def login(username: str, password: str) -> tuple[str, AppUser]:
    key = (username or "").strip().lower()
    check_lock(key)
    with get_session() as db:
        u = db.scalar(select(AppUser).where(AppUser.username == key))
    if not u or u.disabled or not verify_password(password or "", u.password_hash):
        if not u:
            verify_password(password or "", _DUMMY)  # ใช้เวลาเท่ากัน ไม่ให้เดาได้ว่ามีชื่อผู้ใช้นี้หรือไม่
        record_fail(key)
        raise HTTPException(401, "ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง")
    clear_fails(key)
    return make_token(u), u


_DUMMY = hash_password(secrets.token_hex(8))


# ---------- สร้างผู้ดูแลระบบเริ่มต้น ----------
def bootstrap_admins():
    """BOOTSTRAP_ADMINS=user1:pass1,user2:pass2 สร้างบัญชี admin ถ้ายังไม่มี (ไม่เขียนทับบัญชีเดิม)
    สร้างเสร็จแล้วลบตัวแปรนี้ออกจาก Environment ได้"""
    raw = get_settings().bootstrap_admins.strip()
    if not raw:
        return []
    created = []
    with get_session() as db:
        for pair in raw.split(","):
            if ":" not in pair:
                continue
            name, pw = pair.split(":", 1)
            name = name.strip().lower()
            if not USERNAME_RE.match(name) or len(pw) < MIN_PASSWORD:
                continue
            if db.scalar(select(func.count()).select_from(AppUser).where(AppUser.username == name)):
                continue
            db.add(AppUser(username=name, password_hash=hash_password(pw), is_admin=True))
            created.append(name)
        db.commit()
    return created
