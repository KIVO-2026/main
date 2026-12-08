from app.keywords import analyze_keyword, analyze_keywords, find_matches
from app.compliance import evaluate_rules


def seg(text, start=0.0, end=5.0, words=None):
    d = {"text": text, "start": start, "end": end}
    if words:
        d["words"] = words
    return d


def test_exact_case_insensitive_and_count():
    segs = [seg("วันนี้เราจะแนะนำเกม Cabal Revolution"), seg("cabal revolution ดีมาก CABAL REVOLUTION", 5, 10)]
    r = analyze_keyword(segs, "Cabal Revolution")
    assert r["status"] == "found" and r["exact_count"] == 3 and r["similar_count"] == 0


def test_whole_word_for_english():
    r = analyze_keyword([seg("you can download it, downloaded already")], "download")
    assert r["exact_count"] == 1
    assert r["similar_count"] >= 1  # downloaded = ใกล้เคียง
    assert r["status"] == "found"


def test_space_variation_is_exact():
    assert analyze_keyword([seg("เล่น CabalRevolution กัน")], "Cabal Revolution")["exact_count"] == 1


def test_thai_keyword_with_asr_spaces():
    r = analyze_keyword([seg("สามารถ ดาวน์โหลด เกม ได้เลย")], "ดาวน์โหลดเกม")
    assert r["exact_count"] == 1


def test_similar_only():
    r = analyze_keyword([seg("ลองเล่น Cabel Revolutoin ดูนะ")], "Cabal Revolution")
    assert r["status"] == "similar_only" and r["similar_count"] == 1 and r["exact_count"] == 0


def test_not_found():
    r = analyze_keyword([seg("วันนี้อากาศดี")], "Entry Package")
    assert r["status"] == "not_found" and r["hits"] == []


def test_straddle_boundary():
    segs = [seg("แนะนำเกม Cabal"), seg("Revolution วันนี้", 5, 10)]
    r = analyze_keyword(segs, "Cabal Revolution")
    assert r["exact_count"] == 1 and r["hits"][0].get("straddles")


def test_dedup_keywords_and_blank():
    assert len(analyze_keywords([seg("test word")], ["Word", "word", "  ", ""])) == 1


def test_word_level_timestamp():
    words = [{"word": "วันนี้", "start": 1.0, "end": 1.5}, {"word": " Cabal", "start": 2.0, "end": 2.4},
             {"word": " Revolution", "start": 2.4, "end": 3.0}]
    r = analyze_keyword([seg("วันนี้ Cabal Revolution", 1.0, 3.0, words)], "Revolution")
    assert r["hits"][0]["time"] == 2.4


def test_word_level_fallback_when_mismatch():
    words = [{"word": "ไม่ตรง", "start": 9.0, "end": 9.5}]
    r = analyze_keyword([seg("hello Cabal", 1.0, 3.0, words)], "Cabal")
    assert r["hits"][0]["time"] == 1.0


def test_highlight_offsets_point_to_original_text():
    t = "Say DOWNLOAD now"
    h = find_matches(t, "download")[0]
    assert t[h["start"]:h["end"]] == "DOWNLOAD"


def test_rules_keyword_count_statuses():
    segs = [seg("Cabal Revolution Cabal Revolution")]
    mk = lambda n: [{"type": "keyword_count", "keyword": "Cabal Revolution", "min_count": n}]
    assert evaluate_rules(segs, mk(2))[0]["status"] == "pass"
    assert evaluate_rules(segs, mk(3))[0]["status"] == "partial"
    assert evaluate_rules([seg("nothing")], mk(1))[0]["status"] == "fail"
    assert evaluate_rules([seg("Cabel Revolutoin")], mk(1))[0]["status"] == "needs_review"


def test_semantic_requires_valid_evidence():
    segs = [seg("a"), seg("b")]
    rule = [{"type": "semantic", "description": "x"}]
    # AI บอกว่าผ่านแต่ไม่มีหลักฐาน -> ต้องไม่ผ่านอัตโนมัติ
    r = evaluate_rules(segs, rule, lambda s, u: '{"verdict":"pass","evidence":[],"reason":"ok"}')[0]
    assert r["status"] == "needs_review"
    # หลักฐานเลขบรรทัดที่ไม่มีจริงต้องถูกทิ้ง
    r = evaluate_rules(segs, rule, lambda s, u: '{"verdict":"pass","evidence":[99],"reason":"ok"}')[0]
    assert r["status"] == "needs_review" and r["evidence"] == []
    r = evaluate_rules(segs, rule, lambda s, u: 'xx {"verdict":"pass","evidence":[1],"reason":"ok"} yy')[0]
    assert r["status"] == "pass" and r["evidence"][0]["text"] == "b"
    # AI พัง/ตอบมั่ว
    assert evaluate_rules(segs, rule, lambda s, u: "ไม่ใช่ JSON")[0]["status"] == "needs_review"
    assert evaluate_rules(segs, rule, None)[0]["status"] == "needs_review"
