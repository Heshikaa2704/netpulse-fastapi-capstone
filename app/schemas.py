from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=1024)


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    username: str
    role: Literal["admin", "viewer"]


class PublicUser(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    username: str
    role: Literal["admin", "viewer"]
    is_active: bool
    created_at: datetime