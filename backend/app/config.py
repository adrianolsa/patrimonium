from functools import lru_cache
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    app_name: str = "PatrimoniumBR"
    auth_mode: str = "local"
    secret_key: str = "troque-esta-chave-local"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    database_url: str = "postgresql+psycopg://patrimonium:patrimonium_local@localhost:5432/patrimonium"
    upload_dir: str = "./data/uploads"

    keycloak_server_url: str = ""
    keycloak_realm: str = "patrimonium"
    keycloak_client_id: str = "patrimonium-web"
    keycloak_client_secret: str = ""
    keycloak_issuer: str = ""
    keycloak_redirect_uri: str = "http://localhost:5173/"
    keycloak_web_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    keycloak_scope: str = "openid profile email offline_access"

    telegram_bot_token: str = ""
    telegram_bot_username: str = ""
    telegram_polling: bool = False

    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    openai_base_url: str = "https://api.openai.com/v1"

    @property
    def cors_origin_list(self) -> List[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def web_origin_list(self) -> List[str]:
        return [item.strip().rstrip("/") for item in self.keycloak_web_origins.split(",") if item.strip()]

    @property
    def issuer(self) -> str:
        if self.keycloak_issuer:
            return self.keycloak_issuer.rstrip("/")
        if not self.keycloak_server_url:
            return ""
        return f"{self.keycloak_server_url.rstrip('/')}/realms/{self.keycloak_realm}"

    @property
    def keycloak_ready(self) -> bool:
        return bool(self.keycloak_server_url and self.keycloak_realm and self.keycloak_client_id)

    @property
    def telegram_ready(self) -> bool:
        token = self.telegram_bot_token.strip()
        return bool(token) and token not in {"your_telegram_bot_token_here", "changeme"}


@lru_cache
def get_settings() -> Settings:
    return Settings()
