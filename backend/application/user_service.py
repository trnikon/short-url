from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from backend.application.security import AuthService
from backend.infrastructure.db.models import AuthUserModel

if TYPE_CHECKING:
    from backend.infrastructure.db.user_repository import UserRepository


class UserService:
    """Service for user management operations."""

    def __init__(self, auth_service: AuthService) -> None:
        self.auth_service = auth_service

    async def create_user(self, username: str, password: str, role: str = "user", repository: UserRepository | None = None) -> AuthUserModel:
        """Create a new user with hashed password."""
        if repository is None:
            raise ValueError("repository is required for create_user")

        # Check if user already exists
        existing = await repository.get_by_username(username)
        if existing is not None:
            raise ValueError(f"Username '{username}' already exists")

        password_hash = self.auth_service.hash_password(password)
        user = AuthUserModel(
            username=username,
            password_hash=password_hash,
            role=role,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        await repository.add(user)
        await repository.commit()
        return user

    async def get_user_by_username(self, username: str, repository: UserRepository | None = None) -> AuthUserModel | None:
        """Get a user by username."""
        if repository is None:
            raise ValueError("repository is required for get_user_by_username")
        return await repository.get_by_username(username)

    async def get_user_by_id(self, user_id: str, repository: UserRepository | None = None) -> AuthUserModel | None:
        """Get a user by ID."""
        if repository is None:
            raise ValueError("repository is required for get_user_by_id")
        return await repository.get_by_id(user_id)

    async def list_users(self, repository: UserRepository | None = None) -> list[AuthUserModel]:
        """List all users."""
        if repository is None:
            raise ValueError("repository is required for list_users")
        return await repository.list_all()

    async def delete_user(self, username: str, repository: UserRepository | None = None) -> bool:
        """Delete a user by username."""
        if repository is None:
            raise ValueError("repository is required for delete_user")
        result = await repository.delete_by_username(username)
        if result:
            await repository.commit()
        return result

