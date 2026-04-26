from __future__ import annotations

from secrets import compare_digest
from datetime import datetime, timedelta, timezone

import jwt

from backend.config.settings import Settings
from backend.infrastructure.observability.logging import get_logger
from backend.infrastructure.observability.metrics import AUTH_LOGIN_ATTEMPTS_TOTAL


logger = get_logger(__name__)


class AuthService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def authenticate(self, username: str, password: str) -> str | None:
        if not compare_digest(username, self.settings.env.admin_username):
            AUTH_LOGIN_ATTEMPTS_TOTAL.labels(result="invalid_username").inc()
            logger.warning("Admin login rejected: invalid username")
            return None
        if not compare_digest(password, self.settings.env.admin_password):
            AUTH_LOGIN_ATTEMPTS_TOTAL.labels(result="invalid_password").inc()
            logger.warning("Admin login rejected: invalid password")
            return None

        now = datetime.now(timezone.utc)
        payload = {
            "sub": username,
            "role": "admin",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=self.settings.app.jwt_exp_minutes)).timestamp()),
        }
        AUTH_LOGIN_ATTEMPTS_TOTAL.labels(result="success").inc()
        return jwt.encode(payload, self.settings.env.jwt_secret_key, algorithm=self.settings.security.jwt_algorithm)

    def verify_token(self, token: str) -> dict:
        return jwt.decode(
            token,
            self.settings.env.jwt_secret_key,
            algorithms=[self.settings.security.jwt_algorithm],
        )


def warn_if_using_insecure_defaults(settings: Settings) -> None:
    weak_secrets = {"dev-secret-key", "change-me-in-production", "admin123"}

    if len(settings.env.jwt_secret_key) < 32 or settings.env.jwt_secret_key in weak_secrets:
        logger.warning("JWT secret key is weak or using a known default; replace it before deployment")

    if settings.env.admin_password in weak_secrets:
        logger.warning("Admin password is using a known weak default; replace it before deployment")


