import hashlib
import hmac
import json
import time
from typing import Any, Dict, Optional
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException, Request, status
from fastapi.responses import JSONResponse
from jose import jwt

from app.config import get_settings

COOKIE_ACCESS = "patrimonium_access"
COOKIE_REFRESH = "patrimonium_refresh"
COOKIE_ID = "patrimonium_id"
COOKIE_LOCAL = "patrimonium_local"

_jwks_cache: Dict[str, Any] = {"keys": None, "exp": 0}
_openid_cache: Dict[str, Any] = {"config": None, "issuer": ""}


def _settings():
    return get_settings()


def _sign_local(payload: str) -> str:
    digest = hmac.new(_settings().secret_key.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}.{digest}"


def _read_local(token: str) -> Optional[Dict[str, str]]:
    if not token or "." not in token:
        return None
    payload, digest = token.rsplit(".", 1)
    expected = hmac.new(_settings().secret_key.encode(), payload.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, digest):
        return None
    try:
        data = json.loads(payload)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict) or not data.get("sub"):
        return None
    return {"sub": str(data["sub"]), "name": str(data.get("name") or ""), "email": str(data.get("email") or "")}


def local_cookie_value(sub: str, name: str, email: str = "") -> str:
    payload = json.dumps({"sub": sub, "name": name, "email": email}, separators=(",", ":"))
    return _sign_local(payload)


def redirect_allowed(redirect_uri: str) -> bool:
    parsed = urlparse(redirect_uri)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    origin = f"{parsed.scheme}://{parsed.netloc}".rstrip("/")
    allowed = set(_settings().web_origin_list) | set(_settings().cors_origin_list)
    return origin in allowed


def _cookie_attrs(request: Request) -> Dict[str, Any]:
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "").split(",")[0].strip()
    secure = proto == "https"
    if secure:
        return {"secure": True, "httponly": True, "samesite": "none"}
    return {"secure": False, "httponly": True, "samesite": "lax"}


def write_session_cookies(response: JSONResponse, request: Request, tokens: Dict[str, Any]) -> None:
    attrs = _cookie_attrs(request)
    expira = int(tokens.get("expires_in") or 300)
    response.set_cookie(COOKIE_ACCESS, tokens["access_token"], max_age=max(expira, 1), path="/", **attrs)
    if tokens.get("refresh_token"):
        response.set_cookie(COOKIE_REFRESH, tokens["refresh_token"], max_age=400 * 24 * 3600, path="/api/v1/auth", **attrs)
    if tokens.get("id_token"):
        response.set_cookie(COOKIE_ID, tokens["id_token"], max_age=400 * 24 * 3600, path="/api/v1/auth", **attrs)


def clear_session_cookies(response: JSONResponse, request: Request) -> None:
    attrs = _cookie_attrs(request)
    for name, path in (
        (COOKIE_ACCESS, "/"),
        (COOKIE_REFRESH, "/api/v1/auth"),
        (COOKIE_ID, "/api/v1/auth"),
        (COOKIE_LOCAL, "/"),
    ):
        response.set_cookie(name, "", max_age=0, path=path, **attrs)


def token_from_request(request: Request) -> str:
    auth = request.headers.get("Authorization") or ""
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.cookies.get(COOKIE_ACCESS, "")


def _openid_config() -> Dict[str, Any]:
    issuer = _settings().issuer
    if not issuer:
        raise HTTPException(status_code=503, detail="Keycloak não configurado")
    if _openid_cache["config"] and _openid_cache["issuer"] == issuer:
        return _openid_cache["config"]
    url = f"{issuer}/.well-known/openid-configuration"
    try:
        with httpx.Client(timeout=10) as client:
            response = client.get(url)
            response.raise_for_status()
            data = response.json()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Não foi possível ler o Keycloak: {exc}") from exc
    _openid_cache["config"] = data
    _openid_cache["issuer"] = issuer
    return data


def _jwks() -> Dict[str, Any]:
    now = int(time.time())
    if _jwks_cache["keys"] and _jwks_cache["exp"] > now:
        return _jwks_cache["keys"]
    jwks_uri = _openid_config()["jwks_uri"]
    try:
        with httpx.Client(timeout=10) as client:
            response = client.get(jwks_uri)
            response.raise_for_status()
            data = response.json()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Não foi possível ler as chaves do Keycloak: {exc}") from exc
    _jwks_cache["keys"] = data
    _jwks_cache["exp"] = now + 600
    return data


