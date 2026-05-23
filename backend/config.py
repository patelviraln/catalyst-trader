from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    OPENROUTER_API_KEY: str = ""
    SCANNER_MODEL: str = "openai/gpt-oss-120b:free"
    SCANNER_FALLBACK_MODEL: str = "google/gemini-2.5-flash"
    CACHE_DIR: str = "./cache"
    PRICE_CACHE_TTL_HOURS: int = 4
    EARNINGS_CACHE_TTL_HOURS: int = 24
    SCAN_HISTORY_KEEP_DAYS: int = 28


settings = Settings()
