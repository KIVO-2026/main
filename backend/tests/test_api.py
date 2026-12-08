import json
import time

import pytest
from app import providers, worker
from tests.conftest import run_queue

KW = json.dumps(["Cabal Revolution", "ดาวน์โหลด", "Entry Package"])
RULES = json.dumps([{"type": "keyword_count", "keyword": "Cabal Revolution", "min_count": 3, "label": "ชื่อเกม ≥3"},
                    {"type": "keyword_count", "keyword": "ดาวน์โหลด", "min_count": 1, "label": "Download"},
                    {"type": "semantic", "description": "พูดถึงโปรโมชั่น", "label": "โปรโมชั่น"}])


def up(client, mp4, **form):
    data = {"kol_name": "KOL A", "campaign_name": "CBT", "clip_title": "คลิป 1", "keywords": KW, "rules": RULES, **form}
    return client.post("/api/videos", files={"file": ("clip.mp4", mp4.read_bytes(), "video/mp4")}, data=data)


def test_full_pipeline(client, mp4, stt, env):
    r = up(client, mp4)
    assert r.status_code == 200 and r.json()["status"] == "queued"
    vid = r.json()["id"]
    assert run_queue() == 1
    d = client.get(f"/api/videos/{vid}").json()
    assert d["status"] == "done" and d["progress"] == 100
    # 25 วินาที / ท่อนละ 10 วินาที = 3 ท่อน, เวลาของท่อนถัดไปต้องถูกบวก offset
    assert stt.calls == 3
    starts = [s["start"] for s in d["transcript"]]
    assert starts[0] == 1.0 and 11.0 - 0.5 < starts[2] < 11.0 + 0.5 and starts == sorted(starts)
    assert "Cabal Revolution" in stt.prompts[0]  # ส่ง Keyword เป็น prompt ช่วยสะกด
    kr = {k["keyword"]: k for k in d["keyword_results"]}
    assert kr["Cabal Revolution"]["exact_count"] == 3 and kr["Entry Package"]["status"] == "not_found"
    assert kr["ดาวน์โหลด"]["status"] == "found"
    comp = d["compliance_results"]
    assert comp[0]["status"] == "pass" and comp[1]["status"] == "pass"
    assert comp[2]["status"] == "needs_review"  # ไม่มี GROQ key -> ไม่เดา ส่งให้คนตรวจ
    assert d["compliance_overall"] == "needs_review"
    assert not worker.video_dir(vid).exists()  # ลบไฟล์ชั่วคราวแล้ว


def test_dedup_reuses_transcript(client, mp4, stt):
    up(client, mp4)
    run_queue()
    calls = stt.calls
    r = up(client, mp4, clip_title="คลิปซ้ำ").json()
    assert r["reused_transcript"] is True
    run_queue()
    assert stt.calls == calls
    assert client.get(f"/api/videos/{r['id']}").json()["status"] == "done"


def test_user_isolation(client, mp4, stt):
    vid = up(client, mp4).json()["id"]
    run_queue()
    client.state["user"] = "22222222-2222-2222-2222-222222222222"
    assert client.get("/api/videos").json() == []
    assert client.get(f"/api/videos/{vid}").status_code == 404
    assert client.delete(f"/api/videos/{vid}").status_code == 404
    assert client.get("/api/dashboard").json()["total"] == 0
    assert client.get("/api/export/report").status_code == 404
    assert client.get("/api/videos/not-a-uuid").status_code == 404


def test_validation(client, mp4, env):
    r = client.post("/api/videos", files={"file": ("a.exe", b"x", "application/octet-stream")}, data={})
    assert r.status_code == 400
    from app.config import get_settings
    get_settings().max_upload_mb = 1
    r = client.post("/api/videos", files={"file": ("a.mp4", b"0" * (2 * 1024 * 1024), "video/mp4")}, data={})
    assert r.status_code == 413
    assert not any(worker.Path(get_settings().data_dir).glob("*")) if worker.Path(get_settings().data_dir).exists() else True
    r = up(client, mp4, rules=json.dumps([{"type": "bad"}]))
    assert r.status_code == 400
    assert up(client, mp4, review_date="31-12-2026").status_code == 400


