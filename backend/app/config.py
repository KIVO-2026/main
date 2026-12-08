from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", str_strip_whitespace=True)  # กันช่องว่าง/ขึ้นบรรทัดที่ติดมาตอนวางค่า

    secret_key: str = ""               # สุ่มยาว ๆ ใช้เซ็น token ล็อกอิน (Render สร้างให้อัตโนมัติ)
    token_hours: int = 72               # อยู่ในระบบได้นานกี่ชั่วโมงก่อนต้องล็อกอินใหม่
    bootstrap_admins: str = ""          # user:pass,user:pass สร้างผู้ดูแลระบบครั้งแรก
    database_url: str = "sqlite:///./local.db"
    groq_api_key: str = ""
    stt_model: str = "whisper-large-v3-turbo"
    llm_model: str = "llama-3.3-70b-versatile"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    cors_origins: str = "http://localhost:5500,http://127.0.0.1:5500"
    max_upload_mb: int = 200
    max_attempts: int = 3
    chunk_seconds: int = 600
    data_dir: str = "/tmp/kivo"
    run_worker: bool = True
    ocr_interval: float = 2.0      # ดึงภาพทุกกี่วินาทีเพื่ออ่านข้อความ
    ocr_max_frames: int = 300      # จำนวนภาพสูงสุดต่อคลิป (คลิปยาวจะเว้นช่วงห่างขึ้นอัตโนมัติ)

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
