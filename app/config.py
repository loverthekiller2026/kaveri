from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")
    bot_token: str
    mongo_url: str
    mongo_database: str = "kaveri"
    redis_url: str | None = None
    groq_api_key: str | None = None
    gemini_api_key: str | None = None
    openrouter_api_key: str | None = None
    owner_id: int | None = None
    group_only: bool = True
    voice_enabled: bool = False
    log_level: str = "INFO"
    quota_window_request_limit: int = 120
    # Raised from 60,000 so the current 50,839-token usage leaves about 2,031
    # normal-budget tokens after preserving the 15% emergency reserve.
    quota_window_token_limit: int = 62200
    quota_emergency_reserve_percent: int = 15
    max_input_chars: int = 1800
    max_output_tokens: int = 120
    max_concurrent_ai_requests: int = 2
    provider_error_cooldown: int = 60
    provider_rate_limit_cooldown: int = 300

settings = Settings()
