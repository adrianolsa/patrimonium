from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.chatbot.service import tratar_entrada
from app.db import get_db
from app.schemas import TelegramIncoming

router = APIRouter()


@router.post("/api/v1/telegram/incoming")
@router.post("/api/v1/chatbot/message")
def receber_mensagem(body: TelegramIncoming, db: Session = Depends(get_db)):
    resultado = tratar_entrada(
        db,
        telegram_user_id=body.telegram_user_id,
        telegram_username=body.telegram_username,
        phone=body.phone,
        text=body.text,
        source="message",
    )
    if resultado.get("status") == 403:
        raise HTTPException(status_code=403, detail=resultado.get("detail"))
    return resultado
