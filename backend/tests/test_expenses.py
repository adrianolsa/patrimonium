from fastapi.testclient import TestClient

from app.db import Base, engine, ensure_schema
from app.main import app


def setup_module():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    ensure_schema()


def login(client: TestClient, nome: str = "Adriano"):
    resposta = client.post("/api/v1/auth/local", json={"nome": nome})
    assert resposta.status_code == 200
    return resposta


def test_unlinked_telegram_does_not_create_expense():
    with TestClient(app) as client:
        resposta = client.post(
            "/api/v1/telegram/incoming",
            json={"telegram_user_id": "999", "text": "almoço 30"},
        )
        assert resposta.status_code == 403
        login(client)
        lista = client.get("/api/v1/expenses")
        assert lista.status_code == 200
        grupos = lista.json()["groups"]
        assert grupos["personal"] == []
        assert grupos["commercial"] == []
        assert grupos["sitio"] == []


def test_profile_can_link_two_telegram_accounts_and_keep_origin():
    with TestClient(app) as client:
        login(client)
        pessoal = client.post(
            "/api/v1/telegram-links",
            json={
                "telegram_user_id": "111",
                "telegram_username": "adriano_pessoal",
                "phone": "+5511999990001",
                "expense_kind": "personal",
            },
        )
        comercial = client.post(
            "/api/v1/telegram-links",
            json={
                "telegram_user_id": "222",
                "telegram_username": "adriano_comercial",
                "phone": "+5511999990002",
                "expense_kind": "commercial",
            },
        )
        sitio = client.post(
            "/api/v1/telegram-links",
            json={
                "telegram_user_id": "333",
                "phone": "+5511999990003",
                "expense_kind": "sitio",
            },
        )
        assert pessoal.status_code == 200
        assert comercial.status_code == 200
        assert sitio.status_code == 200

        entrada = client.post(
            "/api/v1/telegram/incoming",
            json={
                "telegram_user_id": "222",
                "telegram_username": "adriano_comercial",
                "phone": "+5511999990002",
                "text": "nota do mercado",
            },
        )
        assert entrada.status_code == 200
        corpo = entrada.json()
        assert corpo["expense_kind"] == "commercial"
        assert corpo["telegram_user_id"] == "222"
        assert corpo["telegram_phone"] == "+5511999990002"

        lista = client.get("/api/v1/expenses?kind=commercial")
        assert lista.status_code == 200
        itens = lista.json()["items"]
        assert len(itens) == 1
        assert itens[0]["description"] == "nota do mercado"


def test_linked_account_sets_default_kind_when_form_omits_type():
    with TestClient(app) as client:
        login(client, "Lia")
        client.post(
            "/api/v1/telegram-links",
            json={"telegram_user_id": "444", "phone": "+5511988880004", "expense_kind": "sitio"},
        )
        resposta = client.post(
            "/api/v1/expenses",
            data={"message": "ração", "telegram_user_id": "444"},
        )
        assert resposta.status_code == 200
        corpo = resposta.json()
        assert corpo["expense_kind"] == "sitio"
        assert corpo["telegram_user_id"] == "444"
        assert corpo["telegram_phone"] == "+5511988880004"


def test_upload_pdf_and_list_by_kind():
    with TestClient(app) as client:
        login(client, "Marina")
        resposta = client.post(
            "/api/v1/expenses",
            data={"message": "conta de luz", "expense_kind": "personal", "amount": "120.50"},
            files={"file": ("conta.pdf", b"%PDF-1.4 teste", "application/pdf")},
        )
        assert resposta.status_code == 200
        corpo = resposta.json()
        assert corpo["receipt"]["expense_kind"] == "personal"
        assert corpo["receipt"]["original_filename"] == "conta.pdf"
        assert corpo["receipt"]["extraction_status"] in {"none", "failed"}
        assert "Nenhuma despesa encontrada" in corpo["message"]
        lista = client.get("/api/v1/expenses?kind=personal")
        assert lista.json()["items"] == []
