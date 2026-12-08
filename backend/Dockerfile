FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg tesseract-ocr tesseract-ocr-tha tesseract-ocr-eng && rm -rf /var/lib/apt/lists/*
# Deno: ตัวรัน JavaScript ที่ yt-dlp เวอร์ชันใหม่ต้องใช้กับ YouTube (ฟรี, ไฟล์เดียว)
COPY --from=denoland/deno:bin /deno /usr/local/bin/deno
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
ENV PYTHONUNBUFFERED=1
# Render กำหนดพอร์ตผ่านตัวแปร PORT ; ใช้ worker เดียว เพราะคิวทำงานในโปรเซสนี้
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
