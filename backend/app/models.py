from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

EXPENSE_KINDS = ("personal", "commercial", "sitio")


class Profile(Base):
    __tablename__ = "profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    keycloak_sub: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(200), default="")
    email: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    telegram_links: Mapped[list["TelegramLink"]] = relationship(back_populates="profile")
    expenses: Mapped[list["Expense"]] = relationship(back_populates="profile")
    receipts: Mapped[list["Receipt"]] = relationship(back_populates="profile")


class TelegramLink(Base):
    __tablename__ = "telegram_links"
    __table_args__ = (UniqueConstraint("telegram_user_id", name="uq_telegram_user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("profiles.id"), index=True)
    telegram_user_id: Mapped[str] = mapped_column(String(64), index=True)
    telegram_username: Mapped[str] = mapped_column(String(128), default="")
    phone: Mapped[str] = mapped_column(String(32), default="")
    expense_kind: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    profile: Mapped[Profile] = relationship(back_populates="telegram_links")


class Receipt(Base):
    __tablename__ = "receipts"

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("profiles.id"), index=True)
    expense_kind: Mapped[str] = mapped_column(String(32), index=True)
    source: Mapped[str] = mapped_column(String(32), default="upload")
    telegram_user_id: Mapped[str] = mapped_column(String(64), default="")
    telegram_username: Mapped[str] = mapped_column(String(128), default="")
    telegram_phone: Mapped[str] = mapped_column(String(32), default="")
    original_filename: Mapped[str] = mapped_column(String(255), default="")
    content_type: Mapped[str] = mapped_column(String(128), default="")
    stored_path: Mapped[str] = mapped_column(String(500), default="")
    extraction_status: Mapped[str] = mapped_column(String(32), default="none")
    extraction_method: Mapped[str] = mapped_column(String(32), default="local")
    extraction_note: Mapped[str] = mapped_column(Text, default="")
    extracted_text: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    profile: Mapped[Profile] = relationship(back_populates="receipts")
    expenses: Mapped[list["Expense"]] = relationship(back_populates="receipt")


class Expense(Base):
    __tablename__ = "expenses"

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("profiles.id"), index=True)
    receipt_id: Mapped[Optional[int]] = mapped_column(ForeignKey("receipts.id"), nullable=True, index=True)
    expense_kind: Mapped[str] = mapped_column(String(32), index=True)
    source: Mapped[str] = mapped_column(String(32), default="upload")
    description: Mapped[str] = mapped_column(Text, default="")
    amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)
    expense_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False)
    category: Mapped[str] = mapped_column(String(80), default="")
    merchant: Mapped[str] = mapped_column(String(120), default="", index=True)
    classified: Mapped[bool] = mapped_column(Boolean, default=False)
    telegram_user_id: Mapped[str] = mapped_column(String(64), default="")
    telegram_username: Mapped[str] = mapped_column(String(128), default="")
    telegram_phone: Mapped[str] = mapped_column(String(32), default="")
    original_filename: Mapped[str] = mapped_column(String(255), default="")
    content_type: Mapped[str] = mapped_column(String(128), default="")
    stored_path: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    profile: Mapped[Profile] = relationship(back_populates="expenses")
    receipt: Mapped[Optional[Receipt]] = relationship(back_populates="expenses")


class MerchantRule(Base):
    __tablename__ = "merchant_rules"
    __table_args__ = (UniqueConstraint("profile_id", "merchant_key", name="uq_profile_merchant"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("profiles.id"), index=True)
    merchant_key: Mapped[str] = mapped_column(String(120), index=True)
    expense_kind: Mapped[str] = mapped_column(String(32))
    category: Mapped[str] = mapped_column(String(80), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
