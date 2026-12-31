"use client";

import Link from "next/link";
import { useCallback, useEffect, useId, useState, type FormEvent } from "react";
import { Mail, Plus, RefreshCw, Trash2, Users } from "lucide-react";

import {
  ApiClientError,
  apiRequest,
  type Mailbox,
  type MailboxMember,
  type MailboxMemberRole,
} from "@/lib/api-client";
import { GADAP_DOMAIN } from "@/lib/config";
import { StatusBadge } from "./status-badge";

export function MailboxesManager() {
  const [mailboxes, setMailboxes] = useState<Mailbox[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  // Formulário nova caixa
  const [localPart, setLocalPart] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [hybridForward, setHybridForward] = useState("");
  const [creating, setCreating] = useState(false);

  // Painel de membros
  const [selectedMailbox, setSelectedMailbox] = useState<Mailbox | null>(null);
  const [members, setMembers] = useState<MailboxMember[]>([]);
  const [memberUserId, setMemberUserId] = useState("");
  const [memberRole, setMemberRole] = useState<MailboxMemberRole>("member");
  const [savingMember, setSavingMember] = useState(false);

  const localId = useId();
  const nameId = useId();
  const hybridId = useId();
  const userIdInputId = useId();
  const roleSelectId = useId();

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiRequest<Mailbox[]>("mailboxes");
      setMailboxes(data);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Erro ao carregar caixas postais.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    apiRequest<Mailbox[]>("mailboxes")
      .then((data) => {
        if (active) setMailboxes(data);
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof ApiClientError ? err.message : "Erro ao carregar caixas postais.");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  async function loadMembers(mb: Mailbox) {
    setSelectedMailbox(mb);
    setError(null);
    try {
      const list = await apiRequest<MailboxMember[]>(`mailboxes/${mb.id}/members`);
      setMembers(list);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Erro ao listar membros.");
    }
  }

  async function handleCreate(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setFeedback(null);
    const cleanLocal = localPart.trim().toLowerCase();
    if (!/^[a-z0-9._+-]{1,64}$/.test(cleanLocal)) {
      setError("Use apenas letras minúsculas, números, '.', '_', '+' ou '-'.");
      return;
    }
    setCreating(true);
    try {
      await apiRequest<Mailbox>("mailboxes", {
        method: "POST",
        body: JSON.stringify({
          local_part: cleanLocal,
          display_name: displayName.trim() || cleanLocal,
          hybrid_forward_to: hybridForward.trim() || null,
        }),
      });
      setFeedback(`Caixa postal ${cleanLocal}@${GADAP_DOMAIN} criada.`);
      setLocalPart("");
      setDisplayName("");
      setHybridForward("");
      await load();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Falha ao criar caixa postal.");
    } finally {
      setCreating(false);
    }
  }

  async function handleAddMember(e: FormEvent) {
    e.preventDefault();
    if (!selectedMailbox || !memberUserId.trim()) return;
    setSavingMember(true);
    setError(null);
    try {
      await apiRequest<MailboxMember>(`mailboxes/${selectedMailbox.id}/members`, {
        method: "POST",
        body: JSON.stringify({
          user_id: memberUserId.trim(),
          member_role: memberRole,
        }),
      });
      setMemberUserId("");
      setFeedback(`Membro vinculado a ${selectedMailbox.address}.`);
      await loadMembers(selectedMailbox);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Falha ao adicionar membro.");
    } finally {
      setSavingMember(false);
    }
  }

  async function handleRemoveMember(userId: string) {
    if (!selectedMailbox) return;
    setError(null);
    try {
      await apiRequest(`mailboxes/${selectedMailbox.id}/members/${userId}`, { method: "DELETE" });
      await loadMembers(selectedMailbox);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Falha ao remover membro.");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[#eef4fa]">
            Caixas Postais (Modelo 2)
          </h1>
          <p className="mt-1 text-sm text-[#98aec4]">
            Caixas institucionais com histórico no Supabase Postgres e anexos no Cloudflare R2.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <Link
            href="/mail"
            className="inline-flex items-center gap-2 rounded-lg border border-emerald-500/35 bg-emerald-500/10 px-3 py-2 text-sm font-medium text-emerald-200 transition hover:bg-emerald-500/20"
          >
            <Mail className="h-4 w-4" aria-hidden="true" />
            Abrir Webmail
          </Link>
          <button
            type="button"
            onClick={load}
            disabled={loading}
            className="inline-flex items-center gap-2 rounded-lg border border-[#2b4560] bg-[#0d1824] px-3 py-2 text-sm font-medium text-[#d4e0ec] transition hover:bg-[#132232] disabled:opacity-50"
          >
            <RefreshCw className={loading ? "h-4 w-4 animate-spin" : "h-4 w-4"} aria-hidden="true" />
            Atualizar
          </button>
        </div>
      </div>

      {/* Criação */}
      <form
        onSubmit={handleCreate}
        className="grid grid-cols-1 gap-3 rounded-xl border border-[#1e3247] bg-[#0d1824] p-4 md:grid-cols-4 md:items-end"
      >
        <div>
          <label htmlFor={localId} className="mb-1 block text-xs font-medium text-[#d4e0ec]">
            Endereço (@{GADAP_DOMAIN})
          </label>
          <input
            id={localId}
            type="text"
            required
            value={localPart}
            onChange={(e) => setLocalPart(e.target.value.toLowerCase())}
            placeholder="juridico"
            className="w-full rounded-lg border border-[#2b4560] bg-[#071018] px-3 py-2 font-mono text-sm text-[#eef4fa] placeholder-[#607790] focus:border-emerald-500 focus:outline-none"
          />
        </div>
        <div>
          <label htmlFor={nameId} className="mb-1 block text-xs font-medium text-[#d4e0ec]">
            Nome de exibição
          </label>
          <input
            id={nameId}
            type="text"
            required
            value={displayName}
            onChange={(e) => setDisplayName(e.target.value)}
            placeholder="Departamento Jurídico"
            className="w-full rounded-lg border border-[#2b4560] bg-[#071018] px-3 py-2 text-sm text-[#eef4fa] placeholder-[#607790] focus:border-emerald-500 focus:outline-none"
          />
        </div>
        <div>
          <label htmlFor={hybridId} className="mb-1 block text-xs font-medium text-[#d4e0ec]">
            Cópia híbrida (opcional)
          </label>
          <input
            id={hybridId}
            type="email"
            value={hybridForward}
            onChange={(e) => setHybridForward(e.target.value)}
            placeholder="backup@gmail.com"
            className="w-full rounded-lg border border-[#2b4560] bg-[#071018] px-3 py-2 font-mono text-sm text-[#eef4fa] placeholder-[#607790] focus:border-emerald-500 focus:outline-none"
          />
        </div>
        <button
          type="submit"
          disabled={creating}
          className="inline-flex items-center justify-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white transition hover:bg-emerald-500 disabled:opacity-60"
        >
          <Plus className="h-4 w-4" aria-hidden="true" />
          {creating ? "Criando..." : "Criar caixa"}
        </button>
      </form>

      {feedback ? (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-200">
          {feedback}
        </div>
      ) : null}

      {error ? (
        <div role="alert" className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-200">
          {error}
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        <div className="overflow-hidden rounded-xl border border-[#1e3247] bg-[#0d1824] lg:col-span-2">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[560px] text-left text-sm">
              <caption className="sr-only">Lista de caixas postais @{GADAP_DOMAIN}</caption>
              <thead className="border-b border-[#1e3247] bg-[#0a141e] text-xs uppercase tracking-wider text-[#98aec4]">
                <tr>
                  <th scope="col" className="px-4 py-3">Caixa Postal</th>
                  <th scope="col" className="px-4 py-3">Cópia Híbrida</th>
                  <th scope="col" className="px-4 py-3">Status</th>
                  <th scope="col" className="px-4 py-3 text-right">Ações</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1e3247]">
                {loading && mailboxes.length === 0 ? (
                  <tr>
                    <td colSpan={4} className="px-4 py-8 text-center text-sm text-[#98aec4]">
                      Carregando caixas postais...
                    </td>
                  </tr>
                ) : mailboxes.length === 0 ? (
                  <tr>
                    <td colSpan={4} className="px-4 py-8 text-center text-sm text-[#98aec4]">
                      Nenhuma caixa postal criada ainda. Crie uma acima ou migre um alias em Aliases (M1 → M2).
                    </td>
                  </tr>
                ) : (
                  mailboxes.map((mb) => (
                    <tr key={mb.id} className="transition hover:bg-[#112030]">
                      <td className="px-4 py-3">
                        <p className="font-mono text-xs font-medium text-[#eef4fa]">{mb.address}</p>
                        <p className="mt-0.5 text-xs text-[#7c94ad]">{mb.display_name}</p>
                      </td>
                      <td className="px-4 py-3 font-mono text-xs text-[#98aec4]">
                        {mb.hybrid_forward_to || "—"}
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge
                          label={mb.is_active ? "Ativa" : "Inativa"}
                          tone={mb.is_active ? "emerald" : "slate"}
                        />
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex items-center justify-end gap-1.5">
                          <button
                            type="button"
                            onClick={() => loadMembers(mb)}
                            className="inline-flex items-center gap-1 rounded-lg border border-[#2b4560] px-2 py-1 text-xs text-[#d4e0ec] hover:bg-[#132232]"
                          >
                            <Users className="h-3.5 w-3.5" aria-hidden="true" />
                            Membros
                          </button>
                          <Link
                            href={`/mail?mailbox=${mb.id}`}
                            className="inline-flex items-center gap-1 rounded-lg border border-emerald-500/35 px-2 py-1 text-xs text-emerald-200 hover:bg-emerald-500/15"
                          >
                            <Mail className="h-3.5 w-3.5" aria-hidden="true" />
                            Abrir
                          </Link>
                        </div>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>

        {/* Gestão de membros */}
        <aside className="rounded-xl border border-[#1e3247] bg-[#0d1824] p-4">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-[#eef4fa]">
            <Users className="h-4 w-4 text-emerald-300" aria-hidden="true" />
            Membros da Caixa
          </h2>
          {!selectedMailbox ? (
            <p className="mt-3 text-xs leading-relaxed text-[#98aec4]">
              Selecione uma caixa postal ao lado para gerenciar os usuários autorizados (owner,
              member ou readonly).
            </p>
          ) : (
            <div className="mt-3 space-y-4">
              <p className="rounded-lg border border-[#1e3247] bg-[#071018] px-3 py-2 font-mono text-xs text-emerald-300">
                {selectedMailbox.address}
              </p>

              <form onSubmit={handleAddMember} className="space-y-2.5">
                <div>
                  <label htmlFor={userIdInputId} className="mb-1 block text-xs text-[#d4e0ec]">
                    UUID do usuário (Supabase Auth)
                  </label>
                  <input
                    id={userIdInputId}
                    type="text"
                    required
                    value={memberUserId}
                    onChange={(e) => setMemberUserId(e.target.value)}
                    placeholder="00000000-0000-0000-0000-000000000000"
                    className="w-full rounded-lg border border-[#2b4560] bg-[#071018] px-2.5 py-1.5 font-mono text-xs text-[#eef4fa] focus:border-emerald-500 focus:outline-none"
                  />
                </div>
                <div className="flex gap-2">
                  <select
                    id={roleSelectId}
                    value={memberRole}
                    onChange={(e) => setMemberRole(e.target.value as MailboxMemberRole)}
                    aria-label="Papel na caixa"
                    className="flex-1 rounded-lg border border-[#2b4560] bg-[#071018] px-2.5 py-1.5 text-xs text-[#eef4fa]"
                  >
                    <option value="owner">owner</option>
                    <option value="member">member</option>
                    <option value="readonly">readonly</option>
                  </select>
                  <button
                    type="submit"
                    disabled={savingMember}
                    className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-500 disabled:opacity-60"
                  >
                    Vincular
                  </button>
                </div>
              </form>

              <ul className="divide-y divide-[#1e3247]">
                {members.length === 0 ? (
                  <li className="py-3 text-xs text-[#7c94ad]">Nenhum membro listado.</li>
                ) : (
                  members.map((m) => (
                    <li key={m.user_id} className="flex items-center justify-between gap-2 py-2.5">
                      <div className="min-w-0">
                        <p className="truncate font-mono text-[11px] text-[#eef4fa]">{m.user_id}</p>
                        <StatusBadge label={m.member_role} tone="sky" className="mt-1" />
                      </div>
                      <button
                        type="button"
                        onClick={() => handleRemoveMember(m.user_id)}
                        aria-label={`Remover membro ${m.user_id}`}
                        className="rounded p-1.5 text-rose-300 hover:bg-rose-500/15"
                      >
                        <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                      </button>
                    </li>
                  ))
                )}
              </ul>
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}
