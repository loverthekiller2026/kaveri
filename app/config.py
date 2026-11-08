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
    quota_window_request_limit: int = 180
    # Internal guardrail for each 12-hour window. Provider-side limits remain
    # authoritative; 15% is still held back as an emergency reserve.
    quota_window_token_limit: int = 100000
    quota_emergency_reserve_percent: int = 15
    max_input_chars: int = 1800
    max_output_tokens: int = 120
    max_concurrent_ai_requests: int = 2
    provider_error_cooldown: int = 60
    provider_rate_limit_cooldown: int = 300
    sticker_file_ids: str | None = None
    sticker_pack_name: str | None = None
    sticker_mode: str = "contextual"

settings = Settings()
