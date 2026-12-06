from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from app.db.database import SessionDependency
from app.db.models import UserRow
from app.security import CurrentUser, create_access_token, verify_password


router = APIRouter(prefix="/auth", tags=["authentication"])


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=1024)


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = 1800
    username: str
    role: str


@router.post("/login", response_model=LoginResponse)
def login(data: LoginRequest, session: SessionDependency, response: Response) -> LoginResponse:
    user = session.get(UserRow, data.username)
    valid = verify_password(data.password, user.password_hash if user else None)
    if not valid or user is None or user.role not in ("admin", "viewer"):
        raise HTTPException(status_code=401, detail="Invalid username or password", headers={"WWW-Authenticate": "Bearer"})
    response.headers["Cache-Control"] = "no-store"
    return LoginResponse(access_token=create_access_token(user.username), username=user.username, role=user.role)


@router.get("/me")
def current_user(user: CurrentUser) -> dict[str, str]:
    return {"username": user.username, "role": user.role}