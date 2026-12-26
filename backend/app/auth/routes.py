from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.accounting.deps import profile_for
from app.auth import (
    COOKIE_LOCAL,
    COOKIE_REFRESH,
    claims_from_token,
    clear_session_cookies,
    current_identity,
    exchange_code,
    local_cookie_value,
    redirect_allowed,
    refresh_tokens,
    write_session_cookies,
)
from app.config import get_settings
from app.db import get_db
from app.schemas import LocalLogin, TokenExchange

router = APIRouter()
settings = get_settings()


@router.get("/api/v1/auth/config")
def auth_config():
    return {
        "auth_mode": settings.auth_mode,
        "keycloak_ready": settings.keycloak_ready,
        "keycloak_server_url": settings.keycloak_server_url,
        "keycloak_realm": settings.keycloak_realm,
        "keycloak_client_id": settings.keycloak_client_id,
        "telegram_ready": settings.telegram_ready,
        "telegram_bot_username": settings.telegram_bot_username,
    }


@router.post("/api/v1/auth/local")
def local_login(body: LocalLogin, request: Request, db: Session = Depends(get_db)):
    if settings.auth_mode != "local":
        raise HTTPException(status_code=404, detail="Login local desligado")
    nome = body.nome.strip()
    sub = f"local:{nome.lower()}"
    profile_for(db, {"sub": sub, "name": nome, "email": ""})
    resposta = JSONResponse({"ok": True, "nome": nome, "expires_in": 86400})
    attrs = {"httponly": True, "samesite": "lax", "secure": False}
    resposta.set_cookie(COOKIE_LOCAL, local_cookie_value(sub, nome), max_age=86400, path="/", **attrs)
    return resposta


@router.post("/api/v1/auth/token")
async def trocar_codigo(body: TokenExchange, request: Request):
    if not redirect_allowed(body.redirect_uri):
        raise HTTPException(status_code=400, detail="Retorno do login não permitido")
    tokens = await exchange_code(body.code, body.redirect_uri, body.code_verifier)
    claims = claims_from_token(tokens["access_token"])
    resposta = JSONResponse(
        {
            "ok": True,
            "nome": claims.get("name") or claims.get("preferred_username") or "",
            "expires_in": int(tokens.get("expires_in") or 300),
        }
    )
    write_session_cookies(resposta, request, tokens)
    return resposta


@router.post("/api/v1/auth/refresh")
async def renovar(request: Request):
    refresh = request.cookies.get(COOKIE_REFRESH, "")
    if not refresh:
        raise HTTPException(status_code=401, detail="Faça login para continuar")
    tokens = await refresh_tokens(refresh)
    resposta = JSONResponse({"ok": True, "expires_in": int(tokens.get("expires_in") or 300)})
    write_session_cookies(resposta, request, tokens)
    return resposta


@router.get("/api/v1/auth/session")
def sessao(request: Request, db: Session = Depends(get_db)):
    identity = current_identity(request)
    profile = profile_for(db, identity)
    return {"ok": True, "nome": profile.display_name, "expires_in": 240, "profile_id": profile.id}


@router.post("/api/v1/auth/logout")
def sair(request: Request):
    resposta = JSONResponse({"ok": True})
    clear_session_cookies(resposta, request)
    return resposta
