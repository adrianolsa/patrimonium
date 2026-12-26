import hashlib
import hmac
import json
import secrets
import time
from datetime import datetime, timedelta
from typing import Any, Dict, Optional
from urllib.parse import parse_qsl, urlencode

from app.config import get_settings

IDADE_MAXIMA_SEGUNDOS = 24 * 60 * 60
_trackers: Dict[str, Dict[str, Any]] = {}


def ler_init_data(init_data: str, bot_token: str, agora: Optional[int] = None) -> Optional[dict]:
    if not init_data or not bot_token:
        return None
    pares = dict(parse_qsl(init_data, keep_blank_values=True))
    recebido = pares.pop("hash", None)
    if not recebido:
        return None
    texto = "\n".join(f"{chave}={pares[chave]}" for chave in sorted(pares))
    secreto = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    calculado = hmac.new(secreto, texto.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calculado, recebido):
        return None
    try:
        auth_date = int(pares.get("auth_date", "0"))
    except ValueError:
        return None
    momento = int(time.time()) if agora is None else agora
    if auth_date <= 0 or momento - auth_date > IDADE_MAXIMA_SEGUNDOS or auth_date > momento + 60:
        return None
    bruto = pares.get("user") or ""
    try:
        usuario = json.loads(bruto) if bruto else {}
    except json.JSONDecodeError:
        return None
    if not isinstance(usuario, dict) or usuario.get("id") is None:
        return None
    return {
        "telegram_user_id": str(usuario["id"]),
        "nome": usuario.get("first_name") or "",
        "username": usuario.get("username") or "",
    }


def telegram_callback_uri() -> str:
    return "http://localhost:8000/telegram/auth/callback"


def authorization_url(telegram_user_id: str, telegram_chat_id: str = "", expense_kind: str = "personal") -> str:
    settings = get_settings()
    if not settings.keycloak_ready:
        raise RuntimeError("Keycloak não configurado")
    state = secrets.token_urlsafe(32)
    _trackers[state] = {
        "telegram_user_id": telegram_user_id,
        "telegram_chat_id": telegram_chat_id,
        "expense_kind": expense_kind,
        "expires_at": datetime.utcnow() + timedelta(minutes=30),
    }
    params = {
        "client_id": settings.keycloak_client_id,
        "redirect_uri": telegram_callback_uri(),
        "response_type": "code",
        "scope": settings.keycloak_scope,
        "state": state,
    }
    base = settings.keycloak_server_url.rstrip("/")
    return f"{base}/realms/{settings.keycloak_realm}/protocol/openid-connect/auth?{urlencode(params)}"


def pop_tracker(state: str) -> Optional[Dict[str, Any]]:
    data = _trackers.get(state)
    if not data:
        return None
    if datetime.utcnow() > data["expires_at"]:
        _trackers.pop(state, None)
        return None
    _trackers.pop(state, None)
    return data
