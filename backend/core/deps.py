from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import jwt
from pydantic import ValidationError
from sqlalchemy.orm import Session

from .. import models, schemas
from . import security
from .config import settings
from ..database import get_db
from .authz import ensure_superuser, ensure_wt_or_admin, ensure_permission

reusable_oauth2 = OAuth2PasswordBearer(
    tokenUrl=f"{settings.API_V1_STR}/auth/login"
)

def get_current_user(
    db: Session = Depends(get_db),
    token: str = Depends(reusable_oauth2)
) -> models.User:
    try:
        payload = jwt.decode(
            token, settings.SECRET_KEY, algorithms=[security.ALGORITHM]
        )
        token_data = schemas.TokenPayload(**payload)
    except (jwt.JWTError, ValidationError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = db.query(models.User).filter(models.User.username == token_data.sub).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user

def get_current_active_user(
    current_user: models.User = Depends(get_current_user),
) -> models.User:
    return current_user

def get_current_active_superuser(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
) -> models.User:
    return ensure_superuser(db, current_user)

def get_current_wt_or_admin(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
) -> models.User:
    return ensure_wt_or_admin(db, current_user)

def require_permission(permission: str):
    """Dependency factory: 403s unless the current user holds `permission`
    (admin always does — see authz.has_permission)."""
    def _dependency(
        db: Session = Depends(get_db),
        current_user: models.User = Depends(get_current_user),
    ) -> models.User:
        return ensure_permission(db, current_user, permission)
    return _dependency

def require_feature(feature: str):
    """Dependency factory: 404s while feature flag `feature` is off
    (see settings.features_enabled), so a switched-off module's endpoints
    look like they don't exist. Use on accessory/needle routers."""
    if feature not in settings.features_enabled():
        raise ValueError(f"Unknown feature flag: {feature!r}")

    def _dependency() -> None:
        if not settings.features_enabled()[feature]:
            raise HTTPException(status_code=404, detail="Not Found")
    return _dependency
