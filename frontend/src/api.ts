export type ExpenseKind = "personal" | "commercial" | "sitio";

export type TelegramLink = {
  id: number;
  telegram_user_id: string;
  telegram_username: string;
  phone: string;
  expense_kind: ExpenseKind;
};

export type Expense = {
  id: number;
  expense_kind: ExpenseKind;
  source: string;
  description: string;
  amount: string | null;
  telegram_user_id: string;
  telegram_username: string;
  telegram_phone: string;
  original_filename: string;
  content_type: string;
  created_at: string;
};

async function pedir(caminho: string, init?: RequestInit) {
  const response = await fetch(caminho, { credentials: "include", ...init });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(typeof body.detail === "string" ? body.detail : "Pedido recusado");
  }
  return body;
}

export function listarVinculos(): Promise<TelegramLink[]> {
  return pedir("/api/v1/telegram-links");
}

export function criarVinculo(payload: Omit<TelegramLink, "id">): Promise<TelegramLink> {
  return pedir("/api/v1/telegram-links", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function apagarVinculo(id: number): Promise<{ ok: boolean }> {
  return pedir(`/api/v1/telegram-links/${id}`, { method: "DELETE" });
}

export function listarDespesas(): Promise<{ groups: Record<ExpenseKind, Expense[]> }> {
  return pedir("/api/v1/expenses");
}

export async function enviarDespesa(form: FormData): Promise<Expense> {
  return pedir("/api/v1/expenses", { method: "POST", body: form });
}

export function perfil(): Promise<{ display_name: string; email: string }> {
  return pedir("/api/v1/profile");
}
