from __future__ import annotations

import base64
import json
from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import Optional

import httpx

from app.accounting.extract import ExtractedLine, ExtractionResult, parse_amount, parse_date
from app.config import get_settings

PROMPT = (
    "Extraia cada linha de despesa deste comprovante. "
    "Devolva só JSON no formato "
    '{"lines":[{"description":"...","amount":"12.34","date":"YYYY-MM-DD"}]}. '
    "Use amount e date nulos quando o campo não estiver legível. "
    "Não invente valores, datas ou descrições. "
    "Não inclua totais, pagamentos, saldos ou juros de tabela."
)


def try_gpt_extract(path: Path, text: str, content_type: str = "", filename: str = "") -> Optional[ExtractionResult]:
    settings = get_settings()
    chave = settings.openai_api_key.strip()
    if not chave:
        return None
    conteudo = _pedido(path, text, content_type, filename)
    if not conteudo:
        return ExtractionResult(
            text=text,
            lines=[],
            note="Nenhuma despesa encontrada. A API GPT não recebeu um conteúdo pequeno o bastante para ler.",
            status="none",
            method="gpt",
        )
    try:
        resposta = httpx.post(
            settings.openai_base_url.rstrip("/") + "/chat/completions",
            headers={"Authorization": f"Bearer {chave}", "Content-Type": "application/json"},
            json={
                "model": settings.openai_model,
                "temperature": 0,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": PROMPT},
                    {"role": "user", "content": conteudo},
                ],
            },
            timeout=30,
        )
        resposta.raise_for_status()
        corpo = resposta.json()
        bruto = corpo["choices"][0]["message"]["content"]
        dados = json.loads(bruto)
    except Exception:
        return ExtractionResult(
            text=text,
            lines=[],
            note="Nenhuma despesa encontrada. A leitura local falhou e a API GPT não devolveu as linhas.",
            status="none",
            method="gpt",
        )
    linhas = _linhas(dados)
    if not linhas:
        return ExtractionResult(
            text=text,
            lines=[],
            note="Nenhuma despesa encontrada. A leitura local e a API GPT não acharam linhas.",
            status="none",
            method="gpt",
        )
    return ExtractionResult(
        text=text,
        lines=linhas,
        note=f"Leitura pela API GPT. {len(linhas)} despesa(s) extraída(s) do comprovante.",
        status="found",
        method="gpt",
    )


def _pedido(path: Path, text: str, content_type: str, filename: str) -> list[dict]:
    if text.strip():
        recorte = text.strip()[:8000]
        return [{"type": "text", "text": recorte}]
    imagem = _imagem_pequena(path, content_type, filename)
    if not imagem:
        return []
    return [
        {"type": "text", "text": "Leia as despesas desta imagem de comprovante."},
        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{imagem}", "detail": "low"}},
    ]


def _imagem_pequena(path: Path, content_type: str, filename: str) -> str:
    nome = (filename or path.name).lower()
    tipo = (content_type or "").lower()
    origem = path
    temporario = None
    try:
        if tipo == "application/pdf" or nome.endswith(".pdf") or path.suffix.lower() == ".pdf":
            import subprocess
            import tempfile

            pasta = tempfile.TemporaryDirectory()
            temporario = pasta
            prefixo = Path(pasta.name) / "pagina"
            subprocess.run(
                ["pdftoppm", "-png", "-r", "100", "-f", "1", "-l", "1", str(path), str(prefixo)],
                check=True,
                capture_output=True,
            )
            paginas = sorted(Path(pasta.name).glob("pagina*.png"))
            if not paginas:
                return ""
            origem = paginas[0]
        from PIL import Image

        imagem = Image.open(origem).convert("RGB")
        imagem.thumbnail((1024, 1024))
        buffer = BytesIO()
        imagem.save(buffer, format="JPEG", quality=55)
        return base64.b64encode(buffer.getvalue()).decode("ascii")
    except Exception:
        return ""
    finally:
        if temporario is not None:
            temporario.cleanup()


def _linhas(dados: dict) -> list[ExtractedLine]:
    linhas: list[ExtractedLine] = []
    for item in dados.get("lines") or []:
        if not isinstance(item, dict):
            continue
        descricao = str(item.get("description") or "").strip()
        valor = _valor(item.get("amount"))
        data = _data(item.get("date"))
        if not descricao and valor is None:
            continue
        linhas.append(
            ExtractedLine(
                description=descricao,
                amount=valor,
                expense_date=data,
                needs_review=valor is None or not descricao or data is None,
                raw=json.dumps(item, ensure_ascii=False),
            )
        )
    return linhas


def _valor(raw) -> Optional[Decimal]:
    if raw is None or raw == "":
        return None
    if isinstance(raw, (int, float, Decimal)):
        return parse_amount(f"{Decimal(str(raw)):.2f}")
    return parse_amount(str(raw).replace(".", ",") if str(raw).count(".") == 1 and "," not in str(raw) else str(raw))


def _data(raw) -> Optional[date]:
    if not raw:
        return None
    texto = str(raw).strip()
    lida = parse_date(texto)
    if lida:
        return lida
    try:
        return date.fromisoformat(texto)
    except ValueError:
        return None
