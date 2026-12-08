import subprocess
import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/t.db")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("RUN_WORKER", "false")
    monkeypatch.setenv("CHUNK_SECONDS", "10")
    monkeypatch.setenv("GROQ_API_KEY", "")
    from app import config, db
    config.get_settings.cache_clear()
    db.init_engine()
    db.create_all()
    return tmp_path


@pytest.fixture
def client(env):
    from app.main import app
    from app.auth import current_user
    state = {"user": "11111111-1111-1111-1111-111111111111"}
    app.dependency_overrides[current_user] = lambda: state["user"]
    with TestClient(app) as c:
        c.state = state
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def mp4(tmp_path):
    p = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=25",
                    "-f", "lavfi", "-i", "color=c=blue:s=64x64:d=25", "-shortest", str(p)], check=True)
    return p


class FakeSTT:
    def __init__(self):
        self.calls = 0
        self.prompts = []

    def __call__(self, path, language=None, prompt=None):
        self.calls += 1
        self.prompts.append(prompt)
        return {"language": "thai", "segments": [
            {"start": 1.0, "end": 4.0, "text": "วันนี้แนะนำเกม Cabal Revolution", "low_confidence": False,
             "words": [], "avg_logprob": -0.1, "no_speech_prob": 0.0},
            {"start": 4.0, "end": 6.0, "text": "ดาวน์โหลดได้เลย", "low_confidence": True,
             "words": [], "avg_logprob": -1.5, "no_speech_prob": 0.0}]}


@pytest.fixture
def stt(monkeypatch):
    from app import providers
    f = FakeSTT()
    monkeypatch.setattr(providers, "transcribe_chunk", f)
    return f


def run_queue():
    from app import worker
    n = 0
    while (vid := worker.claim_next()):
        worker.process_video(vid)
        n += 1
    return n
