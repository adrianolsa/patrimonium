from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field


class LocalLogin(BaseModel):
    nome: str = Field(min_length=1, max_length=200)


class TokenExchange(BaseModel):
    code: str = Field(min_length=1, max_length=2048)
    redirect_uri: str = Field(min_length=1, max_length=500)
    code_verifier: str = Field(min_length=43, max_length=256)


class ProfileUpdate(BaseModel):
    display_name: str = Field(min_length=1, max_length=200)


class TelegramLinkIn(BaseModel):
    telegram_user_id: str = Field(min_length=1, max_length=64)
    telegram_username: str = ""
    phone: str = ""
    expense_kind: str


class TelegramIncoming(BaseModel):
    telegram_user_id: str
    telegram_username: str = ""
    phone: str = ""
    text: str = ""
    filename: str = ""


class ExpenseOut(BaseModel):
    id: int
    expense_kind: str
    source: str
    description: str
    amount: Optional[Decimal]
    telegram_user_id: str
    telegram_username: str
    telegram_phone: str
    original_filename: str
    content_type: str
    created_at: datetime

    model_config = {"from_attributes": True}
