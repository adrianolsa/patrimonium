from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy.orm import Session

from app.accounting.deps import current_profile, profile_for, require_kind
from app.auth import claims_from_token, exchange_code, password_login
from app.chatbot.service import tratar_entrada
from app.config import get_settings
from app.db import SessionLocal, get_db
from app.files import save_bytes
from app.models import Profile, TelegramLink
from app.schemas import TelegramLinkIn
from app.telegram.client import download_telegram_file, telegram_api
from app.telegram.oidc import authorization_url, ler_init_data, pop_tracker, telegram_callback_uri

router = APIRouter()
settings = get_settings()
_last_update_id = 0

PAGINA_ENTRAR = """<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Entrar no PatrimoniumBR</title>
  <style>
    body { font-family: sans-serif; background: #eef3f7; margin: 0; }
    main { width: min(100%, 24rem); margin: 0 auto; padding: 2rem 1.25rem; }
    form { display: grid; gap: 0.85rem; padding: 1.15rem; background: #fff; border-radius: 12px; }
    input, select, button { font: inherit; padding: 0.7rem; }
    button { background: #1f4d3a; color: #fff; border: 0; border-radius: 8px; }
  </style>
</head>
<body>
  <main>
    <h1>PatrimoniumBR</h1>
    <p>Entre com o usuário e a senha do Keycloak. Dentro do Telegram, esta página liga a conta ao perfil.</p>
    <form id="entrar">
      <label>Usuário <input name="usuario" required></label>
      <label>Senha <input name="senha" type="password" required></label>
      <label>Tipo desta conta Telegram
        <select name="expense_kind">
          <option value="personal">Pessoal</option>
          <option value="commercial">Comercial</option>
          <option value="sitio">Sítio</option>
        </select>
      </label>
      <button type="submit">Entrar</button>
    </form>
    <p id="aviso"></p>
  </main>
  <script src="https://telegram.org/js/telegram-web-app.js"></script>
  <script>
    const telegram = window.Telegram && window.Telegram.WebApp;
    if (telegram) { telegram.ready(); telegram.expand(); }
    document.getElementById("entrar").addEventListener("submit", async (evento) => {
      evento.preventDefault();
      const dados = new FormData(evento.target);
      const resposta = await fetch("/telegram/app/entrar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          usuario: String(dados.get("usuario") || "").trim(),
          senha: String(dados.get("senha") || ""),
          expense_kind: String(dados.get("expense_kind") || "personal"),
          init_data: telegram && telegram.initData ? telegram.initData : ""
        })
      });
      const corpo = await resposta.json().catch(() => ({}));
      document.getElementById("aviso").textContent = resposta.ok
        ? ("Olá, " + (corpo.nome || "") + (corpo.vinculado ? ". Telegram ligado ao perfil." : ". Abra dentro do Telegram para vincular."))
        : (corpo.detail || "Não foi possível entrar.");
    });
  </script>
</body>
</html>
"""


@router.get("/api/v1/telegram-links")
def list_links(profile: Profile = Depends(current_profile), db: Session = Depends(get_db)):
    links = db.query(TelegramLink).filter(TelegramLink.profile_id == profile.id).order_by(TelegramLink.id).all()
    return [
        {
            "id": link.id,
            "telegram_user_id": link.telegram_user_id,
            "telegram_username": link.telegram_username,
            "phone": link.phone,
            "expense_kind": link.expense_kind,
        }
        for link in links
    ]


@router.post("/api/v1/telegram-links")
def create_link(body: TelegramLinkIn, profile: Profile = Depends(current_profile), db: Session = Depends(get_db)):
    kind = require_kind(body.expense_kind)
    existing = db.query(TelegramLink).filter(TelegramLink.telegram_user_id == body.telegram_user_id.strip()).one_or_none()
    if existing and existing.profile_id != profile.id:
        raise HTTPException(status_code=409, detail="Esta conta Telegram já está ligada a outro perfil.")
    if existing:
        existing.telegram_username = body.telegram_username.strip()
        existing.phone = body.phone.strip()
        existing.expense_kind = kind
        db.commit()
        db.refresh(existing)
        link = existing
    else:
        link = TelegramLink(
            profile_id=profile.id,
            telegram_user_id=body.telegram_user_id.strip(),
            telegram_username=body.telegram_username.strip(),
            phone=body.phone.strip(),
            expense_kind=kind,
        )
        db.add(link)
        db.commit()
        db.refresh(link)
    return {
        "id": link.id,
        "telegram_user_id": link.telegram_user_id,
        "telegram_username": link.telegram_username,
        "phone": link.phone,
        "expense_kind": link.expense_kind,
    }


