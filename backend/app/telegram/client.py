from pathlib import Path

import httpx

from app.config import get_settings


async def telegram_api(method: str, **params):
    token = get_settings().telegram_bot_token
    url = f"https://api.telegram.org/bot{token}/{method}"
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(url, json=params)
        response.raise_for_status()
        return response.json()


async def download_telegram_file(file_id: str) -> tuple[bytes, str]:
    info = await telegram_api("getFile", file_id=file_id)
    file_path = info.get("result", {}).get("file_path") or ""
    token = get_settings().telegram_bot_token
    url = f"https://api.telegram.org/file/bot{token}/{file_path}"
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.get(url)
        response.raise_for_status()
        return response.content, Path(file_path).name
