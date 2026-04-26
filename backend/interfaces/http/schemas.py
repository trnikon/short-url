from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, HttpUrl


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class ShortenRequest(BaseModel):
    url: HttpUrl


class UrlResponse(BaseModel):
    original_url: str
    code: str
    short_url: str
    expires_at: datetime
    status: str


class ExpandResponse(BaseModel):
    original_url: str
    message: str

