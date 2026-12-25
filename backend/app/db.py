from collections.abc import Generator

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


settings = get_settings()
engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def ensure_schema() -> None:
    inspector = inspect(engine)
    if "expenses" not in inspector.get_table_names():
        return
    colunas = {coluna["name"] for coluna in inspector.get_columns("expenses")}
    alters = []
    if "receipt_id" not in colunas:
        alters.append("ALTER TABLE expenses ADD COLUMN receipt_id INTEGER")
    if "expense_date" not in colunas:
        alters.append("ALTER TABLE expenses ADD COLUMN expense_date DATE")
    if "needs_review" not in colunas:
        alters.append("ALTER TABLE expenses ADD COLUMN needs_review BOOLEAN DEFAULT FALSE")
    if "category" not in colunas:
        alters.append("ALTER TABLE expenses ADD COLUMN category VARCHAR(80) DEFAULT ''")
    if "merchant" not in colunas:
        alters.append("ALTER TABLE expenses ADD COLUMN merchant VARCHAR(120) DEFAULT ''")
    if "classified" not in colunas:
        alters.append("ALTER TABLE expenses ADD COLUMN classified BOOLEAN DEFAULT FALSE")
    if "receipts" in inspector.get_table_names():
        recibos = {coluna["name"] for coluna in inspector.get_columns("receipts")}
        if "extraction_method" not in recibos:
            alters.append("ALTER TABLE receipts ADD COLUMN extraction_method VARCHAR(32) DEFAULT 'local'")
    if not alters:
        return
    with engine.begin() as conexao:
        for comando in alters:
            conexao.execute(text(comando))


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
