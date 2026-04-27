from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppConfig(BaseModel):
    name: str
    host: str
    port: int
    base_url: str
    default_ttl_hours: int = Field(gt=0)
    code_length: int = Field(default=6, ge=4, le=12)
    jwt_exp_minutes: int = Field(gt=0)


class DatabaseConfig(BaseModel):
    echo: bool = False


class SecurityConfig(BaseModel):
    jwt_algorithm: str = "HS256"
    auth_cookie_name: str = "url_shortener_session"
    auth_cookie_secure: bool = False
    auth_cookie_samesite: str = "lax"
    auth_cookie_max_age_seconds: int = Field(default=7200, gt=0)


class RateLimitConfig(BaseModel):
    login: str = "5/minute"
    shorten: str = "30/minute"


class CorsConfig(BaseModel):
    allow_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:8080",
            "http://127.0.0.1:8080",
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ]
    )
    allow_credentials: bool = False
    allow_methods: list[str] = Field(default_factory=lambda: ["GET", "POST", "DELETE", "OPTIONS"])
    allow_headers: list[str] = Field(default_factory=lambda: ["Authorization", "Content-Type"])


class ObservabilityConfig(BaseModel):
    metrics_enabled: bool = True
    metrics_path: str = "/api/v1/metrics"
    request_duration_buckets: list[float] = Field(
        default_factory=lambda: [0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0]
    )


class LoggingConfig(BaseModel):
    level: str = "INFO"


class YamlConfig(BaseModel):
    app: AppConfig
    database: DatabaseConfig
    security: SecurityConfig
    cors: CorsConfig
    rate_limit: RateLimitConfig
    observability: ObservabilityConfig
    logging: LoggingConfig


class EnvSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/url_shortener"
    jwt_secret_key: str = "dev-secret-key"
    admin_username: str = "admin"
    admin_password: str = "admin123"


class Settings(BaseModel):
    app: AppConfig
    database: DatabaseConfig
    security: SecurityConfig
    cors: CorsConfig
    rate_limit: RateLimitConfig
    observability: ObservabilityConfig
    logging: LoggingConfig
    env: EnvSettings


def get_project_root() -> Path:
    return Path(__file__).resolve().parents[2]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    project_root = get_project_root()
    config_path = project_root / "backend" / "config" / "app.yaml"
    env_path = project_root / ".env"

    with config_path.open("r", encoding="utf-8") as handle:
        config_data = yaml.safe_load(handle)

    yaml_config = YamlConfig.model_validate(config_data)
    env_config = EnvSettings(_env_file=env_path)  # type: ignore[call-arg]

    return Settings(
        app=yaml_config.app,
        database=yaml_config.database,
        security=yaml_config.security,
        cors=yaml_config.cors,
        rate_limit=yaml_config.rate_limit,
        observability=yaml_config.observability,
        logging=yaml_config.logging,
        env=env_config,
    )

