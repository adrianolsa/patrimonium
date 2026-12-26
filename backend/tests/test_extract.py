from pathlib import Path

from fastapi.testclient import TestClient

from app.accounting.extract import extract_lines, extract_receipt
from app.db import Base, engine, ensure_schema
from app.main import app
from tests.sample_receipts import PDF_LINES, PHOTO_LINES, write_receipt_photo, write_text_pdf


def setup_module():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    ensure_schema()


def login(client: TestClient, nome: str = "Extrator"):
    resposta = client.post("/api/v1/auth/local", json={"nome": nome})
    assert resposta.status_code == 200


def test_extract_lines_keeps_amount_empty_when_unreadable():
    linhas = extract_lines("Data 24/12/2026\nDetergente 4,20\nSabao em po\nTOTAL 4,20")
    assert len(linhas) == 2
    sabao = next(item for item in linhas if "Sabao" in item.description)
    detergente = next(item for item in linhas if "Detergente" in item.description)
    assert sabao.amount is None
    assert sabao.needs_review is True
    assert str(detergente.amount) == "4.20"
    assert detergente.expense_date.isoformat() == "2026-12-24"


def test_pdf_and_photo_with_several_expenses(tmp_path: Path):
    pdf = tmp_path / "mercado.pdf"
    foto = tmp_path / "padaria.png"
    write_text_pdf(pdf, PDF_LINES)
    write_receipt_photo(foto, PHOTO_LINES)

    pdf_result = extract_receipt(str(pdf), "application/pdf", "mercado.pdf")
    foto_result = extract_receipt(str(foto), "image/png", "padaria.png")

    pdf_descricoes = [item.description.lower() for item in pdf_result.lines]
    foto_descricoes = [item.description.lower() for item in foto_result.lines]
    assert pdf_result.status == "found"
    assert any("arroz" in item for item in pdf_descricoes)
    assert any("feijao" in item for item in pdf_descricoes)
    assert any("leite" in item for item in pdf_descricoes)
    assert all(item.amount is not None for item in pdf_result.lines if "arroz" in item.description.lower() or "feijao" in item.description.lower() or "leite" in item.description.lower())
    assert all(item.amount is not None for item in foto_result.lines if any(nome in item.description.lower() for nome in ("pao", "cafe", "suco")))

    assert foto_result.status == "found"
    assert any("pao" in item or "frances" in item for item in foto_descricoes)
    assert any("cafe" in item for item in foto_descricoes)
    assert any("suco" in item for item in foto_descricoes)

    with TestClient(app) as client:
        login(client)
        with pdf.open("rb") as arquivo:
            pdf_upload = client.post(
                "/api/v1/expenses",
                data={"expense_kind": "personal"},
                files={"file": ("mercado.pdf", arquivo, "application/pdf")},
            )
        with foto.open("rb") as arquivo:
            foto_upload = client.post(
                "/api/v1/expenses",
                data={"expense_kind": "commercial"},
                files={"file": ("padaria.png", arquivo, "image/png")},
            )
        assert pdf_upload.status_code == 200
        assert foto_upload.status_code == 200
        pdf_body = pdf_upload.json()
        foto_body = foto_upload.json()
        assert len(pdf_body["expenses"]) >= 3
        assert len(foto_body["expenses"]) >= 3
        assert all(item["receipt_id"] == pdf_body["receipt"]["id"] for item in pdf_body["expenses"])
        assert all(item["expense_kind"] == "commercial" for item in foto_body["expenses"])
        recibos = client.get("/api/v1/receipts")
        assert recibos.status_code == 200
        assert len(recibos.json()["items"]) >= 2