@router.delete("/api/v1/telegram-links/{link_id}")
def delete_link(link_id: int, profile: Profile = Depends(current_profile), db: Session = Depends(get_db)):
    link = db.query(TelegramLink).filter(TelegramLink.id == link_id, TelegramLink.profile_id == profile.id).one_or_none()
    if not link:
        raise HTTPException(status_code=404, detail="Vínculo não encontrado")
    db.delete(link)
    db.commit()
    return {"ok": True}


async def process_telegram_update(update: dict, db: Session) -> Optional[dict]:
    message = update.get("message") or update.get("edited_message")
    if not message:
        return None
    sender = message.get("from") or {}
    telegram_user_id = str(sender.get("id") or "")
    username = sender.get("username") or ""
    chat_id = message.get("chat", {}).get("id")
    contact = message.get("contact") or {}
    phone = contact.get("phone_number") or ""
    text = message.get("text") or message.get("caption") or ""
    stored_path = ""
    original_filename = ""
    content_type = ""
    source = "message"
    if settings.telegram_ready and message.get("document"):
        document = message["document"]
        data, name = await download_telegram_file(document["file_id"])
        original_filename = document.get("file_name") or name
        content_type = document.get("mime_type") or "application/octet-stream"
        stored_path = save_bytes(data, original_filename, content_type)
        if content_type.startswith("image/") or original_filename.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".gif")):
            source = "photo"
        elif content_type == "application/pdf" or original_filename.lower().endswith(".pdf"):
            source = "pdf"
        else:
            source = "upload"
    elif settings.telegram_ready and message.get("photo"):
        photo = message["photo"][-1]
        data, name = await download_telegram_file(photo["file_id"])
        original_filename = name or "foto.jpg"
        content_type = "image/jpeg"
        stored_path = save_bytes(data, original_filename, content_type)
        source = "photo"
    resultado = tratar_entrada(
        db,
        telegram_user_id=telegram_user_id,
        telegram_username=username,
        phone=phone,
        text=text,
        stored_path=stored_path,
        original_filename=original_filename,
        content_type=content_type,
        source=source,
        chat_id=str(chat_id or ""),
    )
    if settings.telegram_ready and chat_id and resultado.get("resposta"):
        await telegram_api("sendMessage", chat_id=chat_id, text=resultado["resposta"])
    if resultado.get("status") == 403:
        raise HTTPException(status_code=403, detail=resultado.get("detail"))
    return resultado


@router.post("/telegram/webhook")
async def telegram_webhook(request: Request, db: Session = Depends(get_db)):
    update = await request.json()
    try:
        result = await process_telegram_update(update, db)
    except HTTPException as exc:
        if exc.status_code == 403:
            return JSONResponse({"ok": False, "detail": exc.detail}, status_code=403)
        raise
    return {"ok": True, "result": result}


async def poll_telegram() -> None:
    global _last_update_id
    while True:
        try:
            payload = {"timeout": 10}
            if _last_update_id:
                payload["offset"] = _last_update_id + 1
            data = await telegram_api("getUpdates", **payload)
            for update in data.get("result") or []:
                update_id = update.get("update_id")
                if update_id and update_id > _last_update_id:
                    _last_update_id = update_id
                db = SessionLocal()
                try:
                    await process_telegram_update(update, db)
                except Exception:
                    db.rollback()
                finally:
                    db.close()
        except Exception:
            await asyncio.sleep(3)


@router.get("/telegram/auth/start")
def telegram_auth_start(telegram_user_id: str, chat_id: str = "", expense_kind: str = "personal"):
    require_kind(expense_kind)
    if not settings.keycloak_ready:
        raise HTTPException(status_code=503, detail="Keycloak não configurado")
    return {"authorization_url": authorization_url(telegram_user_id, chat_id, expense_kind)}


