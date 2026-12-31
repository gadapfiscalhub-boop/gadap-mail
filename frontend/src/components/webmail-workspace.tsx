"use client";

import Link from "next/link";
import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import {
  Archive,
  ArrowLeft,
  Download,
  Inbox,
  Mail,
  Paperclip,
  RefreshCw,
  Search,
  Send,
  ShieldCheck,
  Trash2,
  X,
} from "lucide-react";

import {
  ApiClientError,
  apiRequest,
  type MailFolder,
  type MailThreadDetail,
  type MailThreadSummary,
  type Mailbox,
  type SendEmailResult,
} from "@/lib/api-client";
import { cn, formatDateTimePtBR } from "@/lib/utils";
import { StatusBadge } from "./status-badge";

const FOLDERS: Array<{ id: MailFolder; label: string; icon: typeof Inbox }> = [
  { id: "inbox", label: "Entrada", icon: Inbox },
  { id: "sent", label: "Enviados", icon: Send },
  { id: "archive", label: "Arquivados", icon: Archive },
  { id: "trash", label: "Lixeira", icon: Trash2 },
];

export function WebmailWorkspace() {
  const [mailboxes, setMailboxes] = useState<Mailbox[]>([]);
  const [selectedMailboxId, setSelectedMailboxId] = useState<string>("");
  const [folder, setFolder] = useState<MailFolder>("inbox");
  const [search, setSearch] = useState("");
  const [threads, setThreads] = useState<MailThreadSummary[]>([]);
  const [selectedThreadId, setSelectedThreadId] = useState<string | null>(null);
  const [threadDetail, setThreadDetail] = useState<MailThreadDetail | null>(null);
  const [replyText, setReplyText] = useState("");
  const [sendingReply, setSendingReply] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [loadingThreads, setLoadingThreads] = useState(false);

  // Compositor de nova mensagem
  const composeRef = useRef<HTMLDialogElement>(null);
  const [composeOpen, setComposeOpen] = useState(false);
  const [toInput, setToInput] = useState("");
  const [ccInput, setCcInput] = useState("");
  const [subjectInput, setSubjectInput] = useState("");
  const [bodyInput, setBodyInput] = useState("");
  const [sendingNew, setSendingNew] = useState(false);

  const toId = useId();
  const ccId = useId();
  const subjectId = useId();
  const bodyId = useId();

  useEffect(() => {
    let active = true;
    apiRequest<Mailbox[]>("mailboxes")
      .then((list) => {
        if (!active) return;
        setMailboxes(list);
        if (list.length > 0) {
          setSelectedMailboxId((prev) => prev || list[0].id);
        }
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof ApiClientError ? err.message : "Erro ao listar caixas postais.");
        }
      });
    return () => {
      active = false;
    };
  }, []);

  const refreshThreads = useCallback(async () => {
    if (!selectedMailboxId) return;
    setLoadingThreads(true);
    setError(null);
    try {
      const params = new URLSearchParams({ folder });
      if (search.trim()) params.set("search", search.trim());
      const list = await apiRequest<MailThreadSummary[]>(
        `mailboxes/${selectedMailboxId}/threads?${params.toString()}`
      );
      setThreads(list);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Erro ao carregar conversas.");
    } finally {
      setLoadingThreads(false);
    }
  }, [selectedMailboxId, folder, search]);

  useEffect(() => {
    if (!selectedMailboxId) return;
    let active = true;
    const params = new URLSearchParams({ folder });
    if (search.trim()) params.set("search", search.trim());
    apiRequest<MailThreadSummary[]>(`mailboxes/${selectedMailboxId}/threads?${params.toString()}`)
      .then((list) => {
        if (active) setThreads(list);
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof ApiClientError ? err.message : "Erro ao carregar conversas.");
        }
      });
    return () => {
      active = false;
    };
  }, [selectedMailboxId, folder, search]);

  useEffect(() => {
    const dialog = composeRef.current;
    if (!dialog) return;
    if (composeOpen && !dialog.open) dialog.showModal();
    if (!composeOpen && dialog.open) dialog.close();
  }, [composeOpen]);

  async function openThread(threadId: string) {
    setSelectedThreadId(threadId);
    setError(null);
    setFeedback(null);
    try {
      const detail = await apiRequest<MailThreadDetail>(`threads/${threadId}`);
      setThreadDetail(detail);
      if (detail.thread.unread_count > 0) {
        await apiRequest(`threads/${threadId}`, {
          method: "PATCH",
          body: JSON.stringify({ is_read: true }),
        });
        await refreshThreads();
      }
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Erro ao abrir conversa.");
    }
  }

  async function handleMoveFolder(targetFolder: MailFolder) {
    if (!selectedThreadId) return;
    try {
      await apiRequest(`threads/${selectedThreadId}`, {
        method: "PATCH",
        body: JSON.stringify({ folder: targetFolder }),
      });
      setSelectedThreadId(null);
      setThreadDetail(null);
      await refreshThreads();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Erro ao mover conversa.");
    }
  }

  async function handleReply(e: FormEvent) {
    e.preventDefault();
    if (!selectedThreadId || !replyText.trim()) return;
    setSendingReply(true);
    setError(null);
    setFeedback(null);
    try {
      await apiRequest<SendEmailResult>(`threads/${selectedThreadId}/reply`, {
        method: "POST",
        body: JSON.stringify({ text: replyText.trim() }),
      });
      setReplyText("");
      setFeedback("Resposta enviada via Cloudflare Email Sending.");
      await openThread(selectedThreadId);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Erro ao enviar resposta.");
    } finally {
      setSendingReply(false);
    }
  }

  async function handleSendNew(e: FormEvent) {
    e.preventDefault();
    if (!selectedMailboxId || !toInput.trim() || !subjectInput.trim() || !bodyInput.trim()) return;
    setSendingNew(true);
    setError(null);
    setFeedback(null);
    try {
      const toList = toInput
        .split(",")
        .map((x) => x.trim().toLowerCase())
        .filter(Boolean);
      const ccList = ccInput
        .split(",")
        .map((x) => x.trim().toLowerCase())
        .filter(Boolean);
      await apiRequest<SendEmailResult>("messages/send", {
        method: "POST",
        body: JSON.stringify({
          mailbox_id: selectedMailboxId,
          to: toList,
          cc: ccList,
          subject: subjectInput.trim(),
          text: bodyInput.trim(),
        }),
      });
      setComposeOpen(false);
      setToInput("");
      setCcInput("");
      setSubjectInput("");
      setBodyInput("");
      setFeedback("Mensagem enviada com sucesso.");
      setFolder("sent");
      await refreshThreads();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Falha ao enviar e-mail.");
    } finally {
      setSendingNew(false);
    }
  }

  const activeMailbox = mailboxes.find((m) => m.id === selectedMailboxId) || null;

  return (
    <div className="flex h-screen flex-col bg-[#071018] text-[#eef4fa]">
      {/* Header */}
      <header className="flex h-14 shrink-0 items-center justify-between border-b border-[#1e3247] bg-[#0a141e] px-4">
        <div className="flex items-center gap-3">
          <Link
            href="/admin"
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#2b4560] px-2.5 py-1.5 text-xs font-medium text-[#d4e0ec] hover:bg-[#132232]"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Admin
          </Link>
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-emerald-300" aria-hidden="true" />
            <span className="text-sm font-semibold">GADAP Webmail</span>
            <StatusBadge label="MFA AAL2" tone="emerald" className="hidden sm:inline-flex" />
          </div>
        </div>

        <button
          type="button"
          onClick={refreshThreads}
          disabled={loadingThreads || !selectedMailboxId}
          className="inline-flex items-center gap-1.5 rounded-lg border border-[#2b4560] px-2.5 py-1.5 text-xs font-medium text-[#d4e0ec] hover:bg-[#132232] disabled:opacity-50"
        >
          <RefreshCw className={loadingThreads ? "h-3.5 w-3.5 animate-spin" : "h-3.5 w-3.5"} />
          Atualizar
        </button>
      </header>

      {/* Workspace 3 colunas */}
      <div className="grid min-h-0 flex-1 grid-cols-1 md:grid-cols-[230px_320px_1fr]">
        {/* Coluna 1: Caixas e pastas */}
        <aside className="flex flex-col gap-3 border-r border-[#1e3247] bg-[#0a141e] p-3">
          <button
            type="button"
            disabled={!selectedMailboxId}
            onClick={() => setComposeOpen(true)}
            className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-emerald-600 px-3 py-2 text-sm font-medium text-white transition hover:bg-emerald-500 disabled:opacity-50"
          >
            <Mail className="h-4 w-4" aria-hidden="true" />
            Nova mensagem
          </button>

          <div>
            <label htmlFor="mailbox-select" className="mb-1 block text-[11px] uppercase tracking-wider text-[#7c94ad]">
              Caixa Postal
            </label>
            <select
              id="mailbox-select"
              value={selectedMailboxId}
              onChange={(e) => {
                setSelectedMailboxId(e.target.value);
                setSelectedThreadId(null);
                setThreadDetail(null);
              }}
              className="w-full rounded-lg border border-[#2b4560] bg-[#071018] px-2.5 py-1.5 font-mono text-xs text-[#eef4fa]"
            >
              {mailboxes.length === 0 ? (
                <option value="">Sem caixas postais</option>
              ) : (
                mailboxes.map((mb) => (
                  <option key={mb.id} value={mb.id}>
                    {mb.address}
                  </option>
                ))
              )}
            </select>
          </div>

          <nav aria-label="Pastas de e-mail" className="space-y-1">
            {FOLDERS.map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                type="button"
                onClick={() => {
                  setFolder(id);
                  setSelectedThreadId(null);
                  setThreadDetail(null);
                }}
                className={cn(
                  "flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-xs font-medium transition",
                  folder === id
                    ? "bg-emerald-500/15 text-emerald-200 ring-1 ring-emerald-500/25"
                    : "text-[#98aec4] hover:bg-[#132232] hover:text-[#eef4fa]"
                )}
              >
                <Icon className="h-4 w-4" aria-hidden="true" />
                {label}
              </button>
            ))}
          </nav>
        </aside>

        {/* Coluna 2: Lista de threads */}
        <section className="flex min-h-0 flex-col border-r border-[#1e3247] bg-[#0d1824]">
          <div className="border-b border-[#1e3247] p-3">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-[#7c94ad]" />
              <input
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Buscar conversas..."
                aria-label="Buscar conversas"
                className="w-full rounded-lg border border-[#2b4560] bg-[#071018] py-1.5 pl-8 pr-2.5 text-xs text-[#eef4fa] placeholder-[#607790] focus:border-emerald-500 focus:outline-none"
              />
            </div>
          </div>

          <ul className="min-h-0 flex-1 divide-y divide-[#1e3247] overflow-y-auto">
            {threads.length === 0 ? (
              <li className="px-4 py-10 text-center text-xs text-[#7c94ad]">
                Nenhuma conversa nesta pasta.
              </li>
            ) : (
              threads.map((t) => (
                <li key={t.id}>
                  <button
                    type="button"
                    onClick={() => openThread(t.id)}
                    className={cn(
                      "w-full px-3.5 py-3 text-left transition hover:bg-[#122234]",
                      selectedThreadId === t.id && "bg-[#13283d]"
                    )}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <p
                        className={cn(
                          "truncate text-xs",
                          t.unread_count > 0 ? "font-semibold text-[#eef4fa]" : "text-[#d4e0ec]"
                        )}
                      >
                        {t.subject}
                      </p>
                      {t.unread_count > 0 ? (
                        <span className="h-2 w-2 shrink-0 rounded-full bg-emerald-400" />
                      ) : null}
                    </div>
                    <p className="mt-1 line-clamp-2 text-[11px] text-[#7c94ad]">{t.snippet || "—"}</p>
                    <div className="mt-1.5 flex items-center justify-between text-[10px] text-[#607790]">
                      <span>{t.message_count} msg</span>
                      <span className="tabular-nums">{formatDateTimePtBR(t.last_message_at)}</span>
                    </div>
                  </button>
                </li>
              ))
            )}
          </ul>
        </section>

        {/* Coluna 3: Visualização da thread e resposta */}
        <main className="flex min-h-0 flex-col bg-[#071018]">
          {error ? (
            <div role="alert" className="m-4 rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-2 text-xs text-rose-200">
              {error}
            </div>
          ) : null}
          {feedback ? (
            <div className="m-4 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-2 text-xs text-emerald-200">
              {feedback}
            </div>
          ) : null}

          {!threadDetail ? (
            <div className="flex flex-1 flex-col items-center justify-center p-8 text-center text-[#7c94ad]">
              <Mail className="h-10 w-10 text-[#2b4560]" aria-hidden="true" />
              <p className="mt-3 text-sm text-[#98aec4]">Selecione uma conversa para ler ou responder</p>
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#1e3247] bg-[#0a141e] px-5 py-3">
                <h1 className="text-base font-semibold text-[#eef4fa]">{threadDetail.thread.subject}</h1>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => handleMoveFolder("archive")}
                    className="inline-flex items-center gap-1 rounded-lg border border-[#2b4560] px-2.5 py-1 text-xs text-[#d4e0ec] hover:bg-[#132232]"
                  >
                    <Archive className="h-3.5 w-3.5" aria-hidden="true" />
                    Arquivar
                  </button>
                  <button
                    type="button"
                    onClick={() => handleMoveFolder("trash")}
                    className="inline-flex items-center gap-1 rounded-lg border border-rose-500/30 px-2.5 py-1 text-xs text-rose-300 hover:bg-rose-500/15"
                  >
                    <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                    Excluir
                  </button>
                </div>
              </div>

              <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-5">
                {threadDetail.messages.map((msg) => (
                  <article
                    key={msg.id}
                    className="rounded-xl border border-[#1e3247] bg-[#0d1824] p-4"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2 border-b border-[#1e3247] pb-3">
                      <div>
                        <p className="text-sm font-medium text-[#eef4fa]">
                          {msg.from_name ? `${msg.from_name} ` : ""}
                          <span className="font-mono text-xs text-[#98aec4]">&lt;{msg.from_address}&gt;</span>
                        </p>
                        <p className="mt-0.5 text-[11px] text-[#7c94ad]">
                          Para: <span className="font-mono">{msg.to_addresses.join(", ")}</span>
                        </p>
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        {msg.direction === "inbound" && msg.auth_results?.spf ? (
                          <StatusBadge
                            label={`SPF: ${msg.auth_results.spf}`}
                            tone={msg.auth_results.spf === "pass" ? "emerald" : "amber"}
                          />
                        ) : null}
                        {msg.direction === "inbound" && msg.auth_results?.dkim ? (
                          <StatusBadge
                            label={`DKIM: ${msg.auth_results.dkim}`}
                            tone={msg.auth_results.dkim === "pass" ? "emerald" : "amber"}
                          />
                        ) : null}
                        {msg.direction === "outbound" ? (
                          <StatusBadge label={msg.delivery_status} tone="sky" />
                        ) : null}
                        <span className="tabular-nums text-[11px] text-[#7c94ad]">
                          {formatDateTimePtBR(msg.sent_or_received_at)}
                        </span>
                      </div>
                    </div>

                    {msg.body_html_sanitized ? (
                      <div
                        className="prose prose-invert mt-3 max-w-none text-sm leading-relaxed text-[#d4e0ec]"
                        // HTML previamente sanitizado server-side com allowlist estrita (anti-XSS)
                        dangerouslySetInnerHTML={{ __html: msg.body_html_sanitized }}
                      />
                    ) : (
                      <pre className="mt-3 whitespace-pre-wrap font-sans text-sm leading-relaxed text-[#d4e0ec]">
                        {msg.body_text}
                      </pre>
                    )}

                    {msg.attachments.length > 0 ? (
                      <div className="mt-4 flex flex-wrap gap-2 border-t border-[#1e3247] pt-3">
                        {msg.attachments.map((att) => (
                          <a
                            key={att.id}
                            href={`/api/backend/attachments/${att.id}/download`}
                            className="inline-flex items-center gap-1.5 rounded-lg border border-[#2b4560] bg-[#071018] px-2.5 py-1.5 text-xs text-[#d4e0ec] hover:border-emerald-500/40"
                          >
                            <Paperclip className="h-3.5 w-3.5 text-emerald-300" aria-hidden="true" />
                            <span>{att.filename}</span>
                            <Download className="h-3 w-3 text-[#7c94ad]" aria-hidden="true" />
                          </a>
                        ))}
                      </div>
                    ) : null}
                  </article>
                ))}
              </div>

              {/* Resposta rápida */}
              <form
                onSubmit={handleReply}
                className="border-t border-[#1e3247] bg-[#0a141e] p-4"
              >
                <textarea
                  rows={3}
                  value={replyText}
                  onChange={(e) => setReplyText(e.target.value)}
                  placeholder="Escreva sua resposta (mantém cabeçalhos In-Reply-To e References)..."
                  aria-label="Corpo da resposta"
                  className="w-full rounded-lg border border-[#2b4560] bg-[#071018] p-3 text-sm text-[#eef4fa] placeholder-[#607790] focus:border-emerald-500 focus:outline-none"
                />
                <div className="mt-2.5 flex justify-end">
                  <button
                    type="submit"
                    disabled={sendingReply || !replyText.trim()}
                    className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-500 disabled:opacity-50"
                  >
                    <Send className="h-4 w-4" aria-hidden="true" />
                    {sendingReply ? "Enviando..." : "Responder"}
                  </button>
                </div>
              </form>
            </>
          )}
        </main>
      </div>

      {/* Modal Nova Mensagem */}
      <dialog
        ref={composeRef}
        onCancel={(e) => {
          e.preventDefault();
          if (!sendingNew) setComposeOpen(false);
        }}
        className="m-auto w-full max-w-xl rounded-xl border border-[#2b4560] bg-[#0d1824] p-0 text-[#eef4fa] shadow-2xl"
      >
        <div className="flex items-center justify-between border-b border-[#1e3247] px-5 py-3.5">
          <h2 className="text-base font-semibold">
            Nova Mensagem {activeMailbox ? `(${activeMailbox.address})` : ""}
          </h2>
          <button
            type="button"
            onClick={() => setComposeOpen(false)}
            aria-label="Fechar compositor"
            className="rounded p-1 text-[#98aec4] hover:bg-[#132232]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSendNew} className="space-y-3 p-5">
          <div>
            <label htmlFor={toId} className="mb-1 block text-xs text-[#d4e0ec]">
              Para (separe múltiplos por vírgula)
            </label>
            <input
              id={toId}
              type="text"
              required
              value={toInput}
              onChange={(e) => setToInput(e.target.value)}
              placeholder="destino@exemplo.com"
              className="w-full rounded-lg border border-[#2b4560] bg-[#071018] px-3 py-2 font-mono text-sm text-[#eef4fa] focus:border-emerald-500 focus:outline-none"
            />
          </div>
          <div>
            <label htmlFor={ccId} className="mb-1 block text-xs text-[#d4e0ec]">
              Cc (opcional)
            </label>
            <input
              id={ccId}
              type="text"
              value={ccInput}
              onChange={(e) => setCcInput(e.target.value)}
              placeholder="copia@exemplo.com"
              className="w-full rounded-lg border border-[#2b4560] bg-[#071018] px-3 py-2 font-mono text-sm text-[#eef4fa] focus:border-emerald-500 focus:outline-none"
            />
          </div>
          <div>
            <label htmlFor={subjectId} className="mb-1 block text-xs text-[#d4e0ec]">
              Assunto
            </label>
            <input
              id={subjectId}
              type="text"
              required
              value={subjectInput}
              onChange={(e) => setSubjectInput(e.target.value)}
              className="w-full rounded-lg border border-[#2b4560] bg-[#071018] px-3 py-2 text-sm text-[#eef4fa] focus:border-emerald-500 focus:outline-none"
            />
          </div>
          <div>
            <label htmlFor={bodyId} className="mb-1 block text-xs text-[#d4e0ec]">
              Mensagem
            </label>
            <textarea
              id={bodyId}
              rows={6}
              required
              value={bodyInput}
              onChange={(e) => setBodyInput(e.target.value)}
              className="w-full rounded-lg border border-[#2b4560] bg-[#071018] p-3 text-sm text-[#eef4fa] focus:border-emerald-500 focus:outline-none"
            />
          </div>
          <div className="flex justify-end gap-2 border-t border-[#1e3247] pt-3">
            <button
              type="button"
              onClick={() => setComposeOpen(false)}
              disabled={sendingNew}
              className="rounded-lg border border-[#2b4560] px-3.5 py-2 text-sm text-[#d4e0ec] hover:bg-[#132232]"
            >
              Cancelar
            </button>
            <button
              type="submit"
              disabled={sendingNew}
              className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-500 disabled:opacity-60"
            >
              <Send className="h-4 w-4" aria-hidden="true" />
              {sendingNew ? "Enviando..." : "Enviar"}
            </button>
          </div>
        </form>
      </dialog>
    </div>
  );
}