def test_telegram_receipt_keeps_origin_and_kind(tmp_path: Path):
    pdf = tmp_path / "telegram-mercado.pdf"
    write_text_pdf(pdf, PDF_LINES)
    with TestClient(app) as client:
        login(client, "TelegramOrigem")
        client.post(
            "/api/v1/telegram-links",
            json={
                "telegram_user_id": "555",
                "telegram_username": "adriano_comercial",
                "phone": "+5511999990555",
                "expense_kind": "commercial",
            },
        )
        from app.chatbot.service import tratar_entrada
        from app.db import SessionLocal

        db = SessionLocal()
        try:
            resultado = tratar_entrada(
                db,
                telegram_user_id="555",
                telegram_username="adriano_comercial",
                phone="+5511999990555",
                text="",
                stored_path=str(pdf),
                original_filename="telegram-mercado.pdf",
                content_type="application/pdf",
                source="pdf",
            )
        finally:
            db.close()
        assert resultado["ok"] is True
        assert len(resultado["expenses"]) >= 3
        assert all(item["expense_kind"] == "commercial" for item in resultado["expenses"])
        assert all(item["telegram_user_id"] == "555" for item in resultado["expenses"])
        assert all(item["telegram_phone"] == "+5511999990555" for item in resultado["expenses"])
        assert all(item["receipt_id"] == resultado["receipt"]["id"] for item in resultado["expenses"])


FATURA = """
Data Descrição R$ US$
12/05/26 NOVO SORRISO ODONTO - Parcela 8/12 416,66 0,00
01/12/26 Pagamentos Validos Normais -5.531,21
05/12/26 PANIFICADORA TRIGO MEL 40,00 0,00
05/12/26 Estorno de Pagamento Ciclo Corrente 5.531,21
11/12/26 OPENAI *CHATGPT SUBSCR 121,56 20,00
11/12/26 IOF Transacoes Exterior R$ 5,84
Subtotal 4.148,44
"""


def test_statement_keeps_charges_and_skips_payments():
    linhas = extract_lines(FATURA)
    descricoes = [item.description for item in linhas]
    assert descricoes == [
        "NOVO SORRISO ODONTO - Parcela 8/12",
        "PANIFICADORA TRIGO MEL",
        "OPENAI *CHATGPT SUBSCR",
        "IOF Transacoes Exterior",
    ]
    assert [str(item.amount) for item in linhas] == ["416.66", "40.00", "121.56", "5.84"]
    assert linhas[2].expense_date.isoformat() == "2026-12-11"


def test_local_extraction_does_not_call_gpt(monkeypatch, tmp_path: Path):
    pdf = tmp_path / "mercado.pdf"
    write_text_pdf(pdf, PDF_LINES)

    def falhar(*_args, **_kwargs):
        raise AssertionError("GPT não deve ser chamado quando a leitura local acha as linhas")

    monkeypatch.setattr("app.accounting.gpt.try_gpt_extract", falhar)
    resultado = extract_receipt(str(pdf), "application/pdf", "mercado.pdf")
    assert resultado.method == "local"
    assert resultado.status == "found"


def test_classification_learns_from_database(tmp_path: Path):
    pdf = tmp_path / "fatura.pdf"
    write_text_pdf(
        pdf,
        [
            "12/05/26 PANIFICADORA TRIGO MEL 40,00 0,00",
            "06/12/26 PANIFICADORA TRIGO MEL 38,45 0,00",
            "08/12/26 POSTO IPANEMA TER 60,00 0,00",
        ],
    )
    with TestClient(app) as client:
        login(client, "Classificador")
        primeira = client.post(
            "/api/v1/expenses",
            data={"message": "PANIFICADORA TRIGO MEL", "expense_kind": "personal", "amount": "10.00"},
        )
        assert primeira.status_code == 200
        despesa_id = primeira.json()["id"]
        classificada = client.post(
            f"/api/v1/expenses/{despesa_id}/classify",
            json={"expense_kind": "personal", "category": "alimentação"},
        )
        assert classificada.status_code == 200
        with pdf.open("rb") as arquivo:
            upload = client.post(
                "/api/v1/expenses",
                data={"expense_kind": "commercial"},
                files={"file": ("fatura.pdf", arquivo, "application/pdf")},
            )
        assert upload.status_code == 200
        corpo = upload.json()
        assert corpo["receipt"]["extraction_method"] == "local"
        padaria = [item for item in corpo["expenses"] if "PANIFICADORA" in item["description"]]
        posto = [item for item in corpo["expenses"] if "POSTO" in item["description"]]
        assert len(padaria) == 2
        assert all(item["classified"] is True for item in padaria)
        assert all(item["category"] == "alimentação" for item in padaria)
        assert all(item["expense_kind"] == "personal" for item in padaria)
        assert len(posto) == 1
        assert posto[0]["classified"] is False
        assert posto[0]["category"] == ""
        assert posto[0]["needs_review"] is True
