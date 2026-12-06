import os
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from dotenv import load_dotenv


load_dotenv(override=False)


@dataclass(frozen=True)
class Settings:
    jwt_secret: str = field(repr=False)
    cors_origins: tuple[str, ...]
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 30

    def require_jwt_secret(self) -> str:
        if len(self.jwt_secret.encode("utf-8")) < 32:
            raise ValueError("NETPULSE_JWT_SECRET must contain at least 32 bytes")
        return self.jwt_secret


def get_settings() -> Settings:
    configured = os.environ.get("NETPULSE_CORS_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173")
    origins = tuple(origin.strip() for origin in configured.split(",") if origin.strip())
    if not origins:
        raise ValueError("NETPULSE_CORS_ORIGINS must contain at least one explicit origin")
    for origin in origins:
        parsed = urlsplit(origin)
        if (parsed.scheme not in ("http", "https") or not parsed.hostname or
                parsed.username is not None or parsed.password is not None or parsed.path or parsed.query or parsed.fragment or "*" in origin):
            raise ValueError("NETPULSE_CORS_ORIGINS must contain explicit HTTP(S) origins without paths")
        try:
            parsed.port
        except ValueError as error:
            raise ValueError("NETPULSE_CORS_ORIGINS contains an invalid port") from error
    return Settings(jwt_secret=os.environ.get("NETPULSE_JWT_SECRET", ""), cors_origins=origins)