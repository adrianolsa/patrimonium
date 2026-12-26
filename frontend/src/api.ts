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
  receipt_id: number | null;
  expense_kind: ExpenseKind;
  source: string;
  description: string;
  amount: string | null;
  expense_date: string | null;
  needs_review: boolean;
  category: string;
  merchant: string;
  classified: boolean;
  telegram_user_id: string;
  telegram_username: string;
  telegram_phone: string;
  original_filename: string;
  content_type: string;
  created_at: string;
};

export type Receipt = {
  id: number;
  expense_kind: ExpenseKind;
  source: string;
  original_filename: string;
  content_type: string;
  extraction_status: string;
  extraction_method: string;
  extraction_note: string;
  telegram_user_id: string;
  telegram_phone: string;
  created_at: string | null;
  expenses: Expense[];
};

export type UploadResult = {
  message?: string;
  receipt?: Receipt;
  expenses?: Expense[];
  description?: string;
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

export function listarComprovantes(): Promise<{ items: Receipt[] }> {
  return pedir("/api/v1/receipts");
}

export async function enviarDespesa(form: FormData): Promise<UploadResult> {
  return pedir("/api/v1/expenses", { method: "POST", body: form });
}

export function perfil(): Promise<{ display_name: string; email: string }> {
  return pedir("/api/v1/profile");
}

export function urlDoComprovante(receiptId: number): string {
  return `/api/v1/receipts/${receiptId}/file`;
}

export function classificarDespesa(
  id: number,
  payload: { expense_kind: ExpenseKind; category: string },
): Promise<Expense> {
  return pedir(`/api/v1/expenses/${id}/classify`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}
