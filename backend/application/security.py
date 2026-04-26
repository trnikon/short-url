from __future__ import annotations

from secrets import compare_digest
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, VerificationError
import jwt

from backend.config.settings import Settings
from backend.infrastructure.observability.logging import get_logger
from backend.infrastructure.observability.metrics import AUTH_LOGIN_ATTEMPTS_TOTAL

if TYPE_CHECKING:
    from backend.infrastructure.db.user_repository import UserRepository


logger = get_logger(__name__)
hasher = PasswordHasher()


class AuthService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @staticmethod
    def hash_password(password: str) -> str:
        """Hash a password using Argon2."""
        return hasher.hash(password)

    @staticmethod
    def verify_password(password: str, password_hash: str) -> bool:
        """Verify a password against its hash."""
        try:
            hasher.verify(password_hash, password)
            return True
        except (VerifyMismatchError, VerificationError):
            return False

    async def authenticate_with_repository(self, username: str, password: str, user_repository: UserRepository) -> str | None:
        """Authenticate a user against the database."""
        user = await user_repository.get_by_username(username)
        if user is None:
            AUTH_LOGIN_ATTEMPTS_TOTAL.labels(result="invalid_username").inc()
            logger.warning("Login rejected: user not found", extra={"username": username})
            return None

        if not self.verify_password(password, user.password_hash):
            AUTH_LOGIN_ATTEMPTS_TOTAL.labels(result="invalid_password").inc()
            logger.warning("Login rejected: invalid password", extra={"username": username})
            return None

        now = datetime.now(timezone.utc)
        payload = {
            "sub": user.id,
            "username": user.username,
            "role": user.role,
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=self.settings.app.jwt_exp_minutes)).timestamp()),
        }
        AUTH_LOGIN_ATTEMPTS_TOTAL.labels(result="success").inc()
        logger.info("Login successful", extra={"username": username, "role": user.role})
        return jwt.encode(payload, self.settings.env.jwt_secret_key, algorithm=self.settings.security.jwt_algorithm)

    def authenticate(self, username: str, password: str) -> str | None:
        """Authenticate using legacy hardcoded admin credentials."""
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
            "sub": "admin",
            "username": username,
            "role": "admin",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=self.settings.app.jwt_exp_minutes)).timestamp()),
        }
        AUTH_LOGIN_ATTEMPTS_TOTAL.labels(result="success").inc()
        return jwt.encode(payload, self.settings.env.jwt_secret_key, algorithm=self.settings.security.jwt_algorithm)

    def verify_token(self, token: str) -> dict:
        """Verify and decode a JWT token."""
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


