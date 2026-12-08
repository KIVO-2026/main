# KIVO

**EVERY WORD, IN ONE PLACE.**

Turn videos into searchable text. Watch less. Find more.


KIVO คือพื้นที่ทำงานสำหรับรีวิวคลิปวิดีโอ เปลี่ยนเสียงพูดเป็นข้อความที่ค้นหาได้ และจัดเก็บ Transcript ไว้ที่เดียว: ถอดเสียงไทย/อังกฤษพร้อม Timestamp · ตรวจ Keyword (ตรงตัว + ใกล้เคียง) · ตรวจตาม Brief (Compliance) · **Proof Read ข้อความบนวิดีโอ** · ส่งออก Excel / CSV / TXT

ทุกบริการที่ใช้เป็น **แพ็กเกจฟรี** และสมัครด้วย **บัญชีส่วนตัวของคุณเอง** (ดู [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md))

## โครงสร้าง

```
kol-video-checker/
├─ frontend/                 เว็บ (HTML/CSS/JS ล้วน ไม่ต้อง build) → Deploy บน GitHub Pages
│  ├─ index.html
│  ├─ css/style.css
│  └─ js/
│     ├─ config.js          ★ ใส่ URL ของ Backend ตรงนี้ (อย่างเดียว)
│     ├─ api.js             เชื่อม Backend + ล็อกอินชื่อผู้ใช้/รหัสผ่าน
│     ├─ fx.js              พื้นหลังหิมะเคลื่อนไหว (ปิดได้ในหน้าตั้งค่า)
│     ├─ util.js, editors.js, pages.js, detail.js, app.js
├─ backend/                  Python FastAPI → Deploy บน Render (Docker)
│  ├─ app/                   main.py (API), auth.py (ล็อกอิน/สิทธิ์ admin), worker.py (คิว), media.py (FFmpeg/Drive),
│  │                         providers.py (Groq), keywords.py, compliance.py, ocr.py, exports.py
│  ├─ schema.sql             ★ รันใน SQL Editor ของ Supabase ส่วนตัว
│  ├─ .env.example           ★ ตัวอย่างค่าตั้งค่า (ของจริงใส่ใน Render)
│  ├─ Dockerfile             ติดตั้ง FFmpeg + Tesseract OCR (ไทย/อังกฤษ) ให้อัตโนมัติ
│  ├─ requirements.txt
│  └─ tests/
├─ render.yaml               ตั้งค่า Render (Blueprint)
└─ docs/DEPLOYMENT.md        วิธี Deploy ทีละขั้น
```

## ระบบทำงานอย่างไร

1. ผู้ใช้ล็อกอินด้วย **ชื่อผู้ใช้ + รหัสผ่าน** (ไม่ใช้อีเมล) → Backend ตรวจ แล้วออก token ที่เซ็นด้วย SECRET_KEY
2. อัปโหลดไฟล์ / วางลิงก์ Google Drive → Backend เก็บไฟล์ชั่วคราว เข้าคิวในฐานข้อมูล
3. Worker หยิบคิวทีละคลิป: FFmpeg แยกเสียง → แบ่งท่อนละ 10 นาที → Groq Whisper ถอดเสียง (มี Timestamp ระดับคำ)
4. **Proof Read**: FFmpeg ดึงภาพทุก 2 วินาที → Tesseract OCR อ่านข้อความไทย+อังกฤษ → Groq LLM ชี้คำสะกดผิด (ต้องอ้างคำที่มีอยู่จริงเท่านั้น)
5. วิเคราะห์ Keyword (ตรงตัว / ใกล้เคียง) และเงื่อนไข Compliance (เงื่อนไขเชิงความหมายใช้ AI + ประโยคอ้างอิงให้คนตรวจซ้ำ)
6. **ลบไฟล์วิดีโอบนเซิร์ฟเวอร์ทิ้งทันที** เก็บเฉพาะข้อความและผลตรวจ

