# PatrimoniumBR

Registro pessoal de despesas. Um único aplicativo sobe a tela React, a API Python, o Telegram, o chatbot e a parte contábil, junto com o Postgres.

A pessoa envia PDF, foto ou mensagem. Cada despesa fica em um destes tipos:

- `personal`: despesa pessoal
- `commercial`: despesa comercial que se mistura na conta pessoal
- `sitio`: despesa comercial do sítio

## Organização

O repositório é um só:

- `frontend/`: tela React
- `backend/app/auth/`: login Keycloak
- `backend/app/telegram/`: bot, webhook, Mini App e vínculos
- `backend/app/chatbot/`: leitura da mensagem e decisão do que registrar
- `backend/app/accounting/`: perfil, despesas e arquivos

Não há serviços separados para subir à mão. Um processo Python serve a API e a tela. O Telegram, quando há token, faz polling dentro desse mesmo processo.

## Identidade

O login da tela e do Telegram segue o Keycloak, no mesmo padrão usado no sítio: código de autorização com PKCE na web, cookie de sessão, e no Telegram a identificação da conta (`telegram_user_id`) mais o login Keycloak.

Regras deste produto:

- Um perfil pode ligar mais de uma conta Telegram. Exemplo: uma conta para despesas pessoais e outra para despesas comerciais.
- Cada vínculo guarda `expense_kind` (`personal`, `commercial` ou `sitio`). A conta ligada define o tipo padrão da despesa. O tipo também fica gravado na despesa.
- A despesa guarda o usuário e o telefone do Telegram de origem.
- Despesa de conta Telegram sem vínculo **não entra** no registro de ninguém.

Segredos ficam só em variáveis de ambiente. Não copie tokens nem senhas de outros repositórios.

## Rodar localmente

Um comando sobe o conjunto:

```bash
cp .env.example .env
./start.sh
```

`./start.sh` usa Docker Compose quando ele existe. Sem Docker, o script prepara o Postgres local, gera a tela e sobe um único processo em http://localhost:8000.

Com Docker, o mesmo efeito é:

```bash
docker compose up --build
```

- Aplicativo: http://localhost:8000
- Saúde: http://localhost:8000/health
- Postgres: localhost:5432

O exemplo sobe em `AUTH_MODE=local`, para usar a tela sem Keycloak. Quando o Keycloak estiver disponível:

```env
AUTH_MODE=keycloak
KEYCLOAK_SERVER_URL=https://seu-keycloak/auth
KEYCLOAK_REALM=seu-realm
KEYCLOAK_CLIENT_ID=seu-client
KEYCLOAK_CLIENT_SECRET=
```

O client da tela precisa aceitar PKCE e o retorno `http://localhost:8000/`. O client do Telegram precisa aceitar o retorno `http://localhost:8000/telegram/auth/callback`.

Para o bot, no mesmo `.env`:

```env
TELEGRAM_BOT_TOKEN=
TELEGRAM_BOT_USERNAME=
TELEGRAM_POLLING=true
```

Sem token, o chatbot continua recebendo `POST /api/v1/telegram/incoming` e `POST /telegram/webhook`. Conta não vinculada recebe 403.

## Uso

1. Abra http://localhost:8000
2. Entre com o nome do perfil no modo local, ou com Keycloak.
3. Ligue uma ou mais contas Telegram ao perfil e escolha o tipo padrão.
4. Envie um PDF, uma foto ou uma mensagem.
5. Veja as despesas nas abas Pessoal, Comercial e Sítio.

A página `/telegram/app` é o login do Mini App: usuário e senha do Keycloak; dentro do Telegram, a conta fica ligada ao perfil.

## Testes da API

Com o Postgres no ar:

```bash
cd backend
pytest
```

## O que ainda depende de credencial

- URL, realm e client do Keycloak de produção
- Token do bot Telegram

Enquanto isso, o modo local e os placeholders de `.env.example` bastam para subir o registro.