def test_failure_retry_and_file_loss(client, mp4, monkeypatch, env):
    monkeypatch.setattr(time, "sleep", lambda s: None)
    n = {"c": 0}

    def boom(*a, **k):
        n["c"] += 1
        raise providers.ProviderError("โควตาเต็ม", retryable=True, retry_after=1)
    monkeypatch.setattr(providers, "transcribe_chunk", boom)
    from app.config import get_settings
    get_settings().max_attempts = 2
    vid = up(client, mp4).json()["id"]
    run_queue()
    d = client.get(f"/api/videos/{vid}").json()
    assert d["status"] == "failed" and n["c"] == 2 and "โควตาเต็ม" in d["error_message"]
    # ไฟล์ชั่วคราวถูกลบหลังล้มเหลว จึงให้ลองใหม่ไม่ได้ ต้องอัปโหลดใหม่
    assert client.post(f"/api/videos/{vid}/retry").status_code == 409


def test_non_retryable_error_fails_immediately(client, mp4, monkeypatch, env):
    def bad(*a, **k):
        raise providers.ProviderError("API Key ไม่ถูกต้อง")
    monkeypatch.setattr(providers, "transcribe_chunk", bad)
    vid = up(client, mp4).json()["id"]
    run_queue()
    d = client.get(f"/api/videos/{vid}").json()
    assert d["status"] == "failed" and d["attempts"] == 1


def test_corrupt_file_message(client, env, stt):
    r = client.post("/api/videos", files={"file": ("x.mp4", b"not video", "video/mp4")}, data={})
    run_queue()
    d = client.get(f"/api/videos/{r.json()['id']}").json()
    assert d["status"] == "failed" and "ไม่สำเร็จ" in d["error_message"] or "ไม่พบ" in d["error_message"]


def test_reanalyze_after_config_change_no_stt(client, mp4, stt):
    vid = up(client, mp4).json()["id"]
    run_queue()
    calls = stt.calls
    r = client.put(f"/api/videos/{vid}/config", json={"keywords": ["Revolution", "เกม"], "rules": []})
    assert r.json()["status"] == "queued"
    run_queue()
    d = client.get(f"/api/videos/{vid}").json()
    assert stt.calls == calls and [k["keyword"] for k in d["keyword_results"]] == ["Revolution", "เกม"]
    assert d["compliance_results"] == []


def test_semantic_rule_with_llm(client, mp4, stt, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "x")
    from app import config
    config.get_settings().groq_api_key = "x"
    monkeypatch.setattr(providers, "llm_complete",
                        lambda s, u: '{"verdict":"pass","evidence":[1],"reason":"พูดถึงโปรโมชั่น"}')
    vid = up(client, mp4).json()["id"]
    run_queue()
    c = client.get(f"/api/videos/{vid}").json()["compliance_results"][2]
    assert c["status"] == "pass" and c["ai_judged"] and c["evidence"][0]["text"] == "ดาวน์โหลดได้เลย"


def test_templates_crud(client):
    t = client.post("/api/templates", json={"name": "ชุด CBT", "keywords": ["CBT", "cbt", "OBT"]}).json()
    assert t["keywords"] == ["CBT", "OBT"]
    assert client.put(f"/api/templates/{t['id']}", json={"name": "ใหม่", "keywords": ["A"]}).json()["name"] == "ใหม่"
    assert len(client.get("/api/templates").json()) == 1
    client.state["user"] = "22222222-2222-2222-2222-222222222222"
    assert client.get("/api/templates").json() == []
    assert client.delete(f"/api/templates/{t['id']}").status_code == 404
    client.state["user"] = "11111111-1111-1111-1111-111111111111"
    assert client.delete(f"/api/templates/{t['id']}").status_code == 200


def test_search_dashboard_delete(client, mp4, stt):
    a = up(client, mp4, kol_name="สมชาย").json()["id"]
    up(client, mp4, kol_name="Mary", clip_title="อีกคลิป")
    assert client.get("/api/dashboard").json()["processing"] == 2
    run_queue()
    assert [v["kol_name"] for v in client.get("/api/videos", params={"q": "สมช"}).json()] == ["สมชาย"]
    d = client.get("/api/dashboard").json()
    assert d["total"] == 2 and d["done"] == 2 and d["keywords_found"] == 4 and d["keywords_not_found"] == 2
    assert client.delete(f"/api/videos/{a}").status_code == 200
    assert client.get("/api/dashboard").json()["total"] == 1