@router.get("/telegram/auth/callback")
async def telegram_auth_callback(
    state: Optional[str] = None,
    code: Optional[str] = None,
    error: Optional[str] = None,
    db: Session = Depends(get_db),
):
    if error or not state or not code:
        return HTMLResponse("<p>Não foi possível concluir o login do Telegram.</p>", status_code=400)
    tracker = pop_tracker(state)
    if not tracker:
        return HTMLResponse("<p>O retorno do login expirou. Tente de novo.</p>", status_code=400)
    tokens = await exchange_code(code, telegram_callback_uri(), "")
    claims = claims_from_token(tokens.get("id_token") or tokens["access_token"])
    identity = {
        "sub": str(claims.get("sub") or ""),
        "name": str(claims.get("name") or claims.get("preferred_username") or ""),
        "email": str(claims.get("email") or ""),
    }
    if not identity["sub"]:
        return HTMLResponse("<p>O Keycloak não identificou a conta.</p>", status_code=400)
    profile = profile_for(db, identity)
    telegram_user_id = tracker["telegram_user_id"]
    existing = db.query(TelegramLink).filter(TelegramLink.telegram_user_id == telegram_user_id).one_or_none()
    if existing and existing.profile_id != profile.id:
        return HTMLResponse("<p>Esta conta Telegram já está ligada a outro perfil.</p>", status_code=409)
    if not existing:
        db.add(
            TelegramLink(
                profile_id=profile.id,
                telegram_user_id=telegram_user_id,
                expense_kind=tracker.get("expense_kind") or "personal",
            )
        )
        db.commit()
    bot = settings.telegram_bot_username or "telegram"
    return HTMLResponse(
        f"""<!DOCTYPE html><html lang="pt-BR"><body>
        <p>Login feito. A conta Telegram ficou ligada ao perfil.</p>
        <p><a href="https://t.me/{bot}">Voltar ao Telegram</a></p>
        </body></html>"""
    )


@router.get("/telegram/app")
def pagina_entrar():
    return HTMLResponse(PAGINA_ENTRAR, headers={"Cache-Control": "no-store"})


@router.post("/telegram/app/entrar")
async def entrar_na_pagina(request: Request, db: Session = Depends(get_db)):
    body = await request.json()
    usuario = str(body.get("usuario") or "").strip()
    senha = str(body.get("senha") or "")
    init_data = str(body.get("init_data") or "")
    expense_kind = require_kind(str(body.get("expense_kind") or "personal"))
    if not usuario or not senha:
        raise HTTPException(status_code=400, detail="Informe usuário e senha.")
    telegram_user_id = None
    username = ""
    if init_data.strip():
        dados = ler_init_data(init_data, settings.telegram_bot_token)
        if not dados:
            raise HTTPException(status_code=401, detail="O Telegram não confirmou esta abertura.")
        telegram_user_id = dados["telegram_user_id"]
        username = dados.get("username") or ""
    tokens = await password_login(usuario, senha)
    claims = claims_from_token(tokens.get("id_token") or tokens["access_token"])
    identity = {
        "sub": str(claims.get("sub") or ""),
        "name": str(claims.get("name") or claims.get("preferred_username") or usuario),
        "email": str(claims.get("email") or ""),
    }
    if not identity["sub"]:
        raise HTTPException(status_code=502, detail="O Keycloak não devolveu a conta.")
    profile = profile_for(db, identity)
    vinculado = False
    if telegram_user_id:
        existing = db.query(TelegramLink).filter(TelegramLink.telegram_user_id == telegram_user_id).one_or_none()
        if existing and existing.profile_id != profile.id:
            raise HTTPException(status_code=409, detail="Esta conta Telegram já está ligada a outro perfil.")
        if existing:
            existing.expense_kind = expense_kind
            existing.telegram_username = username or existing.telegram_username
        else:
            db.add(
                TelegramLink(
                    profile_id=profile.id,
                    telegram_user_id=telegram_user_id,
                    telegram_username=username,
                    expense_kind=expense_kind,
                )
            )
        db.commit()
        vinculado = True
    return {"ok": True, "nome": identity["name"], "usuario": usuario, "vinculado": vinculado}
