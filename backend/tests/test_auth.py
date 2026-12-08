"""ทดสอบระบบล็อกอินชื่อผู้ใช้ + รหัสผ่าน และการจัดการผู้ใช้"""
import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def raw(env, monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "test-secret-key-for-unit-tests-only-1234567890")
    monkeypatch.setenv("BOOTSTRAP_ADMINS", "boss:bosspass1,bad name:x")
    from app import auth, config
    config.get_settings.cache_clear()
    auth._fails.clear()
    from app.main import app
    with TestClient(app) as c:
        yield c


def login(c, u, p):
    return c.post("/api/auth/login", json={"username": u, "password": p})


def h(tok):
    return {"Authorization": "Bearer " + tok}


def test_password_hash_roundtrip():
    from app.auth import hash_password, verify_password
    s = hash_password("abc123")
    assert s != "abc123" and verify_password("abc123", s) and not verify_password("abc124", s)


def test_bootstrap_and_login(raw):
    r = login(raw, "BOSS", "bosspass1")  # ชื่อผู้ใช้ไม่สนตัวพิมพ์ใหญ่/เล็ก
    assert r.status_code == 200
    tok = r.json()["token"]
    me = raw.get("/api/me", headers=h(tok)).json()
    assert me["username"] == "boss" and me["is_admin"] is True
    assert login(raw, "boss", "wrong").status_code == 401
    assert login(raw, "nobody", "x").status_code == 401
    assert raw.get("/api/me").status_code == 401
    assert raw.get("/api/me", headers=h(tok + "x")).status_code == 401


def test_lockout(raw):
    for _ in range(5):
        assert login(raw, "boss", "nope").status_code == 401
    assert login(raw, "boss", "bosspass1").status_code == 429


def test_admin_manages_users_and_isolation(raw):
    admin = login(raw, "boss", "bosspass1").json()["token"]
    r = raw.post("/api/users", json={"username": "kit", "password": "kitpass1"}, headers=h(admin))
    assert r.status_code == 200 and r.json()["is_admin"] is False
    assert raw.post("/api/users", json={"username": "kit", "password": "kitpass1"}, headers=h(admin)).status_code == 409
    assert raw.post("/api/users", json={"username": "x", "password": "kitpass1"}, headers=h(admin)).status_code == 400
    assert raw.post("/api/users", json={"username": "short", "password": "123"}, headers=h(admin)).status_code == 400
    kit = login(raw, "kit", "kitpass1").json()["token"]
    assert raw.get("/api/users", headers=h(kit)).status_code == 403
    raw.post("/api/templates", json={"name": "A", "keywords": ["x"]}, headers=h(admin))
    assert raw.get("/api/templates", headers=h(kit)).json() == []
    # เปลี่ยนรหัสแล้ว token เก่าใช้ไม่ได้
    r = raw.post("/api/me/password", json={"current_password": "kitpass1", "new_password": "newpass9"}, headers=h(kit))
    assert r.status_code == 200
    assert raw.get("/api/me", headers=h(kit)).status_code == 401
    assert raw.get("/api/me", headers=h(r.json()["token"])).status_code == 200
    # ระงับบัญชี
    uid = r.json()["user"]["id"]
    raw.put(f"/api/users/{uid}", json={"disabled": True}, headers=h(admin))
    assert login(raw, "kit", "newpass9").status_code == 401


def test_last_admin_protected(raw):
    admin = login(raw, "boss", "bosspass1").json()
    uid = admin["user"]["id"]
    assert raw.put(f"/api/users/{uid}", json={"is_admin": False}, headers=h(admin["token"])).status_code == 409
    assert raw.delete(f"/api/users/{uid}", headers=h(admin["token"])).status_code == 409