def test_exports(client, mp4, stt):
    vid = up(client, mp4, kol_name="=HYPERLINK(1)").json()["id"]
    run_queue()
    r = client.get("/api/export/report", params={"format": "csv"})
    assert r.status_code == 200 and r.content.startswith(b"\xef\xbb\xbf")
    text = r.content.decode("utf-8-sig")
    assert "Cabal Revolution" in text and "'=HYPERLINK(1)" in text and "ไม่พบ" in text and "00:00:01" in text
    assert client.get("/api/export/report", params={"format": "csv", "sheet": "compliance"}).status_code == 200
    x = client.get("/api/export/report", params={"format": "xlsx"})
    from openpyxl import load_workbook
    import io
    wb = load_workbook(io.BytesIO(x.content))
    assert wb.sheetnames == ["Keyword", "Compliance"] and wb["Keyword"].max_row > 3
    t = client.get(f"/api/videos/{vid}/transcript.txt")
    assert "00:00:01 - 00:00:04" in t.text and "[ไม่มั่นใจ/ฟังไม่ชัด]" in t.text


def test_drive(client, env, stt, monkeypatch, mp4):
    assert client.post("/api/videos/drive", json={"drive_url": "https://evil.com/x"}).status_code == 400
    url = "https://drive.google.com/file/d/1AbCdEfGhIjKlMnOpQrStUvWxYz_-12/view"
    r = client.post("/api/videos/drive", json={"drive_url": url, "kol_name": "D", "keywords": ["Cabal"]})
    assert r.status_code == 200
    from app import media
    monkeypatch.setattr(media, "download_drive", lambda fid, dest, mx: dest.write_bytes(mp4.read_bytes()))
    run_queue()
    assert client.get(f"/api/videos/{r.json()['id']}").json()["status"] == "done"
    # สิทธิ์เข้าถึงไม่ได้ -> ข้อความชัดเจน ไม่ลองซ้ำ
    r2 = client.post("/api/videos/drive", json={"drive_url": url}).json()["id"]

    def denied(*a, **k):
        raise media.MediaError("ไฟล์นี้ไม่ได้แชร์แบบ 'ทุกคนที่มีลิงก์'")
    monkeypatch.setattr(media, "download_drive", denied)
    run_queue()
    d = client.get(f"/api/videos/{r2}").json()
    assert d["status"] == "failed" and "ทุกคนที่มีลิงก์" in d["error_message"] and d["attempts"] == 1


def test_recover_on_startup(client, env):
    from app.db import Video, get_session
    with get_session() as db:
        v = Video(user_id="11111111-1111-1111-1111-111111111111", source_type="upload", status="processing")
        db.add(v)
        db.commit()
        vid = v.id
    worker.recover_on_startup()
    d = client.get(f"/api/videos/{vid}").json()
    assert d["status"] == "failed" and "อัปโหลดใหม่" in d["error_message"]


def test_auth_required(env):
    from app.main import app
    from fastapi.testclient import TestClient
    with TestClient(app) as c:
        assert c.get("/api/videos").status_code == 401
        assert c.get("/api/health").json()["ffmpeg"] is True


def test_background_worker_loop_end_to_end(env, mp4, stt):
    """รัน worker จริงใน lifespan: อัปโหลดแล้วรอจนเสร็จเอง (ไม่เรียกฟังก์ชันด้วยมือ)"""
    from fastapi.testclient import TestClient
    from app import config
    from app.auth import current_user
    from app.main import app
    config.get_settings().run_worker = True
    app.dependency_overrides[current_user] = lambda: "11111111-1111-1111-1111-111111111111"
    try:
        with TestClient(app) as c:
            vid = c.post("/api/videos", files={"file": ("c.mp4", mp4.read_bytes(), "video/mp4")},
                         data={"keywords": '["Cabal"]'}).json()["id"]
            for _ in range(60):
                st = c.get(f"/api/videos/{vid}").json()["status"]
                if st in ("done", "failed"):
                    break
                time.sleep(0.5)
            assert st == "done"
    finally:
        app.dependency_overrides.clear()
