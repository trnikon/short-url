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
    pool_size: int = Field(default=10, ge=1)
    max_overflow: int = Field(default=20, ge=0)
    pool_timeout: int = Field(default=30, ge=1)
    pool_pre_ping: bool = True
    # Read replica pool can be smaller since reads are fast with Redis cache
    replica_pool_size: int = Field(default=5, ge=1)
    replica_max_overflow: int = Field(default=10, ge=0)


class SecurityConfig(BaseModel):
    jwt_algorithm: str = "HS256"


class RateLimitConfig(BaseModel):
    login: str = "5/minute"
    register: str = "3/minute"
    shorten: str = "30/minute"
    shorten_admin: str = "100/minute"
    shorten_user: str = "50/minute"
    shorten_anonymous: str = "10/minute"
    expand: str = "unlimited"


class AuthConfig(BaseModel):
    algorithm: str = "HS256"
    cookie_name: str = "url_shortener_session"
    cookie_secure: bool = False
    cookie_samesite: str = "lax"
    cookie_max_age_seconds: int = Field(default=7200, gt=0)
    password_hash_algorithm: str = "argon2"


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
    metrics_path: str = "/metrics"
    request_duration_buckets: list[float] = Field(
        default_factory=lambda: [0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0]
    )


class LoggingConfig(BaseModel):
    level: str = "INFO"


class ShardingConfig(BaseModel):
    enabled: bool = False
    num_shards: int = Field(default=1, ge=1, le=64)
    strategy: str = "hash"  # "hash" | "range"


class YamlConfig(BaseModel):
    app: AppConfig
    database: DatabaseConfig
    security: SecurityConfig
    auth: AuthConfig
    cors: CorsConfig
    rate_limit: RateLimitConfig
    observability: ObservabilityConfig
    logging: LoggingConfig
    sharding: ShardingConfig = Field(default_factory=ShardingConfig)


class EnvSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/url_shortener"
    # Comma-separated list of read-replica URLs.  Empty string = no replicas.
    read_replica_urls: str = ""
    jwt_secret_key: str = "dev-secret-key"
    admin_username: str = "admin"
    admin_password: str = "admin123"
    redis_url: str = ""

    @property
    def read_replica_list(self) -> list[str]:
        """Return the list of read-replica URLs (may be empty)."""
        if not self.read_replica_urls:
            return []
        return [u.strip() for u in self.read_replica_urls.split(",") if u.strip()]


class Settings(BaseModel):
    app: AppConfig
    database: DatabaseConfig
    security: SecurityConfig
    auth: AuthConfig
    cors: CorsConfig
    rate_limit: RateLimitConfig
    observability: ObservabilityConfig
    logging: LoggingConfig
    env: EnvSettings
    sharding: ShardingConfig = Field(default_factory=ShardingConfig)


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
        auth=yaml_config.auth,
        cors=yaml_config.cors,
        rate_limit=yaml_config.rate_limit,
        observability=yaml_config.observability,
        logging=yaml_config.logging,
        env=env_config,
        sharding=yaml_config.sharding,
    )

