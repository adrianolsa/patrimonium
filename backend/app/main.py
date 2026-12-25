from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Optional

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.accounting.routes import router as accounting_router
from app.auth.routes import router as auth_router
from app.chatbot.routes import router as chatbot_router
from app.config import get_settings
from app.db import Base, engine, ensure_schema
from app.telegram.routes import poll_telegram, router as telegram_router

settings = get_settings()
app = FastAPI(title=settings.app_name)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth_router)
app.include_router(accounting_router)
app.include_router(chatbot_router)
app.include_router(telegram_router)

_polling_task: Optional[asyncio.Task] = None


def static_dir() -> Optional[Path]:
    candidatos = [
        Path(__file__).resolve().parent / "static",
        Path(__file__).resolve().parents[2] / "frontend" / "dist",
    ]
    for pasta in candidatos:
        if (pasta / "index.html").is_file():
            return pasta
    return None


@app.on_event("startup")
async def startup() -> None:
    Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    ensure_schema()
    global _polling_task
    if settings.telegram_ready and settings.telegram_polling:
        _polling_task = asyncio.create_task(poll_telegram())


@app.get("/health")
def health():
    return {
        "ok": True,
        "app": settings.app_name,
        "parts": ["ui", "api", "telegram", "chatbot", "accounting"],
    }


_STATIC = static_dir()
if _STATIC:
    assets = _STATIC / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/")
    def spa_root():
        return FileResponse(_STATIC / "index.html")

    @app.get("/{caminho:path}")
    def spa_fallback(caminho: str):
        arquivo = _STATIC / caminho
        if arquivo.is_file():
            return FileResponse(arquivo)
        return FileResponse(_STATIC / "index.html")
