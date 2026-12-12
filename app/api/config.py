from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "dev"
    app_log_level: str = "INFO"
    app_base_url: str = "http://localhost:8080"

    api_host: str = "0.0.0.0"
    api_port: int = 8000

    database_url: str = "postgresql+asyncpg://linkpulse:change_me_local_dev_only@postgres:5432/linkpulse"
    redis_url: str = "redis://redis:6379/0"
    redis_queue_key: str = "linkpulse:check_queue"

    worker_poll_timeout_seconds: int = 5
    worker_http_timeout_seconds: int = 5
    worker_max_retries: int = 2


settings = Settings()
