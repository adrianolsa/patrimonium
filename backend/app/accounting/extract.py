from __future__ import annotations

import re
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Optional

DATE_RE = re.compile(r"\b(\d{2}[/-]\d{2}[/-]\d{2,4}|\d{4}-\d{2}-\d{2})\b")
AMOUNT_RE = re.compile(
    r"(?:R\$\s*)?(\d{1,3}(?:\.\d{3})+,\d{2}|\d+,\d{2}|\d+\.\d{2}|\d{1,3}(?:\.\d{3})+\.\d{2})"
)
SKIP_RE = re.compile(
    r"\b(total|subtotal|troco|pagamento|valor pago|saldo|cnpj|cpf|ie\b|endereco|endereço|telefone|cupom|nota fiscal|danfe)\b",
    re.I,
)
ITEM_RE = re.compile(r"[A-Za-zÀ-ÿ]{3,}")
STATEMENT_RE = re.compile(
    r"^(\d{2}/\d{2}/\d{2,4})\s+(.+?)\s+(?:R\$\s*)?"
    r"(-?\d{1,3}(?:\.\d{3})*,\d{2}|-?\d+,\d{2})"
    r"(?:\s+(?:-?\d{1,3}(?:\.\d{3})*,\d{2}|-?\d+,\d{2}))?\s*$"
)
STATEMENT_SKIP_RE = re.compile(
    r"\b(pagamentos?|estornos?|subtotais?|subtotal|juros|multa|anuidade|saque|rotativo|parcelamento)\b",
    re.I,
)


@dataclass
class ExtractedLine:
    description: str
    amount: Optional[Decimal]
    expense_date: Optional[date]
    needs_review: bool
    raw: str


@dataclass
class ExtractionResult:
    text: str
    lines: list[ExtractedLine]
    note: str
    status: str
    method: str = "local"


def parse_amount(raw: str) -> Optional[Decimal]:
    texto = raw.strip()
    if not texto:
        return None
    if "," in texto and "." in texto:
        if texto.rfind(",") > texto.rfind("."):
            texto = texto.replace(".", "").replace(",", ".")
        else:
            texto = texto.replace(",", "")
    elif "," in texto:
        texto = texto.replace(",", ".")
    try:
        valor = Decimal(texto)
    except InvalidOperation:
        return None
    if valor <= 0:
        return None
    return valor.quantize(Decimal("0.01"))


def parse_date(raw: str) -> Optional[date]:
    texto = raw.strip()
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%d-%m-%y", "%Y-%m-%d"):
        try:
            return datetime.strptime(texto, fmt).date()
        except ValueError:
            continue
    return None


def _statement_lines(text: str) -> list[ExtractedLine]:
    linhas: list[ExtractedLine] = []
    for bruto in text.splitlines():
        linha = " ".join(bruto.split())
        encontrado = STATEMENT_RE.match(linha)
        if not encontrado:
            continue
        bruto_valor = encontrado.group(3)
        if bruto_valor.strip().startswith("-"):
            continue
        valor = parse_amount(bruto_valor)
        if valor is None:
            continue
        descricao = " ".join(encontrado.group(2).split()).strip(" -")
        if not descricao or STATEMENT_SKIP_RE.search(descricao) or SKIP_RE.search(descricao):
            continue
        data = parse_date(encontrado.group(1))
        linhas.append(
            ExtractedLine(
                description=descricao,
                amount=valor,
                expense_date=data,
                needs_review=data is None or not descricao,
                raw=linha,
            )
        )
    return linhas


def extract_lines(text: str) -> list[ExtractedLine]:
    fatura = _statement_lines(text)
    if len(fatura) >= 2:
        return fatura
    return _generic_lines(text)


