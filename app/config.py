from pydantic_settings import BaseSettings
from pathlib import Path


class Settings(BaseSettings):
    # Приложение
    SECRET_KEY: str = "change-me-in-production"
    DATABASE_URL: str = "sqlite+aiosqlite:///./labassistant.db"
    UPLOAD_DIR: str = "./uploads"
    DEBUG: bool = True

    # Redis / Celery
    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/1"

    # LLM-провайдер для семантического анализа
    LLM_PROVIDER: str = "gigachat"

    # GigaChat (Сбер)
    GIGACHAT_CREDENTIALS: str = ""
    GIGACHAT_MODEL: str = "GigaChat"
    GIGACHAT_SCOPE: str = "GIGACHAT_API_PERS"

    # OpenAI / DeepSeek (альтернатива)
    OPENAI_API_KEY: str = ""
    OPENAI_BASE_URL: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"

    # LTI 1.3
    LTI_ISSUER: str = ""
    LTI_CLIENT_ID: str = ""
    LTI_AUTH_LOGIN_URL: str = ""
    LTI_AUTH_TOKEN_URL: str = ""
    LTI_KEY_SET_URL: str = ""
    LTI_DEPLOYMENT_ID: str = ""
    LTI_PRIVATE_KEY_PATH: str = "./keys/private.pem"
    LTI_PUBLIC_KEY_PATH: str = "./keys/public.pem"

    # Moodle REST API (для передачи оценок)
    MOODLE_URL: str = ""
    MOODLE_WS_TOKEN: str = ""

    @property
    def upload_path(self) -> Path:
        path = Path(self.UPLOAD_DIR)
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def is_sqlite(self) -> bool:
        return "sqlite" in self.DATABASE_URL

    @property
    def sync_database_url(self) -> str:
        """URL для синхронного доступа (Celery/background threads)."""
        url = self.DATABASE_URL
        if "+aiosqlite" in url:
            return url.replace("+aiosqlite", "")
        if "+asyncpg" in url:
            return url.replace("+asyncpg", "+psycopg2")
        return url

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


settings = Settings()
