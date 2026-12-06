from fastapi import APIRouter, HTTPException, Response

from app.config import get_settings
from app.db.database import SessionDependency
from app.db.models import UserRow
from app.schemas import LoginRequest, PublicUser, TokenResponse
from app.security import CurrentUser, create_access_token, verify_password


router = APIRouter(prefix="/auth", tags=["authentication"])


@router.post("/login", response_model=TokenResponse)
def login(data: LoginRequest, session: SessionDependency, response: Response) -> TokenResponse:
    user = session.get(UserRow, data.username)
    valid = verify_password(data.password, user.password_hash if user else None)
    if not valid or user is None or not user.is_active or user.role not in ("admin", "viewer"):
        raise HTTPException(status_code=401, detail="Invalid username or password", headers={"WWW-Authenticate": "Bearer"})
    response.headers["Cache-Control"] = "no-store"
    return TokenResponse(access_token=create_access_token(user.username), expires_in=get_settings().access_token_minutes * 60, username=user.username, role=user.role)


@router.get("/me", response_model=PublicUser)
def current_user(user: CurrentUser) -> PublicUser:
    return PublicUser.model_validate(user)