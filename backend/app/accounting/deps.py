from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.auth import current_identity
from app.db import get_db
from app.models import EXPENSE_KINDS, Profile


def require_kind(kind: str) -> str:
    if kind not in EXPENSE_KINDS:
        raise HTTPException(status_code=400, detail="Tipo de despesa inválido. Use personal, commercial ou sitio.")
    return kind


def profile_for(db: Session, identity: dict) -> Profile:
    profile = db.query(Profile).filter(Profile.keycloak_sub == identity["sub"]).one_or_none()
    if profile:
        if identity.get("name") and not profile.display_name:
            profile.display_name = identity["name"]
        if identity.get("email") and not profile.email:
            profile.email = identity["email"]
        db.commit()
        db.refresh(profile)
        return profile
    profile = Profile(
        keycloak_sub=identity["sub"],
        display_name=identity.get("name") or "Perfil",
        email=identity.get("email") or "",
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


def current_profile(request: Request, db: Session = Depends(get_db)) -> Profile:
    return profile_for(db, current_identity(request))