def _signing_key(kid: str) -> Optional[Dict[str, Any]]:
    for key in _jwks().get("keys", []):
        if key.get("kid") == kid:
            return key
    _jwks_cache["exp"] = 0
    for key in _jwks().get("keys", []):
        if key.get("kid") == kid:
            return key
    return None


def verify_keycloak_token(token: str) -> Dict[str, Any]:
    if not token:
        raise HTTPException(status_code=401, detail="Faça login para continuar", headers={"WWW-Authenticate": "Bearer"})
    try:
        header = jwt.get_unverified_header(token)
        kid = header.get("kid")
        if not kid:
            raise HTTPException(status_code=401, detail="Token inválido")
        jwk = _signing_key(kid)
        if not jwk:
            raise HTTPException(status_code=401, detail="Chave pública não encontrada")
        return jwt.decode(
            token,
            jwk,
            algorithms=[header.get("alg", "RS256")],
            issuer=_settings().issuer,
            options={"verify_aud": False},
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=401, detail=f"Token inválido: {exc}") from exc


def current_identity(request: Request) -> Dict[str, str]:
    settings = _settings()
    if settings.auth_mode == "local":
        identity = _read_local(request.cookies.get(COOKIE_LOCAL, ""))
        if not identity:
            raise HTTPException(status_code=401, detail="Faça login para continuar")
        return identity
    claims = verify_keycloak_token(token_from_request(request))
    sub = str(claims.get("sub") or "")
    if not sub:
        raise HTTPException(status_code=401, detail="Token sem identificação")
    name = str(claims.get("name") or claims.get("preferred_username") or "")
    email = str(claims.get("email") or "")
    return {"sub": sub, "name": name, "email": email}


async def exchange_code(code: str, redirect_uri: str, code_verifier: str) -> Dict[str, Any]:
    settings = _settings()
    if not settings.keycloak_ready:
        raise HTTPException(status_code=503, detail="Keycloak não configurado")
    url = f"{settings.keycloak_server_url.rstrip('/')}/realms/{settings.keycloak_realm}/protocol/openid-connect/token"
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "client_id": settings.keycloak_client_id,
    }
    if code_verifier:
        data["code_verifier"] = code_verifier
    if settings.keycloak_client_secret:
        data["client_secret"] = settings.keycloak_client_secret
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post(url, data=data)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Não foi possível falar com o Keycloak") from exc
    if response.status_code != 200:
        raise HTTPException(status_code=401, detail="Não foi possível concluir o login")
    tokens = response.json()
    if not tokens.get("access_token"):
        raise HTTPException(status_code=502, detail="O Keycloak não devolveu o acesso")
    return tokens


async def refresh_tokens(refresh_token: str) -> Dict[str, Any]:
    settings = _settings()
    url = f"{settings.keycloak_server_url.rstrip('/')}/realms/{settings.keycloak_realm}/protocol/openid-connect/token"
    data = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": settings.keycloak_client_id,
    }
    if settings.keycloak_client_secret:
        data["client_secret"] = settings.keycloak_client_secret
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(url, data=data)
    if response.status_code != 200:
        raise HTTPException(status_code=401, detail="Faça login para continuar")
    return response.json()


async def password_login(username: str, password: str) -> Dict[str, Any]:
    settings = _settings()
    if not settings.keycloak_ready:
        raise HTTPException(status_code=503, detail="Keycloak não configurado")
    url = f"{settings.keycloak_server_url.rstrip('/')}/realms/{settings.keycloak_realm}/protocol/openid-connect/token"
    data = {
        "grant_type": "password",
        "client_id": settings.keycloak_client_id,
        "username": username,
        "password": password,
        "scope": settings.keycloak_scope,
    }
    if settings.keycloak_client_secret:
        data["client_secret"] = settings.keycloak_client_secret
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(url, data=data)
    if response.status_code != 200:
        raise HTTPException(status_code=401, detail="Usuário ou senha não confere.")
    return response.json()


def claims_from_token(token: str) -> Dict[str, Any]:
    try:
        return jwt.get_unverified_claims(token)
    except Exception:
        return {}
