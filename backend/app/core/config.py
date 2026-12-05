"""Application configuration using Pydantic Settings."""

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "ATLAS-50"
    app_env: str = "development"
    debug: bool = False

    # Database
    database_url: str = f"sqlite:///{ROOT_DIR / 'atlas50.db'}"

    # Security / JWT
    jwt_secret_key: str = "dev-only-change-this-in-production-atlas50-secret-key"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480

    # Redis & Distributed Event Bus
    redis_url: str = "redis://localhost:6379/0"
    event_bus_mode: str = "in_process"  # in_process | redis | kafka
    kafka_bootstrap_servers: str = "localhost:9092"

    # Quantitative & Simulation Defaults
    default_simulation_seed: int = 42
    simulation_horizon_days: int = 504
    policy_version: str = "v1.0.0"
    proposal_ttl_minutes: int = 120
    rebalance_cooldown_days: int = 5
    min_trade_notional: float = 250.0

    # Optional LLM Key (not required; deterministic baseline runs without it)
    openai_api_key: str = ""


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
