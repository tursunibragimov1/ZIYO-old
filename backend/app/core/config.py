from functools import lru_cache
from typing import Annotated, List, Optional
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from pydantic import Field, field_validator


def _parse_str_list(v) -> List[str]:
    if isinstance(v, list):
        return [str(x).strip() for x in v if str(x).strip()]
    if isinstance(v, str):
        s = v.strip()
        if not s:
            return []
        if s.startswith("["):
            import json
            try:
                parsed = json.loads(s)
                if isinstance(parsed, list):
                    return [str(x).strip() for x in parsed if str(x).strip()]
            except Exception:
                pass
        return [x.strip() for x in s.split(",") if x.strip()]
    return []


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env", "backend/.env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # App
    APP_NAME: str = "ZIYO+"
    APP_VERSION: str = "2.0.0"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"

    # Server
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    # Database
    DATABASE_URL: str = "sqlite+aiosqlite:///./ziyo.db"
    DATABASE_ECHO: bool = False

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"

    # Celery
    CELERY_BROKER_URL: str = "redis://localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/2"

    # Security
    SECRET_KEY: str = Field(default="dev-only-change-me-in-production", description="Must be set in .env")
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    BCRYPT_ROUNDS: int = 12

    # CORS
    CORS_ORIGINS: Annotated[List[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://localhost:8000"]
    )

    # File Upload
    MAX_FILE_SIZE: int = 50 * 1024 * 1024  # 50MB
    UPLOAD_DIR: str = "./uploads"
    ALLOWED_EXTENSIONS: Annotated[List[str], NoDecode] = Field(default_factory=lambda: [
        ".pdf", ".docx", ".pptx", ".txt", ".md",
        ".jpg", ".jpeg", ".png", ".bmp", ".tiff"
    ])

    # AI Providers (API keys optional - free tiers prioritized; comma-separated multi-keys supported)
    OLLAMA_BASE_URL: Optional[str] = None
    OLLAMA_MODEL: str = "llama3.2"
    GROQ_API_KEY: Optional[str] = None
    GROQ_MODEL: str = "llama-3.3-70b-versatile"
    GEMINI_API_KEY: Optional[str] = None
    GOOGLE_API_KEY: Optional[str] = None
    GEMINI_MODEL: str = "gemini-3.8-flash"
    NVIDIA_API_KEY: Optional[str] = None
    NVAPI_KEY: Optional[str] = None
    NVIDIA_MODEL: str = "meta/llama-3.3-70b-instruct"
    OPENAI_API_KEY: Optional[str] = None
    OPENAI_MODEL: str = "gpt-4o-mini"
    OPENROUTER_API_KEY: Optional[str] = None
    OPENROUTER_MODEL: str = "meta-llama/llama-3.3-70b-instruct:free"
    HUGGINGFACE_API_KEY: Optional[str] = None
    HF_TOKEN: Optional[str] = None
    HUGGINGFACE_MODEL: str = "meta-llama/Llama-3.1-8B-Instruct"
    DEEPSEEK_API_KEY: Optional[str] = None
    DEEPSEEK_MODEL: str = "deepseek-chat"
    # Demo provider is used ONLY when no real provider is configured/available.
    # Its output is always labelled ai_mode="demo" — never presented as real AI.
    AI_ALLOW_DEMO: bool = True

    # First admin (created on startup if both are set in .env)
    ADMIN_EMAIL: Optional[str] = None
    ADMIN_PASSWORD: Optional[str] = None
    ADMIN_FULL_NAME: str = "Administrator"
    # Telegram admin (bot admin paneli uchun). Egasi raqamli Telegram ID sini yozadi.
    ADMIN_TELEGRAM_ID: Optional[str] = None
    # Bepul tarif limiti: fanlar soni (DB settings da ham o'zgartirilishi mumkin)
    FREE_MAX_SUBJECTS: int = 5

    # AI Provider Priority (free tiers first)
    AI_PROVIDER_PRIORITY: Annotated[List[str], NoDecode] = Field(default_factory=lambda: [
        "gemini", "groq", "nvidia", "openrouter", "openai", "huggingface", "deepseek", "ollama"
    ])

    @field_validator("CORS_ORIGINS", "ALLOWED_EXTENSIONS", "AI_PROVIDER_PRIORITY", mode="before")
    @classmethod
    def _validate_list_fields(cls, v):
        return _parse_str_list(v)

    # OCR
    TESSERACT_CMD: str = "tesseract"
    TESSERACT_LANG: str = "uzb+rus+eng"

    # Referral
    REFERRAL_CODE_LENGTH: int = 8
    REFERRAL_REWARD_CREDITS: int = 100
    REFERRAL_REWARD_PREMIUM_DAYS: int = 7
    MAX_REFERRALS_PER_USER: int = 100

    # Premium
    PREMIUM_MONTHLY_CREDITS: int = 1000
    FREE_DAILY_CREDITS: int = 50
    FREE_TOTAL_CREDITS: int = 200

    # Service Credits Cost
    ESSAY_CREDITS: int = 50
    PRESENTATION_CREDITS: int = 50
    EXAM_CREDITS: int = 30
    TUTOR_CREDITS_PER_MSG: int = 5
    SUBJECT_CHAT_CREDITS_PER_MSG: int = 10
    SPELL_CHECK_CREDITS: int = 10

    # Rate Limiting
    RATE_LIMIT_PER_MINUTE: int = 100
    RATE_LIMIT_PER_HOUR: int = 1000

    # Pagination
    DEFAULT_PAGE_SIZE: int = 20
    MAX_PAGE_SIZE: int = 100

    # Monitoring
    ENABLE_METRICS: bool = True
    LOG_LEVEL: str = "INFO"

    # Telegram Bot & Mini App
    TELEGRAM_BOT_TOKEN: Optional[str] = None
    # Bot polling FastAPI bilan bitta jarayonda ishlaydi (lifespan).
    # false bo'lsa bot ishga tushmaydi, veb API baribir ishlaydi.
    ENABLE_TELEGRAM_BOT: bool = True
    TELEGRAM_WEBHOOK_URL: Optional[str] = None
    TELEGRAM_BOT_USERNAME: Optional[str] = "B1limdonai2_bot"
    WEBAPP_URL: Optional[str] = None
    PUBLIC_URL: Optional[str] = None
    RENDER_EXTERNAL_URL: Optional[str] = None
    # Bot polling himoyasi: bir vaqtda faqat bitta nusxa (lock fayl)
    BOT_LOCK_FILE: str = "./ziyo_bot.lock"
    # Botni alohida jarayonda ishlatishda (telegram-bot/) ham shu lock ishlatiladi
    # Bot foydalanuvchisi uchun boshlang'ich kredit (DB settings dan ham o'zgartiriladi)
    BOT_FREE_CREDITS: int = 200


@lru_cache()
def get_settings() -> Settings:
    return Settings()