def _generic_lines(text: str) -> list[ExtractedLine]:
    linhas: list[ExtractedLine] = []
    data_do_comprovante: Optional[date] = None
    for bruto in text.splitlines():
        linha = " ".join(bruto.split())
        if not linha:
            continue
        data_encontrada = None
        match_data = DATE_RE.search(linha)
        if match_data:
            data_encontrada = parse_date(match_data.group(1))
            if data_encontrada and data_do_comprovante is None:
                data_do_comprovante = data_encontrada
        if SKIP_RE.search(linha):
            continue
        match_valor = None
        for candidato in AMOUNT_RE.finditer(linha):
            match_valor = candidato
        valor = parse_amount(match_valor.group(1)) if match_valor else None
        descricao = linha
        if match_data:
            inicio, fim = match_data.span(1)
            descricao = descricao[:inicio] + " " + descricao[fim:]
        if match_valor:
            inicio, fim = match_valor.span(0)
            descricao = descricao[:inicio] + " " + descricao[fim:]
        descricao = " ".join(descricao.split()).strip(" -:\t")
        if descricao.lower() in {"data", "date", "dt"}:
            continue
        if valor is None and not ITEM_RE.search(descricao):
            continue
        if valor is None and len(descricao) < 3:
            continue
        if valor is None and not descricao:
            continue
        if valor is not None and not descricao:
            descricao = ""
        precisa_revisao = valor is None or not descricao or (data_encontrada is None and data_do_comprovante is None)
        if valor is None and not ITEM_RE.search(linha):
            continue
        if valor is None and SKIP_RE.search(descricao):
            continue
        # Só guarda linha sem valor quando parece um item, para revisão.
        if valor is None and not ITEM_RE.search(descricao):
            continue
        linhas.append(
            ExtractedLine(
                description=descricao,
                amount=valor,
                expense_date=data_encontrada or data_do_comprovante,
                needs_review=precisa_revisao or valor is None or not descricao,
                raw=linha,
            )
        )
    # Segunda passagem: se o comprovante tinha data, linhas sem data própria usam essa data lida.
    if data_do_comprovante:
        for item in linhas:
            if item.expense_date is None:
                item.expense_date = data_do_comprovante
                item.needs_review = item.amount is None or not item.description
    if any(item.amount is not None for item in linhas):
        filtradas: list[ExtractedLine] = []
        viu_valor = False
        for item in linhas:
            if item.amount is None and not viu_valor and not re.search(r"\d", item.raw):
                continue
            if item.amount is not None:
                viu_valor = True
            filtradas.append(item)
        linhas = filtradas
    return linhas


def _ocr_image(path: Path) -> str:
    try:
        from PIL import Image
        import pytesseract
    except ImportError:
        return ""
    try:
        return pytesseract.image_to_string(Image.open(path), lang="por+eng") or ""
    except Exception:
        return ""


def _pdf_text(path: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:
        return ""
    try:
        reader = PdfReader(str(path))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    except Exception:
        return ""


def _pdf_ocr(path: Path) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        prefix = Path(tmp) / "pagina"
        try:
            subprocess.run(
                ["pdftoppm", "-png", "-r", "200", str(path), str(prefix)],
                check=True,
                capture_output=True,
            )
        except (FileNotFoundError, subprocess.CalledProcessError):
            return ""
        textos = []
        for imagem in sorted(Path(tmp).glob("pagina*.png")):
            textos.append(_ocr_image(imagem))
        return "\n".join(textos)


def read_receipt_text(path: Path, content_type: str = "", filename: str = "") -> str:
    nome = (filename or path.name).lower()
    tipo = (content_type or "").lower()
    if tipo == "application/pdf" or nome.endswith(".pdf") or path.suffix.lower() == ".pdf":
        texto = _pdf_text(path)
        if texto.strip():
            return texto
        return _pdf_ocr(path)
    if tipo.startswith("image/") or path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".gif"}:
        return _ocr_image(path)
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return ""


def extract_receipt(path: str, content_type: str = "", filename: str = "") -> ExtractionResult:
    arquivo = Path(path)
    if not arquivo.is_file():
        return ExtractionResult(text="", lines=[], note="Arquivo do comprovante não encontrado.", status="failed")
    texto = read_receipt_text(arquivo, content_type, filename)
    linhas = extract_lines(texto) if texto.strip() else []
    if linhas:
        return ExtractionResult(
            text=texto,
            lines=linhas,
            note=f"Leitura local. {len(linhas)} despesa(s) extraída(s) do comprovante.",
            status="found",
            method="local",
        )
    from app.accounting.gpt import try_gpt_extract

    gpt = try_gpt_extract(arquivo, texto, content_type, filename)
    if gpt is not None:
        return gpt
    if not texto.strip():
        nota = "Nenhuma despesa encontrada. O comprovante foi guardado, mas não havia texto legível."
    else:
        nota = "Nenhuma despesa encontrada no comprovante."
    if not _gpt_configured():
        nota += " A API GPT não foi chamada porque OPENAI_API_KEY não está configurada."
    return ExtractionResult(text=texto, lines=[], note=nota, status="none", method="none")


def _gpt_configured() -> bool:
    from app.config import get_settings

    return bool(get_settings().openai_api_key.strip())
