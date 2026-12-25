from datetime import date
from decimal import Decimal
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.accounting.classify import learn_classification, lookup_classification, merchant_key
from app.accounting.deps import require_kind
from app.accounting.extract import extract_receipt
from app.models import EXPENSE_KINDS, Expense, Profile, Receipt, TelegramLink
from app.schemas import ExpenseOut


def expense_payload(expense: Expense) -> dict:
    dados = ExpenseOut.model_validate(expense).model_dump(mode="json")
    if isinstance(expense.expense_date, date):
        dados["expense_date"] = expense.expense_date.isoformat()
    dados["needs_review"] = bool(expense.needs_review)
    dados["receipt_id"] = expense.receipt_id
    dados["category"] = expense.category or ""
    dados["merchant"] = expense.merchant or ""
    dados["classified"] = bool(expense.classified)
    return dados


def receipt_payload(receipt: Receipt) -> dict:
    return {
        "id": receipt.id,
        "expense_kind": receipt.expense_kind,
        "source": receipt.source,
        "original_filename": receipt.original_filename,
        "content_type": receipt.content_type,
        "extraction_status": receipt.extraction_status,
        "extraction_method": receipt.extraction_method,
        "extraction_note": receipt.extraction_note,
        "telegram_user_id": receipt.telegram_user_id,
        "telegram_phone": receipt.telegram_phone,
        "created_at": receipt.created_at.isoformat() if receipt.created_at else None,
        "expenses": [expense_payload(item) for item in receipt.expenses],
    }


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


def list_receipts(db: Session, profile: Profile) -> list[dict]:
    recibos = (
        db.query(Receipt)
        .filter(Receipt.profile_id == profile.id)
        .order_by(Receipt.created_at.desc(), Receipt.id.desc())
        .all()
    )
    return [receipt_payload(item) for item in recibos]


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
    receipt_id: Optional[int] = None,
    expense_date: Optional[date] = None,
    needs_review: bool = False,
    category: str = "",
    merchant: str = "",
    classified: bool = False,
) -> Expense:
    expense = Expense(
        profile_id=profile_id,
        receipt_id=receipt_id,
        expense_kind=require_kind(expense_kind),
        source=source,
        description=description,
        amount=amount,
        expense_date=expense_date,
        needs_review=needs_review,
        category=category,
        merchant=merchant or merchant_key(description),
        classified=classified,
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


def record_receipt_with_extraction(
    db: Session,
    profile_id: int,
    expense_kind: str,
    source: str,
    stored_path: str,
    original_filename: str,
    content_type: str,
    telegram_user_id: str = "",
    telegram_username: str = "",
    telegram_phone: str = "",
) -> dict:
    resultado = extract_receipt(stored_path, content_type, original_filename)
    receipt = Receipt(
        profile_id=profile_id,
        expense_kind=require_kind(expense_kind),
        source=source,
        telegram_user_id=telegram_user_id,
        telegram_username=telegram_username,
        telegram_phone=telegram_phone,
        original_filename=original_filename,
        content_type=content_type,
        stored_path=stored_path,
        extraction_status=resultado.status,
        extraction_method=resultado.method,
        extraction_note=resultado.note,
        extracted_text=resultado.text,
    )
    db.add(receipt)
    db.commit()
    db.refresh(receipt)
    despesas = []
    for linha in resultado.lines:
        regra = lookup_classification(db, profile_id, linha.description)
        classificado = regra is not None
        despesas.append(
            record_expense(
                db,
                profile_id=profile_id,
                expense_kind=regra.expense_kind if regra else expense_kind,
                source=source,
                description=linha.description,
                amount=linha.amount,
                expense_date=linha.expense_date,
                needs_review=linha.needs_review or not classificado,
                category=regra.category if regra else "",
                merchant=merchant_key(linha.description),
                classified=classificado,
                telegram_user_id=telegram_user_id,
                telegram_username=telegram_username,
                telegram_phone=telegram_phone,
                original_filename=original_filename,
                content_type=content_type,
                stored_path=stored_path,
                receipt_id=receipt.id,
            )
        )
    db.refresh(receipt)
    return {
        "ok": True,
        "message": resultado.note,
        "receipt": receipt_payload(receipt),
        "expenses": [expense_payload(item) for item in despesas],
    }


def classify_expense(db: Session, profile: Profile, expense_id: int, expense_kind: str, category: str) -> dict:
    expense = db.query(Expense).filter(Expense.id == expense_id, Expense.profile_id == profile.id).one_or_none()
    if not expense:
        raise HTTPException(status_code=404, detail="Despesa não encontrada")
    kind = require_kind(expense_kind)
    categoria = category.strip()
    if not categoria:
        raise HTTPException(status_code=400, detail="Informe a categoria.")
    expense.expense_kind = kind
    expense.category = categoria
    expense.classified = True
    expense.merchant = expense.merchant or merchant_key(expense.description)
    expense.needs_review = expense.amount is None or not expense.description or expense.expense_date is None
    db.commit()
    learn_classification(db, profile.id, expense.description, kind, categoria)
    db.refresh(expense)
    return expense_payload(expense)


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
) -> dict:
    link = db.query(TelegramLink).filter(TelegramLink.telegram_user_id == str(telegram_user_id)).one_or_none()
    if not link:
        raise HTTPException(
            status_code=403,
            detail="Conta Telegram não vinculada. A despesa não entra no registro de ninguém.",
        )
    origem_user = str(telegram_user_id)
    origem_nome = telegram_username or link.telegram_username
    origem_fone = phone or link.phone
    if stored_path:
        return record_receipt_with_extraction(
            db,
            profile_id=link.profile_id,
            expense_kind=link.expense_kind,
            source=source,
            stored_path=stored_path,
            original_filename=original_filename,
            content_type=content_type,
            telegram_user_id=origem_user,
            telegram_username=origem_nome,
            telegram_phone=origem_fone,
        )
    expense = record_expense(
        db,
        profile_id=link.profile_id,
        expense_kind=link.expense_kind,
        source=source,
        description=text,
        telegram_user_id=origem_user,
        telegram_username=origem_nome,
        telegram_phone=origem_fone,
        original_filename=original_filename,
        content_type=content_type,
        stored_path=stored_path,
    )
    payload = expense_payload(expense)
    return {
        **payload,
        "message": f"Despesa registrada como {expense.expense_kind}.",
        "expenses": [payload],
    }
