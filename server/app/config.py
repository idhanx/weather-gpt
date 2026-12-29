from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), env_prefix="WG_", extra="ignore")

    database_url: str = "postgresql+asyncpg://weather:weather@localhost:55432/weather"
    redis_url: str = "redis://localhost:56379/0"
    cors_origins: list[str] = ["http://localhost:8081", "http://localhost:19006"]
    log_level: str = "INFO"

    # "graph" = LangGraph (saved conversations); "classic" = the hand-written loop, kept for comparison.
    agent_engine: Literal["graph", "classic"] = "classic"
    conversation_days: int = 30  # saved chats are deleted this long after their last use

    llm_provider: Literal["anthropic", "ollama"] = "ollama"
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = "claude-opus-5-6"
    anthropic_effort: Literal["low", "medium", "high"] = "low"
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen3:4b"
    # qwen3:4b reasons even when told not to; with False that reasoning leaks into the answer.
    ollama_think: bool = True
    llm_timeout_s: float = 90
    embed_model: str = "bge-m3"  # multilingual, 1024 dimensions, served by the same Ollama
    search_max_distance: float = 0.6  # cosine distance; weaker matches are not shown
    max_tool_rounds: int = 4

    chat_per_minute: int = 10
    chat_daily_cap: int = 2000  # whole service; protects the LLM bill

    sachet_base: str = "https://sachet.ndma.gov.in/cap_public_website/"
    sachet_poll_s: int = 120
    alert_feed_stale_s: int = 900

    # Off by default: matches are recorded as "dry_run" and nothing is sent.
    push_enabled: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
