import csv
import io

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from .compliance import fmt_ts

STATUS_TH = {"found": "พบ", "similar_only": "พบแบบใกล้เคียง", "not_found": "ไม่พบ",
             "pass": "ผ่าน", "fail": "ไม่ผ่าน", "partial": "พบข้อมูลบางส่วน", "needs_review": "ต้องตรวจสอบเพิ่มเติม"}
KW_HEADER = ["ชื่อ KOL", "แคมเปญ", "ชื่อคลิป", "วันที่ตรวจสอบ", "Keyword", "สถานะ", "จำนวนครั้งที่พบ (ตรงตัว)",
             "จำนวนครั้งที่พบ (ใกล้เคียง)", "ชนิดที่พบ", "Timestamp", "ประโยคที่พบ"]
PR_HEADER = ["ชื่อ KOL", "แคมเปญ", "ชื่อคลิป", "เวลาเริ่ม", "เวลาสิ้นสุด", "ข้อความบนวิดีโอ (OCR)", "คำที่น่าจะผิด",
             "คำที่ควรเป็น", "เหตุผล", "OCR ไม่มั่นใจ"]
CP_HEADER = ["ชื่อ KOL", "แคมเปญ", "ชื่อคลิป", "เงื่อนไข", "ผลตรวจ", "หมายเหตุ", "ให้ AI วิเคราะห์", "Timestamp", "ประโยคอ้างอิง"]
TR_HEADER = ["ชื่อ KOL", "แคมเปญ", "ชื่อคลิป", "เวลาเริ่ม", "เวลาสิ้นสุด", "ข้อความ", "ไม่มั่นใจ/ฟังไม่ชัด",
             "avg_logprob (ยิ่งใกล้ 0 ยิ่งมั่นใจ)", "no_speech_prob (โอกาสเป็นช่วงเงียบ)", "compression_ratio (สูง = ข้อความวนซ้ำ)"]


def _num(x):
    return round(x, 3) if isinstance(x, (int, float)) else ""


def transcript_rows(videos) -> list[list]:
    rows = []
    for v in videos:
        base = [v.kol_name, v.campaign_name, v.clip_title]
        for s in v.transcript or []:
            rows.append(base + [fmt_ts(s["start"]), fmt_ts(s["end"]), s["text"],
                                "ใช่" if s.get("low_confidence") else "",
                                _num(s.get("avg_logprob")), _num(s.get("no_speech_prob")), _num(s.get("compression_ratio"))])
    return rows


def safe(v):
    """ป้องกัน CSV/Excel formula injection"""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def keyword_rows(videos) -> list[list]:
    rows = []
    for v in videos:
        base = [v.kol_name, v.campaign_name, v.clip_title, v.review_date or ""]
        for k in v.keyword_results or []:
            head = base + [k["keyword"], STATUS_TH[k["status"]], k["exact_count"], k["similar_count"]]
            if not k["hits"]:
                rows.append(head + ["", "", ""])
            for h in k["hits"]:
                rows.append(head + ["ตรงตัว" if h["type"] == "exact" else "ใกล้เคียง", fmt_ts(h["time"]), h["text"]])
    return rows


def compliance_rows(videos) -> list[list]:
    rows = []
    for v in videos:
        base = [v.kol_name, v.campaign_name, v.clip_title]
        for c in v.compliance_results or []:
            r = c["rule"]
            label = r.get("label") or r.get("keyword") or r.get("phrase") or r.get("description") or ""
            head = base + [label, STATUS_TH.get(c["status"], c["status"]), c.get("note", ""),
                           "ใช่" if c.get("ai_judged") else "ไม่ใช่"]
            if not c["evidence"]:
                rows.append(head + ["", ""])
            for e in c["evidence"]:
                rows.append(head + [fmt_ts(e["time"]), e["text"]])
    return rows


def proofread_rows(videos) -> list[list]:
    rows = []
    for v in videos:
        base = [v.kol_name, v.campaign_name, v.clip_title]
        for it in (v.ocr_results or {}).get("items", []):
            head = base + [fmt_ts(it["start"]), fmt_ts(it["end"]), it["text"]]
            low = "ใช่" if it.get("low_confidence") else ""
            if not it.get("issues"):
                rows.append(head + ["", "", "" if it.get("checked") else "ยังไม่ได้ตรวจคำผิด", low])
            for iss in it.get("issues", []):
                rows.append(head + [iss["wrong"], iss["suggest"], iss.get("reason", ""), low])
    return rows


def to_csv(header, rows) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    for r in rows:
        w.writerow([safe(c) for c in r])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")  # BOM ให้ Excel เปิดภาษาไทยถูกต้อง


def to_xlsx(videos) -> bytes:
    wb = Workbook()
    fill = PatternFill("solid", fgColor="1F3A5F")
    for title, header, rows in (("Keyword", KW_HEADER, keyword_rows(videos)),
                                ("Compliance", CP_HEADER, compliance_rows(videos)),
                                ("Proof Read", PR_HEADER, proofread_rows(videos)),
                                ("Transcript", TR_HEADER, transcript_rows(videos))):
        ws = wb.active if title == "Keyword" else wb.create_sheet(title)
        ws.title = title
        ws.append(header)
        for c in ws[1]:
            c.font, c.fill = Font(bold=True, color="FFFFFF"), fill
        for r in rows:
            ws.append([safe(c) for c in r])
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = min(60, max(12, max(len(str(c.value or "")) for c in col[:50]) + 2))
        ws.freeze_panes = "A2"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def transcript_txt(v) -> bytes:
    lines = [f"KOL: {v.kol_name}", f"แคมเปญ: {v.campaign_name}", f"คลิป: {v.clip_title}", ""]
    for s in v.transcript or []:
        flag = "  [ไม่มั่นใจ/ฟังไม่ชัด]" if s.get("low_confidence") else ""
        lines += [f"{fmt_ts(s['start'])} - {fmt_ts(s['end'])}{flag}", s["text"], ""]
    return "\n".join(lines).encode("utf-8")
