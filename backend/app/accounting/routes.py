from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.accounting.deps import current_profile, require_kind
from app.accounting.service import (
    classify_expense,
    expense_payload,
    list_expenses,
    list_receipts,
    record_expense,
    record_receipt_with_extraction,
)
from app.db import get_db
from app.files import save_upload
from app.models import Expense, Profile, Receipt, TelegramLink
from app.schemas import ClassifyIn, ProfileUpdate

router = APIRouter()


@router.get("/api/v1/profile")
def get_profile(profile: Profile = Depends(current_profile)):
    return {
        "id": profile.id,
        "display_name": profile.display_name,
        "email": profile.email,
        "keycloak_sub": profile.keycloak_sub,
    }


@router.put("/api/v1/profile")
def update_profile(body: ProfileUpdate, profile: Profile = Depends(current_profile), db: Session = Depends(get_db)):
    profile.display_name = body.display_name.strip()
    db.commit()
    db.refresh(profile)
    return {"id": profile.id, "display_name": profile.display_name, "email": profile.email}


@router.get("/api/v1/expenses")
def get_expenses(
    kind: Optional[str] = Query(default=None),
    profile: Profile = Depends(current_profile),
    db: Session = Depends(get_db),
):
    return list_expenses(db, profile, kind)


@router.post("/api/v1/expenses")
async def create_expense(
    description: str = Form(""),
    amount: str = Form(""),
    expense_kind: str = Form(""),
    telegram_user_id: str = Form(""),
    message: str = Form(""),
    file: Optional[UploadFile] = File(None),
    profile: Profile = Depends(current_profile),
    db: Session = Depends(get_db),
):
    link = None
    if telegram_user_id.strip():
        link = (
            db.query(TelegramLink)
            .filter(TelegramLink.profile_id == profile.id, TelegramLink.telegram_user_id == telegram_user_id.strip())
            .one_or_none()
        )
        if not link:
            raise HTTPException(status_code=400, detail="Esta conta Telegram não está ligada a este perfil.")
    kind = (link.expense_kind if link and not expense_kind.strip() else expense_kind.strip()) or "personal"
    kind = require_kind(kind)
    stored_path = ""
    original_filename = ""
    content_type = ""
    source = "message" if message.strip() and not file else "upload"
    if file and file.filename:
        stored_path, original_filename, content_type = save_upload(file)
        if content_type.startswith("image/"):
            source = "photo"
        elif content_type == "application/pdf" or original_filename.lower().endswith(".pdf"):
            source = "pdf"
    texto = description.strip() or message.strip()
    if not texto and not stored_path:
        raise HTTPException(status_code=400, detail="Envie um PDF, uma foto ou uma mensagem.")
    if stored_path and source in {"pdf", "photo"}:
        return record_receipt_with_extraction(
            db,
            profile_id=profile.id,
            expense_kind=kind,
            source=source,
            stored_path=stored_path,
            original_filename=original_filename,
            content_type=content_type,
            telegram_user_id=link.telegram_user_id if link else "",
            telegram_username=link.telegram_username if link else "",
            telegram_phone=link.phone if link else "",
        )
    valor = None
    if amount.strip():
        try:
            valor = Decimal(amount.replace(",", "."))
        except InvalidOperation as exc:
            raise HTTPException(status_code=400, detail="Valor inválido") from exc
    expense = record_expense(
        db,
        profile_id=profile.id,
        expense_kind=kind,
        source=source,
        description=texto,
        amount=valor,
        telegram_user_id=link.telegram_user_id if link else "",
        telegram_username=link.telegram_username if link else "",
        telegram_phone=link.phone if link else "",
        original_filename=original_filename,
        content_type=content_type,
        stored_path=stored_path,
    )
    payload = expense_payload(expense)
    return {
        **payload,
        "message": "Despesa registrada.",
        "expenses": [payload],
    }


@router.post("/api/v1/expenses/{expense_id}/classify")
def classify(
    expense_id: int,
    body: ClassifyIn,
    profile: Profile = Depends(current_profile),
    db: Session = Depends(get_db),
):
    return classify_expense(db, profile, expense_id, body.expense_kind, body.category)


@router.get("/api/v1/receipts")
def get_receipts(profile: Profile = Depends(current_profile), db: Session = Depends(get_db)):
    return {"items": list_receipts(db, profile)}


@router.get("/api/v1/receipts/{receipt_id}/file")
def download_receipt(receipt_id: int, profile: Profile = Depends(current_profile), db: Session = Depends(get_db)):
    receipt = db.query(Receipt).filter(Receipt.id == receipt_id, Receipt.profile_id == profile.id).one_or_none()
    if not receipt or not receipt.stored_path:
        raise HTTPException(status_code=404, detail="Arquivo não encontrado")
    path = Path(receipt.stored_path)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Arquivo não encontrado")
    return FileResponse(
        path,
        filename=receipt.original_filename or path.name,
        media_type=receipt.content_type or None,
        content_disposition_type="inline",
    )


@router.get("/api/v1/expenses/{expense_id}/file")
def download_expense(expense_id: int, profile: Profile = Depends(current_profile), db: Session = Depends(get_db)):
    expense = db.query(Expense).filter(Expense.id == expense_id, Expense.profile_id == profile.id).one_or_none()
    if not expense or not expense.stored_path:
        raise HTTPException(status_code=404, detail="Arquivo não encontrado")
    path = Path(expense.stored_path)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Arquivo não encontrado")
    return FileResponse(path, filename=expense.original_filename or path.name, media_type=expense.content_type or None)
