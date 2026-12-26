import { FormEvent, useEffect, useRef, useState } from "react";
import {
  Expense,
  ExpenseKind,
  Receipt,
  TelegramLink,
  apagarVinculo,
  classificarDespesa,
  criarVinculo,
  enviarDespesa,
  listarComprovantes,
  listarDespesas,
  listarVinculos,
  perfil,
  urlDoComprovante,
} from "./api";
import {
  AuthConfig,
  concluirLogin,
  entrarLocal,
  entrarNoKeycloak,
  garantirSessao,
  lerConfig,
  sair,
} from "./sessao";

const TIPOS: { id: ExpenseKind; label: string }[] = [
  { id: "personal", label: "Pessoal" },
  { id: "commercial", label: "Comercial na conta pessoal" },
  { id: "sitio", label: "Sítio" },
];

function limparRetorno() {
  const url = new URL(window.location.href);
  url.search = "";
  window.history.replaceState({}, "", url.toString());
}

export default function App() {
  const [config, setConfig] = useState<AuthConfig | null>(null);
  const [pronto, setPronto] = useState(false);
  const [logado, setLogado] = useState(false);
  const [erro, setErro] = useState("");
  const [nome, setNome] = useState("");
  const [nomeLocal, setNomeLocal] = useState("Adriano");

  useEffect(() => {
    (async () => {
      try {
        const cfg = await lerConfig();
        setConfig(cfg);
        const params = new URLSearchParams(window.location.search);
        const code = params.get("code");
        const state = params.get("state");
        if (params.get("error")) {
          limparRetorno();
          setErro("O Keycloak não autorizou o acesso.");
        } else if (code) {
          await concluirLogin(code, state);
          limparRetorno();
        }
        const ok = await garantirSessao();
        setLogado(ok);
        if (ok) {
          const dados = await perfil();
          setNome(dados.display_name);
        }
      } catch (err) {
        setErro(err instanceof Error ? err.message : "Falha ao abrir o sistema");
      } finally {
        setPronto(true);
      }
    })();
  }, []);

  if (!pronto) return <main className="pagina"><p>Abrindo o PatrimoniumBR…</p></main>;
  if (!logado) {
    return (
      <main className="pagina acesso">
        <section className="cartao">
          <h1>PatrimoniumBR</h1>
          <p>Registro pessoal de despesas. Entre para ligar o Telegram e enviar comprovantes.</p>
          {config?.auth_mode === "local" ? (
            <form
              onSubmit={async (evento) => {
                evento.preventDefault();
                setErro("");
                try {
                  await entrarLocal(nomeLocal);
                  window.location.reload();
                } catch (err) {
                  setErro(err instanceof Error ? err.message : "Não foi possível entrar");
                }
              }}
            >
              <label>
                Nome do perfil
                <input value={nomeLocal} onChange={(e) => setNomeLocal(e.target.value)} required />
              </label>
              <button type="submit">Entrar no modo local</button>
              <p className="nota">
                O Keycloak entra quando AUTH_MODE=keycloak e as variáveis KEYCLOAK_* estiverem preenchidas.
              </p>
            </form>
          ) : (
            <button
              type="button"
              onClick={async () => {
                setErro("");
                try {
                  if (config) await entrarNoKeycloak(config);
                } catch (err) {
                  setErro(err instanceof Error ? err.message : "Não foi possível abrir o login");
                }
              }}
            >
              Entrar com Keycloak
            </button>
          )}
          {erro ? <p className="erro">{erro}</p> : null}
        </section>
      </main>
    );
  }

  return <Painel nome={nome} onSair={async () => { await sair(); window.location.reload(); }} />;
}

