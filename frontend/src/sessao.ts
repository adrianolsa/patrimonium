export type AuthConfig = {
  auth_mode: string;
  keycloak_ready: boolean;
  keycloak_server_url: string;
  keycloak_realm: string;
  keycloak_client_id: string;
  telegram_ready: boolean;
  telegram_bot_username: string;
};

const CHAVE_OAUTH = "patrimonium.oauth";

type OauthPendente = { state: string; verifier: string };

function base64url(bytes: Uint8Array): string {
  let texto = "";
  for (const byte of bytes) texto += String.fromCharCode(byte);
  return btoa(texto).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
}

function aleatorio(): string {
  const bytes = new Uint8Array(32);
  crypto.getRandomValues(bytes);
  return base64url(bytes);
}

async function desafio(verifier: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier));
  return base64url(new Uint8Array(digest));
}

export function uriRetorno(): string {
  const url = new URL(window.location.href);
  url.search = "";
  url.hash = "";
  return url.toString();
}

export async function lerConfig(): Promise<AuthConfig> {
  const response = await fetch("/api/v1/auth/config", { credentials: "include" });
  if (!response.ok) throw new Error("Não foi possível ler a configuração de login.");
  return response.json();
}

export async function garantirSessao(): Promise<boolean> {
  const response = await fetch("/api/v1/auth/session", { credentials: "include" });
  return response.ok;
}

export async function entrarLocal(nome: string): Promise<void> {
  const response = await fetch("/api/v1/auth/local", {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ nome }),
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : "Não foi possível entrar.");
  }
}

export async function entrarNoKeycloak(config: AuthConfig): Promise<void> {
  if (!config.keycloak_server_url || !config.keycloak_realm || !config.keycloak_client_id) {
    throw new Error("Keycloak ainda não está configurado. Use o login local ou preencha as variáveis.");
  }
  const state = aleatorio();
  const verifier = aleatorio();
  sessionStorage.setItem(CHAVE_OAUTH, JSON.stringify({ state, verifier } satisfies OauthPendente));
  const url = new URL(`${config.keycloak_server_url.replace(/\/$/, "")}/realms/${config.keycloak_realm}/protocol/openid-connect/auth`);
  url.searchParams.set("client_id", config.keycloak_client_id);
  url.searchParams.set("redirect_uri", uriRetorno());
  url.searchParams.set("response_type", "code");
  url.searchParams.set("scope", "openid profile email offline_access");
  url.searchParams.set("state", state);
  url.searchParams.set("code_challenge", await desafio(verifier));
  url.searchParams.set("code_challenge_method", "S256");
  window.location.assign(url.toString());
}

export async function concluirLogin(code: string, state: string | null): Promise<void> {
  const bruto = sessionStorage.getItem(CHAVE_OAUTH);
  sessionStorage.removeItem(CHAVE_OAUTH);
  const pendente = bruto ? (JSON.parse(bruto) as OauthPendente) : null;
  if (!pendente?.verifier || !state || pendente.state !== state) {
    throw new Error("O retorno do login não confere. Entre de novo.");
  }
  const response = await fetch("/api/v1/auth/token", {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      code,
      redirect_uri: uriRetorno(),
      code_verifier: pendente.verifier,
    }),
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : "Não foi possível concluir o login");
  }
}

export async function sair(): Promise<void> {
  await fetch("/api/v1/auth/logout", { method: "POST", credentials: "include" });
}
