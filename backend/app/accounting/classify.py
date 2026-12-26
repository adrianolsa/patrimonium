from __future__ import annotations

import re
from typing import Optional

from sqlalchemy.orm import Session

from app.models import Expense, MerchantRule


def merchant_key(description: str) -> str:
    texto = (description or "").upper()
    texto = re.sub(r"\s*-\s*PARCELA\s+\d+\s*/\s*\d+", " ", texto)
    texto = re.sub(r"[^A-Z0-9]+", " ", texto)
    return " ".join(texto.split())[:120]


def lookup_classification(db: Session, profile_id: int, description: str) -> Optional[MerchantRule]:
    chave = merchant_key(description)
    if not chave:
        return None
    regra = (
        db.query(MerchantRule)
        .filter(MerchantRule.profile_id == profile_id, MerchantRule.merchant_key == chave)
        .one_or_none()
    )
    if regra:
        return regra
    anterior = (
        db.query(Expense)
        .filter(
            Expense.profile_id == profile_id,
            Expense.classified.is_(True),
            Expense.merchant == chave,
        )
        .order_by(Expense.id.desc())
        .first()
    )
    if not anterior:
        anterior = (
            db.query(Expense)
            .filter(
                Expense.profile_id == profile_id,
                Expense.classified.is_(True),
                Expense.description == description,
            )
            .order_by(Expense.id.desc())
            .first()
        )
    if not anterior:
        return None
    return MerchantRule(
        profile_id=profile_id,
        merchant_key=chave,
        expense_kind=anterior.expense_kind,
        category=anterior.category,
    )


def learn_classification(db: Session, profile_id: int, description: str, expense_kind: str, category: str) -> MerchantRule:
    chave = merchant_key(description)
    regra = (
        db.query(MerchantRule)
        .filter(MerchantRule.profile_id == profile_id, MerchantRule.merchant_key == chave)
        .one_or_none()
    )
    if regra:
        regra.expense_kind = expense_kind
        regra.category = category
    else:
        regra = MerchantRule(
            profile_id=profile_id,
            merchant_key=chave,
            expense_kind=expense_kind,
            category=category,
        )
        db.add(regra)
    pendentes = (
        db.query(Expense)
        .filter(
            Expense.profile_id == profile_id,
            Expense.merchant == chave,
            Expense.classified.is_(False),
        )
        .all()
    )
    for item in pendentes:
        item.expense_kind = expense_kind
        item.category = category
        item.classified = True
        item.needs_review = item.amount is None or not item.description or item.expense_date is None
    db.commit()
    db.refresh(regra)
    return regra