function Painel({ nome, onSair }: { nome: string; onSair: () => void }) {
  const [vinculos, setVinculos] = useState<TelegramLink[]>([]);
  const [grupos, setGrupos] = useState<Record<ExpenseKind, Expense[]>>({
    personal: [],
    commercial: [],
    sitio: [],
  });
  const [comprovantes, setComprovantes] = useState<Receipt[]>([]);
  const [aba, setAba] = useState<ExpenseKind>("personal");
  const [erro, setErro] = useState("");
  const [aviso, setAviso] = useState("");
  const revisao = useRef<HTMLElement | null>(null);
  const [rolarRevisao, setRolarRevisao] = useState(false);

  async function recarregar() {
    const [links, despesas, recibos] = await Promise.all([listarVinculos(), listarDespesas(), listarComprovantes()]);
    setVinculos(links);
    setGrupos(despesas.groups);
    setComprovantes(recibos.items);
  }

  useEffect(() => {
    recarregar().catch((err) => setErro(err instanceof Error ? err.message : "Falha ao carregar"));
  }, []);

  useEffect(() => {
    if (!rolarRevisao) return;
    const quadro = window.requestAnimationFrame(() => {
      revisao.current?.scrollIntoView({ behavior: "smooth", block: "start" });
      setRolarRevisao(false);
    });
    return () => window.cancelAnimationFrame(quadro);
  }, [rolarRevisao, comprovantes]);

  return (
    <main className="pagina">
      <header className="topo">
        <div>
          <h1>PatrimoniumBR</h1>
          <p>Olá, {nome || "perfil"}.</p>
        </div>
        <button type="button" className="secundario" onClick={onSair}>Sair</button>
      </header>
      {aviso ? <p className="ok">{aviso}</p> : null}
      {erro ? <p className="erro">{erro}</p> : null}

      <section className="cartao">
        <h2>Contas Telegram</h2>
        <p>Um perfil pode ter várias contas. Cada vínculo define o tipo padrão da despesa.</p>
        <VinculoForm
          onSalvar={async (payload) => {
            setErro("");
            await criarVinculo(payload);
            await recarregar();
            setAviso("Conta Telegram ligada ao perfil.");
          }}
        />
        <ul className="lista">
          {vinculos.map((link) => (
            <li key={link.id}>
              <strong>{link.telegram_user_id}</strong>
              {link.telegram_username ? ` @${link.telegram_username}` : ""}
              {link.phone ? ` · ${link.phone}` : ""}
              {" · "}
              {TIPOS.find((tipo) => tipo.id === link.expense_kind)?.label}
              <button type="button" className="secundario" onClick={async () => { await apagarVinculo(link.id); await recarregar(); }}>
                Remover
              </button>
            </li>
          ))}
        </ul>
      </section>

      <section className="cartao">
        <h2>Nova despesa</h2>
        <DespesaForm
          vinculos={vinculos}
          onEnviar={async (form) => {
            setErro("");
            const resultado = await enviarDespesa(form);
            await recarregar();
            setAviso(resultado.message || "Despesa registrada.");
            setRolarRevisao(true);
          }}
        />
      </section>

      <section className="cartao" ref={revisao}>
        <h2>Comprovantes para revisar</h2>
        {aviso ? <p className="ok">{aviso}</p> : null}
        <p>Cada PDF ou foto é lido. Um comprovante pode gerar várias despesas, todas ligadas ao mesmo arquivo.</p>
        <ul className="lista">
          {comprovantes.map((recibo) => (
            <li key={recibo.id}>
              <div>
                <strong>{recibo.original_filename || `Comprovante ${recibo.id}`}</strong>
                <div className="nota">
                  {recibo.extraction_note}
                  {recibo.extraction_method ? ` · caminho ${recibo.extraction_method}` : ""}
                </div>
                {recibo.expenses.length === 0 ? (
                  recibo.extraction_note.includes("Nenhuma despesa encontrada") ? null : (
                    <div className="nota">Nenhuma despesa encontrada.</div>
                  )
                ) : (
                  <ul className="sublista">
                    {recibo.expenses.map((item) => (
                      <li key={item.id}>
                        {item.description || "Sem descrição"}
                        {item.amount ? ` · R$ ${item.amount}` : " · valor não lido"}
                        {item.expense_date ? ` · ${item.expense_date}` : " · data não lida"}
                        {item.classified ? ` · ${item.category || "classificada"} · ${item.expense_kind}` : " · sem classificação"}
                        {item.needs_review ? " · revisar" : ""}
                        {!item.classified ? (
                          <ClassificarLinha
                            despesa={item}
                            onSalvar={async (payload) => {
                              setErro("");
                              await classificarDespesa(item.id, payload);
                              await recarregar();
                              setAviso("Classificação guardada. As próximas despesas deste estabelecimento usam o mesmo tipo e a mesma categoria.");
                            }}
                          />
                        ) : null}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
              <a href={urlDoComprovante(recibo.id)} target="_blank" rel="noreferrer">Abrir comprovante</a>
            </li>
          ))}
        </ul>
      </section>

      <section className="cartao">
        <h2>Despesas por tipo</h2>
        <div className="abas">
          {TIPOS.map((tipo) => (
            <button
              key={tipo.id}
              type="button"
              className={aba === tipo.id ? "ativa" : "secundario"}
              onClick={() => setAba(tipo.id)}
            >
              {tipo.label} ({grupos[tipo.id].length})
            </button>
          ))}
        </div>
        <ul className="lista">
          {grupos[aba].map((item) => (
            <li key={item.id}>
              <strong>{item.description || item.original_filename || "Sem descrição"}</strong>
              {item.amount ? ` · R$ ${item.amount}` : " · valor não lido"}
              {item.expense_date ? ` · ${item.expense_date}` : ""}
              {item.classified ? ` · ${item.category}` : " · sem classificação"}
              {item.needs_review ? " · revisar" : ""}
              <div className="nota">
                {item.source}
                {item.telegram_user_id ? ` · Telegram ${item.telegram_user_id}` : ""}
                {item.telegram_phone ? ` · ${item.telegram_phone}` : ""}
                {item.original_filename ? ` · ${item.original_filename}` : ""}
                {item.receipt_id ? ` · comprovante ${item.receipt_id}` : ""}
              </div>
            </li>
          ))}
        </ul>
      </section>
    </main>
  );
}

function ClassificarLinha({
  despesa,
  onSalvar,
}: {
  despesa: Expense;
  onSalvar: (payload: { expense_kind: ExpenseKind; category: string }) => Promise<void>;
}) {
  const [categoria, setCategoria] = useState("");
  const [tipo, setTipo] = useState<ExpenseKind>(despesa.expense_kind);
  return (
    <form
      className="classificar"
      onSubmit={async (evento) => {
        evento.preventDefault();
        if (!categoria.trim()) return;
        await onSalvar({ expense_kind: tipo, category: categoria.trim() });
      }}
    >
      <input value={categoria} onChange={(e) => setCategoria(e.target.value)} placeholder="Categoria" required />
      <select value={tipo} onChange={(e) => setTipo(e.target.value as ExpenseKind)}>
        {TIPOS.map((item) => (
          <option key={item.id} value={item.id}>{item.label}</option>
        ))}
      </select>
      <button type="submit">Classificar</button>
    </form>
  );
}

function VinculoForm({
  onSalvar,
}: {
  onSalvar: (payload: Omit<TelegramLink, "id">) => Promise<void>;
}) {
  const [telegramUserId, setTelegramUserId] = useState("");
  const [username, setUsername] = useState("");
  const [phone, setPhone] = useState("");
  const [kind, setKind] = useState<ExpenseKind>("personal");

  async function enviar(evento: FormEvent) {
    evento.preventDefault();
    await onSalvar({
      telegram_user_id: telegramUserId,
      telegram_username: username,
      phone,
      expense_kind: kind,
    });
    setTelegramUserId("");
    setUsername("");
    setPhone("");
  }

  return (
    <form className="grade" onSubmit={enviar}>
      <label>ID do Telegram<input value={telegramUserId} onChange={(e) => setTelegramUserId(e.target.value)} required /></label>
      <label>Usuário<input value={username} onChange={(e) => setUsername(e.target.value)} /></label>
      <label>Telefone<input value={phone} onChange={(e) => setPhone(e.target.value)} /></label>
      <label>
        Tipo padrão
        <select value={kind} onChange={(e) => setKind(e.target.value as ExpenseKind)}>
          {TIPOS.map((tipo) => <option key={tipo.id} value={tipo.id}>{tipo.label}</option>)}
        </select>
      </label>
      <button type="submit">Ligar conta</button>
    </form>
  );
}

function DespesaForm({
  vinculos,
  onEnviar,
}: {
  vinculos: TelegramLink[];
  onEnviar: (form: FormData) => Promise<void>;
}) {
  const [conta, setConta] = useState("");
  const [tipo, setTipo] = useState<ExpenseKind | "">("");

  async function enviar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    const formulario = evento.currentTarget;
    const form = new FormData(formulario);
    if (!tipo) form.set("expense_kind", "");
    await onEnviar(form);
    formulario.reset();
    setConta("");
    setTipo("");
  }

  return (
    <form className="grade" onSubmit={enviar}>
      <label>Descrição ou mensagem<textarea name="message" rows={3} /></label>
      <label>Valor<input name="amount" placeholder="0,00" /></label>
      <label>
        Conta Telegram de origem
        <select
          name="telegram_user_id"
          value={conta}
          onChange={(evento) => {
            const escolhida = evento.target.value;
            setConta(escolhida);
            const vinculo = vinculos.find((link) => link.telegram_user_id === escolhida);
            setTipo(vinculo ? vinculo.expense_kind : "");
          }}
        >
          <option value="">Envio pela tela</option>
          {vinculos.map((link) => (
            <option key={link.id} value={link.telegram_user_id}>
              {link.telegram_user_id} · {link.expense_kind}
            </option>
          ))}
        </select>
      </label>
      <label>
        Tipo
        <select
          name="expense_kind"
          value={tipo || "personal"}
          onChange={(evento) => setTipo(evento.target.value as ExpenseKind)}
        >
          {TIPOS.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
        </select>
      </label>
      <label>PDF ou foto<input name="file" type="file" accept=".pdf,image/*" /></label>
      <button type="submit">Registrar despesa</button>
    </form>
  );
}