## ความปลอดภัย / ความเป็นส่วนตัว

- API Key ของ Groq, รหัสฐานข้อมูล อยู่ใน Environment ของ Render เท่านั้น ไม่มีในโค้ดฝั่งเว็บ
- ใน `config.js` มีแค่ URL ของ Backend ไม่มีคีย์ใด ๆ · ตารางใน Supabase ปิดด้วย RLS เข้าถึงจากภายนอกไม่ได้
- รหัสผ่านเก็บเป็น scrypt hash · ผิด 5 ครั้งล็อก 5 นาที · admin จัดการผู้ใช้ได้ในหน้า "ตั้งค่าระบบ"
- ข้อมูลทั้งหมดอยู่ใน Supabase ส่วนตัวที่คุณเชื่อมเอง ไม่ผ่านพื้นที่เก็บข้อมูลของ Claude หรือบัญชีทีม
- ข้อมูลแต่ละบัญชีแยกกัน Backend กรอง `user_id` ทุกคำสั่ง
- ไฟล์ `.env` อยู่ใน `.gitignore` ห้าม commit
- เว็บเก็บสำเนาวิดีโอไว้ใน**เบราว์เซอร์ของผู้ใช้เอง** (IndexedDB) เพื่อเปิดเล่นคู่ Transcript ลบได้ที่ "ตั้งค่าระบบ"

## ข้อจำกัดที่ควรรู้ (แพ็กเกจฟรี)

| เรื่อง | ข้อจำกัด |
|---|---|
| Render ฟรี | เซิร์ฟเวอร์หลับเมื่อไม่มีคนใช้ 15 นาที ปลุกครั้งแรกใช้ ~1 นาที · ไม่มีดิสก์ถาวร (ถ้ารีสตาร์ทระหว่างรอคิว ต้องอัปโหลดใหม่) · **เปิดหน้าเว็บค้างไว้ระหว่างประมวลผล** เพื่อไม่ให้เซิร์ฟเวอร์หลับกลางทาง |
| Groq ฟรี | จำกัดจำนวนครั้ง/นาที และชั่วโมงเสียงต่อวัน ถ้าเต็มระบบจะรอแล้วลองใหม่เอง |
| Supabase ฟรี | ฐานข้อมูล 500 MB · โปรเจกต์ถูกพักถ้าไม่มีการใช้งาน 7 วัน (กด Restore ได้) |
| Google Drive | ดาวน์โหลดได้เฉพาะไฟล์ที่แชร์ "ทุกคนที่มีลิงก์" ไฟล์ส่วนตัวให้ดาวน์โหลดแล้วอัปโหลดเอง |
| OCR | ฟอนต์ตกแต่ง ตัวเล็ก หรือพื้นหลังลาย อาจอ่านผิด ผล Proof Read เป็น "จุดที่ควรตรวจ" ต้องดูภาพจริงยืนยัน |

## รันทดสอบในเครื่อง (สำหรับนักพัฒนา)

ต้องมี Python 3.12, FFmpeg และ Tesseract (ภาษา tha + eng)

```bash
cd backend
pip install -r requirements.txt
pytest                      # ทดสอบระบบ (ใช้ SQLite + ถอดเสียงจำลอง ไม่เรียก API จริง)
cp .env.example .env        # ใส่ค่าจริงของคุณ
uvicorn app.main:app --reload --port 8000
```

แล้วเปิด `frontend/` ด้วย web server ใดก็ได้ (เช่น `python -m http.server 5500` ในโฟลเดอร์ frontend) และตั้ง `API_BASE` ใน `config.js` เป็น `http://localhost:8000`

> การเปิด `index.html` ตรง ๆ โดยยังไม่ได้ตั้งค่า `config.js` จะเห็นหน้า "ยังไม่ได้ตั้งค่าการเชื่อมต่อ" ใช้งาน AI/Backend ไม่ได้จนกว่าจะเชื่อมกับเซิร์ฟเวอร์ที่ Deploy แล้ว
