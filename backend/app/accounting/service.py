from decimal import Decimal
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.accounting.deps import require_kind
from app.models import EXPENSE_KINDS, Expense, Profile, TelegramLink
from app.schemas import ExpenseOut


def expense_payload(expense: Expense) -> dict:
    return ExpenseOut.model_validate(expense).model_dump(mode="json")


def list_expenses(db: Session, profile: Profile, kind: Optional[str] = None) -> dict:
    query = db.query(Expense).filter(Expense.profile_id == profile.id)
    if kind:
        query = query.filter(Expense.expense_kind == require_kind(kind))
    expenses = query.order_by(Expense.created_at.desc(), Expense.id.desc()).all()
    grouped = {item: [] for item in EXPENSE_KINDS}
    for expense in expenses:
        grouped[expense.expense_kind].append(expense_payload(expense))
    if kind:
        return {"kind": kind, "items": grouped[kind]}
    return {"groups": grouped}


def record_expense(
    db: Session,
    profile_id: int,
    expense_kind: str,
    source: str,
    description: str,
    amount: Optional[Decimal] = None,
    telegram_user_id: str = "",
    telegram_username: str = "",
    telegram_phone: str = "",
    original_filename: str = "",
    content_type: str = "",
    stored_path: str = "",
) -> Expense:
    expense = Expense(
        profile_id=profile_id,
        expense_kind=require_kind(expense_kind),
        source=source,
        description=description,
        amount=amount,
        telegram_user_id=telegram_user_id,
        telegram_username=telegram_username,
        telegram_phone=telegram_phone,
        original_filename=original_filename,
        content_type=content_type,
        stored_path=stored_path,
    )
    db.add(expense)
    db.commit()
    db.refresh(expense)
    return expense


def record_linked_telegram_expense(
    db: Session,
    telegram_user_id: str,
    telegram_username: str,
    phone: str,
    text: str,
    stored_path: str = "",
    original_filename: str = "",
    content_type: str = "",
    source: str = "telegram",
) -> Expense:
    link = db.query(TelegramLink).filter(TelegramLink.telegram_user_id == str(telegram_user_id)).one_or_none()
    if not link:
        raise HTTPException(
            status_code=403,
            detail="Conta Telegram não vinculada. A despesa não entra no registro de ninguém.",
        )
    return record_expense(
        db,
        profile_id=link.profile_id,
        expense_kind=link.expense_kind,
        source=source,
        description=text,
        telegram_user_id=str(telegram_user_id),
        telegram_username=telegram_username or link.telegram_username,
        telegram_phone=phone or link.phone,
        original_filename=original_filename,
        content_type=content_type,
        stored_path=stored_path,
    )
