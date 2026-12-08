import subprocess
import pytest
from app import media
from app.providers import parse_verbose_json


def test_parse_drive_url():
    fid = "1AbCdEfGhIjKlMnOpQrStUvWxYz_-12"
    assert media.parse_drive_url(f"https://drive.google.com/file/d/{fid}/view?usp=sharing") == fid
    assert media.parse_drive_url(f"https://drive.google.com/open?id={fid}") == fid
    for bad in ["https://example.com/x", "https://drive.google.com/drive/folders/abc123456789", "ไม่ใช่ลิงก์", ""]:
        with pytest.raises(media.MediaError):
            media.parse_drive_url(bad)


def test_extract_and_split_real_ffmpeg(tmp_path):
    src = tmp_path / "t.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=25",
                    "-f", "lavfi", "-i", "color=c=blue:s=64x64:d=25", "-shortest", str(src)], check=True)
    chunks = media.extract_and_split(src, tmp_path / "out", chunk_seconds=10)
    assert len(chunks) == 3
    assert chunks[0]["offset"] == 0
    assert abs(chunks[1]["offset"] - chunks[0]["duration"]) < 1e-6
    total = sum(c["duration"] for c in chunks)
    assert abs(total - 25) < 1.0


def test_no_audio_track(tmp_path):
    src = tmp_path / "silent.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=red:s=64x64:d=2", str(src)], check=True)
    with pytest.raises(media.MediaError):
        media.extract_and_split(src, tmp_path / "o2")


def test_corrupt_file(tmp_path):
    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"not a video")
    with pytest.raises(media.MediaError):
        media.extract_and_split(bad, tmp_path / "o3")


def test_parse_verbose_json_confidence_and_words():
    data = {"language": "thai", "segments": [
        {"start": 0, "end": 2, "text": " สวัสดี ", "avg_logprob": -0.2, "no_speech_prob": 0.01, "compression_ratio": 1.1},
        {"start": 2, "end": 4, "text": "เสียงไม่ชัด", "avg_logprob": -1.8, "no_speech_prob": 0.1, "compression_ratio": 1.0},
        {"start": 4, "end": 5, "text": "  "}],
        "words": [{"word": "สวัสดี", "start": 0.1, "end": 1.0}, {"word": "เสียง", "start": 2.1, "end": 3}]}
    r = parse_verbose_json(data)
    assert len(r["segments"]) == 2
    assert r["segments"][0]["low_confidence"] is False and r["segments"][1]["low_confidence"] is True
    assert r["segments"][0]["words"][0]["word"] == "สวัสดี" and len(r["segments"][1]["words"]) == 1
