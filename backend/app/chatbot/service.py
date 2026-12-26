from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.accounting.service import record_linked_telegram_expense
from app.config import get_settings
from app.telegram.oidc import authorization_url


def interpretar_mensagem(texto: str) -> dict:
    limpo = (texto or "").strip()
    if limpo.startswith("/entrar") or limpo.startswith("/login"):
        return {"acao": "login", "texto": limpo}
    return {"acao": "despesa", "texto": limpo}


def tratar_entrada(
    db: Session,
    telegram_user_id: str,
    telegram_username: str = "",
    phone: str = "",
    text: str = "",
    stored_path: str = "",
    original_filename: str = "",
    content_type: str = "",
    source: str = "message",
    chat_id: str = "",
) -> dict:
    pedido = interpretar_mensagem(text)
    settings = get_settings()
    if pedido["acao"] == "login":
        if not settings.keycloak_ready:
            return {"ok": False, "resposta": "Keycloak ainda não está configurado."}
        url = authorization_url(telegram_user_id, chat_id, "personal")
        return {"ok": True, "login_url": url, "resposta": f"Entre pelo Keycloak: {url}"}
    try:
        payload = record_linked_telegram_expense(
            db,
            telegram_user_id=telegram_user_id,
            telegram_username=telegram_username,
            phone=phone,
            text=pedido["texto"],
            stored_path=stored_path,
            original_filename=original_filename,
            content_type=content_type,
            source=source,
        )
    except HTTPException as exc:
        if exc.status_code == 403:
            return {
                "ok": False,
                "status": 403,
                "detail": exc.detail,
                "resposta": "Esta conta Telegram ainda não está ligada a um perfil. A despesa não foi registrada.",
            }
        raise
    if stored_path:
        payload["resposta"] = payload.get("message") or "Comprovante recebido."
        return payload
    payload["resposta"] = payload.get("message") or "Despesa registrada."
    return payload
