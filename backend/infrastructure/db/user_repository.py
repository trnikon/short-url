from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.infrastructure.db.models import AuthUserModel


class UserRepository:
    """Repository for auth_users table operations."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, user: AuthUserModel) -> AuthUserModel:
        """Add a new user."""
        self.session.add(user)
        return user

    async def get_by_username(self, username: str) -> AuthUserModel | None:
        """Retrieve a user by username."""
        stmt = select(AuthUserModel).where(AuthUserModel.username == username)
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_by_id(self, user_id: str) -> AuthUserModel | None:
        """Retrieve a user by ID."""
        stmt = select(AuthUserModel).where(AuthUserModel.id == user_id)
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def list_all(self) -> list[AuthUserModel]:
        """List all users."""
        stmt = select(AuthUserModel).order_by(AuthUserModel.created_at)
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def delete_by_username(self, username: str) -> bool:
        """Delete a user by username. Returns True if deleted, False if not found."""
        user = await self.get_by_username(username)
        if user is None:
            return False
        await self.session.delete(user)
        return True

    async def commit(self) -> None:
        """Commit the transaction."""
        await self.session.commit()

    async def rollback(self) -> None:
        """Rollback the transaction."""
        await self.session.rollback()

