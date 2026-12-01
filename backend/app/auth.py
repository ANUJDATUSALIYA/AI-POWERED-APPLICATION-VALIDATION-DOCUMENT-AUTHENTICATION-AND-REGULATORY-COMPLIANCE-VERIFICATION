from datetime import datetime, timedelta, timezone
import hmac

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt

from app.config import settings

ALGORITHM = "HS256"
bearer = HTTPBearer(auto_error=False)


def create_access_token(subject: str) -> str:
    expires = datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_minutes)
    return jwt.encode({"sub": subject, "exp": expires}, settings.jwt_secret, algorithm=ALGORITHM)


def authenticate(username: str, password: str) -> bool:
    return hmac.compare_digest(username, settings.demo_username) and hmac.compare_digest(
        password, settings.demo_password
    )


def require_reviewer(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> str:
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sign in to continue")
    try:
        payload = jwt.decode(credentials.credentials, settings.jwt_secret, algorithms=[ALGORITHM])
        subject = payload.get("sub")
        if subject != settings.demo_username:
            raise HTTPException(status_code=401, detail="Invalid reviewer token")
        return subject
    except JWTError as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired reviewer token") from exc
