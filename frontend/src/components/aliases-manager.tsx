"use client";

import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import { ArrowUpRight, Pencil, Plus, Power, RefreshCw, Search, Trash2, X } from "lucide-react";

import {
  ApiClientError,
  apiRequest,
  type AliasRule,
  type DestinationAddress,
  type MigrateAliasResponse,
} from "@/lib/api-client";
import { GADAP_DOMAIN } from "@/lib/config";
import { ConfirmDialog } from "./confirm-dialog";
import { StatusBadge } from "./status-badge";

export function AliasesManager() {
  const [aliases, setAliases] = useState<AliasRule[]>([]);
  const [destinations, setDestinations] = useState<DestinationAddress[]>([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  // Modal de criação/edição
  const formDialogRef = useRef<HTMLDialogElement>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<AliasRule | null>(null);
  const [localPart, setLocalPart] = useState("");
  const [routingMode, setRoutingMode] = useState<"forward" | "drop">("forward");
  const [destinationEmail, setDestinationEmail] = useState("");
  const [ruleName, setRuleName] = useState("");
  const [priority, setPriority] = useState(0);
  const [enabled, setEnabled] = useState(true);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  // Exclusão e migração M1 -> M2
  const [deletingTarget, setDeletingTarget] = useState<AliasRule | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [migratingTarget, setMigratingTarget] = useState<AliasRule | null>(null);
  const [migrating, setMigrating] = useState(false);

  const localPartId = useId();
  const modeId = useId();
  const destId = useId();
  const nameId = useId();
  const priorityId = useId();

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [rulesRes, destRes] = await Promise.all([
        apiRequest<AliasRule[]>("aliases"),
        apiRequest<DestinationAddress[]>("destinations"),
      ]);
      setAliases(rulesRes);
      setDestinations(destRes.filter((d) => d.is_verified));
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Falha ao carregar aliases.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([
      apiRequest<AliasRule[]>("aliases"),
      apiRequest<DestinationAddress[]>("destinations"),
    ])
      .then(([rulesRes, destRes]) => {
        if (!active) return;
        setAliases(rulesRes);
        setDestinations(destRes.filter((d) => d.is_verified));
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof ApiClientError ? err.message : "Falha ao carregar aliases.");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const dialog = formDialogRef.current;
    if (!dialog) return;
    if (formOpen && !dialog.open) dialog.showModal();
    if (!formOpen && dialog.open) dialog.close();
  }, [formOpen]);

  function openCreateModal() {
    setEditing(null);
    setLocalPart("");
    setRoutingMode("forward");
    setDestinationEmail(destinations[0]?.email || "");
    setRuleName("");
    setPriority(0);
    setEnabled(true);
    setFormError(null);
    setFormOpen(true);
  }

  function openEditModal(rule: AliasRule) {
    setEditing(rule);
    setLocalPart(rule.local_part || "");
    setRoutingMode(rule.routing_mode === "drop" ? "drop" : "forward");
    setDestinationEmail(rule.destination_emails[0] || "");
    setRuleName(rule.name || "");
    setPriority(rule.priority);
    setEnabled(rule.enabled);
    setFormError(null);
    setFormOpen(true);
  }

  async function handleSave(e: FormEvent) {
    e.preventDefault();
    setFormError(null);
    const cleanLocal = localPart.trim().toLowerCase();
    if (!/^[a-z0-9._+-]{1,64}$/.test(cleanLocal)) {
      setFormError("Use apenas letras minúsculas, números, '.', '_', '+' ou '-' (1–64 chars).");
      return;
    }
    if (routingMode === "forward" && !destinationEmail.trim()) {
      setFormError("Informe um destino verificado para encaminhamento.");
      return;
    }

    setSaving(true);
    try {
      const body = {
        local_part: cleanLocal,
        routing_mode: routingMode,
        destination_email: routingMode === "forward" ? destinationEmail.trim().toLowerCase() : null,
        name: ruleName.trim() || null,
        priority: Number(priority) || 0,
        enabled,
      };
      if (editing) {
        await apiRequest<AliasRule>(`aliases/${editing.id}`, {
          method: "PUT",
          body: JSON.stringify(body),
        });
        setFeedback(`Alias ${cleanLocal}@${GADAP_DOMAIN} atualizado.`);
      } else {
        await apiRequest<AliasRule>("aliases", {
          method: "POST",
          body: JSON.stringify(body),
        });
        setFeedback(`Alias ${cleanLocal}@${GADAP_DOMAIN} criado.`);
      }
      setFormOpen(false);
      await load();
    } catch (err) {
      setFormError(err instanceof ApiClientError ? err.message : "Erro ao salvar alias.");
    } finally {
      setSaving(false);
    }
  }

  async function handleToggle(rule: AliasRule) {
    setError(null);
    try {
      await apiRequest<AliasRule>(`aliases/${rule.id}/toggle`, {
        method: "PATCH",
        body: JSON.stringify({ enabled: !rule.enabled }),
      });
      setFeedback(`Alias ${rule.alias_email || rule.id} ${rule.enabled ? "pausado" : "ativado"}.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Erro ao alternar status.");
    }
  }

  async function handleDeleteConfirm() {
    if (!deletingTarget) return;
    setDeleting(true);
    setError(null);
    try {
      await apiRequest(`aliases/${deletingTarget.id}`, { method: "DELETE" });
      setFeedback(`Alias ${deletingTarget.alias_email || deletingTarget.id} removido.`);
      setDeletingTarget(null);
      await load();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Erro ao excluir alias.");
    } finally {
      setDeleting(false);
    }
  }

  async function handleMigrateConfirm() {
    if (!migratingTarget) return;
    setMigrating(true);
    setError(null);
    setFeedback(null);
    try {
      const res = await apiRequest<MigrateAliasResponse>(
        `aliases/${migratingTarget.id}/migrate-to-mailbox`,
        { method: "POST", body: JSON.stringify({ keep_previous_as_hybrid: true }) }
      );
      setFeedback(
        `Alias ${res.alias_email} migrado para Modelo 2 (Worker ${res.worker_name} + caixa postal criada).`
      );
      setMigratingTarget(null);
      await load();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Erro ao migrar alias para Modelo 2.");
    } finally {
      setMigrating(false);
    }
  }

  const filtered = aliases.filter((a) => {
    const q = search.trim().toLowerCase();
    if (!q) return true;
    return (
      (a.alias_email || "").toLowerCase().includes(q) ||
      (a.name || "").toLowerCase().includes(q) ||
      a.destination_emails.some((d) => d.toLowerCase().includes(q))
    );
  });

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[#eef4fa]">Aliases</h1>
          <p className="mt-1 text-sm text-[#98aec4]">
            Regras literais de roteamento para endereços{" "}
            <span className="font-mono text-[#d4e0ec]">@{GADAP_DOMAIN}</span>.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={load}
            disabled={loading}
            className="inline-flex items-center gap-2 rounded-lg border border-[#2b4560] bg-[#0d1824] px-3 py-2 text-sm font-medium text-[#d4e0ec] transition hover:bg-[#132232] disabled:opacity-50"
          >
            <RefreshCw className={loading ? "h-4 w-4 animate-spin" : "h-4 w-4"} aria-hidden="true" />
            Atualizar
          </button>
          <button
            type="button"
            onClick={openCreateModal}
            className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 px-3.5 py-2 text-sm font-medium text-white transition hover:bg-emerald-500"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            Novo alias
          </button>
        </div>
      </div>

      {feedback ? (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-200">
          {feedback}
        </div>
      ) : null}

      {error ? (
        <div
          role="alert"
          className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-200"
        >
          {error}
        </div>
      ) : null}

      <div className="relative max-w-sm">
        <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#7c94ad]" />
        <input
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Buscar alias, destino ou nome..."
          aria-label="Buscar aliases"
          className="w-full rounded-lg border border-[#2b4560] bg-[#0d1824] py-2 pl-9 pr-3 text-sm text-[#eef4fa] placeholder-[#607790] focus:border-emerald-500 focus:outline-none"
        />
      </div>

      <div className="overflow-hidden rounded-xl border border-[#1e3247] bg-[#0d1824]">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[680px] text-left text-sm">
            <caption className="sr-only">Lista de aliases @{GADAP_DOMAIN}</caption>
            <thead className="border-b border-[#1e3247] bg-[#0a141e] text-xs uppercase tracking-wider text-[#98aec4]">
              <tr>
                <th scope="col" className="px-4 py-3">Alias</th>
                <th scope="col" className="px-4 py-3">Modo / Destino</th>
                <th scope="col" className="px-4 py-3">Prioridade</th>
                <th scope="col" className="px-4 py-3">Status</th>
                <th scope="col" className="px-4 py-3 text-right">Ações</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1e3247]">
              {loading && aliases.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-8 text-center text-sm text-[#98aec4]">
                    Carregando aliases...
                  </td>
                </tr>
              ) : filtered.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-8 text-center text-sm text-[#98aec4]">
                    Nenhum alias encontrado.
                  </td>
                </tr>
              ) : (
                filtered.map((rule) => (
                  <tr key={rule.id} className="transition hover:bg-[#112030]">
                    <td className="px-4 py-3.5">
                      <p className="font-mono text-xs font-medium text-[#eef4fa]">
                        {rule.alias_email || "—"}
                      </p>
                      {rule.name ? (
                        <p className="mt-0.5 text-xs text-[#7c94ad]">{rule.name}</p>
                      ) : null}
                    </td>
                    <td className="px-4 py-3.5">
                      {rule.routing_mode === "drop" ? (
                        <StatusBadge label="DROP" tone="rose" />
                      ) : rule.routing_mode === "worker" ? (
                        <div className="space-y-1">
                          <StatusBadge label="Modelo 2 · Worker/Mailbox" tone="sky" />
                          <p className="font-mono text-[11px] text-[#98aec4]">
                            {rule.destination_emails.join(", ") || "gadap-inbound-mail"}
                          </p>
                        </div>
                      ) : (
                        <div className="space-y-1">
                          <StatusBadge label="Modelo 1 · Forward" tone="emerald" />
                          <p className="font-mono text-xs text-[#d4e0ec]">
                            {rule.destination_emails.join(", ") || "—"}
                          </p>
                        </div>
                      )}
                    </td>
                    <td className="tabular-nums px-4 py-3.5 font-mono text-xs text-[#98aec4]">
                      {rule.priority}
                    </td>
                    <td className="px-4 py-3.5">
                      <StatusBadge
                        label={rule.enabled ? "Ativo" : "Pausado"}
                        tone={rule.enabled ? "emerald" : "slate"}
                      />
                    </td>
                    <td className="px-4 py-3.5">
                      <div className="flex items-center justify-end gap-1.5">
                        {rule.routing_mode === "forward" ? (
                          <button
                            type="button"
                            onClick={() => setMigratingTarget(rule)}
                            title="Migrar para Modelo 2 (Caixa Postal)"
                            aria-label={`Migrar ${rule.alias_email} para Modelo 2`}
                            className="inline-flex items-center gap-1 rounded-lg border border-sky-500/35 bg-sky-500/10 px-2 py-1 text-[11px] font-medium text-sky-200 transition hover:bg-sky-500/20"
                          >
                            <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
                            M2
                          </button>
                        ) : null}
                        <button
                          type="button"
                          onClick={() => handleToggle(rule)}
                          title={rule.enabled ? "Pausar" : "Ativar"}
                          aria-label={rule.enabled ? `Pausar ${rule.alias_email}` : `Ativar ${rule.alias_email}`}
                          className="rounded-lg border border-[#2b4560] p-1.5 text-[#d4e0ec] transition hover:bg-[#132232]"
                        >
                          <Power className="h-3.5 w-3.5" aria-hidden="true" />
                        </button>
                        <button
                          type="button"
                          onClick={() => openEditModal(rule)}
                          title="Editar"
                          aria-label={`Editar ${rule.alias_email}`}
                          className="rounded-lg border border-[#2b4560] p-1.5 text-[#d4e0ec] transition hover:bg-[#132232]"
                        >
                          <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                        </button>
                        <button
                          type="button"
                          onClick={() => setDeletingTarget(rule)}
                          title="Excluir"
                          aria-label={`Excluir ${rule.alias_email}`}
                          className="rounded-lg border border-rose-500/30 p-1.5 text-rose-300 transition hover:bg-rose-500/15"
                        >
                          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Modal nativo <dialog> de criação/edição */}
      <dialog
        ref={formDialogRef}
        onCancel={(e) => {
          e.preventDefault();
          if (!saving) setFormOpen(false);
        }}
        onClick={(e) => {
          if (e.target === formDialogRef.current && !saving) setFormOpen(false);
        }}
        className="m-auto w-full max-w-lg rounded-xl border border-[#2b4560] bg-[#0d1824] p-0 text-[#eef4fa] shadow-2xl"
      >
        <div className="flex items-center justify-between border-b border-[#1e3247] px-5 py-4">
          <h2 className="text-base font-semibold">
            {editing ? "Editar Alias" : "Novo Alias"}
          </h2>
          <button
            type="button"
            onClick={() => setFormOpen(false)}
            disabled={saving}
            aria-label="Fechar modal"
            className="rounded-lg p-1 text-[#98aec4] hover:bg-[#132232]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSave} className="space-y-4 px-5 py-4">
          <div>
            <label htmlFor={localPartId} className="mb-1.5 block text-xs font-medium text-[#d4e0ec]">
              Endereço (parte local)
            </label>
            <div className="flex items-center overflow-hidden rounded-lg border border-[#2b4560] bg-[#071018] focus-within:border-emerald-500">
              <input
                id={localPartId}
                type="text"
                required
                value={localPart}
                onChange={(e) => setLocalPart(e.target.value.toLowerCase())}
                placeholder="contato"
                className="min-w-0 flex-1 bg-transparent px-3 py-2 font-mono text-sm text-[#eef4fa] focus:outline-none"
              />
              <span className="border-l border-[#1e3247] bg-[#0a141e] px-3 py-2 font-mono text-xs text-[#98aec4]">
                @{GADAP_DOMAIN}
              </span>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor={modeId} className="mb-1.5 block text-xs font-medium text-[#d4e0ec]">
                Ação
              </label>
              <select
                id={modeId}
                value={routingMode}
                onChange={(e) => setRoutingMode(e.target.value as "forward" | "drop")}
                className="w-full rounded-lg border border-[#2b4560] bg-[#071018] px-3 py-2 text-sm text-[#eef4fa] focus:border-emerald-500 focus:outline-none"
              >
                <option value="forward">Encaminhar (forward)</option>
                <option value="drop">Descartar (drop)</option>
              </select>
            </div>
            <div>
              <label htmlFor={priorityId} className="mb-1.5 block text-xs font-medium text-[#d4e0ec]">
                Prioridade
              </label>
              <input
                id={priorityId}
                type="number"
                min={0}
                max={9999}
                value={priority}
                onChange={(e) => setPriority(Number(e.target.value))}
                className="tabular-nums w-full rounded-lg border border-[#2b4560] bg-[#071018] px-3 py-2 font-mono text-sm text-[#eef4fa] focus:border-emerald-500 focus:outline-none"
              />
            </div>
          </div>

          {routingMode === "forward" ? (
            <div>
              <label htmlFor={destId} className="mb-1.5 block text-xs font-medium text-[#d4e0ec]">
                Destino verificado
              </label>
              <input
                id={destId}
                type="email"
                list="verified-destinations-list"
                required
                value={destinationEmail}
                onChange={(e) => setDestinationEmail(e.target.value)}
                placeholder="destino@gmail.com"
                className="w-full rounded-lg border border-[#2b4560] bg-[#071018] px-3 py-2 font-mono text-sm text-[#eef4fa] focus:border-emerald-500 focus:outline-none"
              />
              <datalist id="verified-destinations-list">
                {destinations.map((d) => (
                  <option key={d.id} value={d.email} />
                ))}
              </datalist>
            </div>
          ) : null}

          <div>
            <label htmlFor={nameId} className="mb-1.5 block text-xs font-medium text-[#d4e0ec]">
              Descrição / Nome da regra
            </label>
            <input
              id={nameId}
              type="text"
              value={ruleName}
              onChange={(e) => setRuleName(e.target.value)}
              placeholder="Ex.: Atendimento institucional"
              className="w-full rounded-lg border border-[#2b4560] bg-[#071018] px-3 py-2 text-sm text-[#eef4fa] focus:border-emerald-500 focus:outline-none"
            />
          </div>

          <label className="flex items-center gap-2 text-xs text-[#d4e0ec]">
            <input
              type="checkbox"
              checked={enabled}
              onChange={(e) => setEnabled(e.target.checked)}
              className="h-4 w-4 accent-emerald-500"
            />
            Regra ativa imediatamente
          </label>

          {formError ? (
            <p
              role="alert"
              className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-200"
            >
              {formError}
            </p>
          ) : null}

          <div className="flex justify-end gap-2 border-t border-[#1e3247] pt-4">
            <button
              type="button"
              onClick={() => setFormOpen(false)}
              disabled={saving}
              className="rounded-lg border border-[#2b4560] px-3.5 py-2 text-sm font-medium text-[#d4e0ec] hover:bg-[#132232]"
            >
              Cancelar
            </button>
            <button
              type="submit"
              disabled={saving}
              className="rounded-lg bg-emerald-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-emerald-500 disabled:opacity-60"
            >
              {saving ? "Salvando..." : editing ? "Salvar alterações" : "Criar alias"}
            </button>
          </div>
        </form>
      </dialog>

      <ConfirmDialog
        open={Boolean(deletingTarget)}
        title="Excluir alias"
        description={`Tem certeza que deseja remover a regra ${deletingTarget?.alias_email || ""}? E-mails enviados para este endereço passarão a seguir a política Catch-All.`}
        confirmLabel="Excluir alias"
        destructive
        loading={deleting}
        onConfirm={handleDeleteConfirm}
        onCancel={() => setDeletingTarget(null)}
      />

      <ConfirmDialog
        open={Boolean(migratingTarget)}
        title="Migrar para Modelo 2 (Caixa Postal)"
        description={`A regra ${migratingTarget?.alias_email || ""} será direcionada ao Cloudflare Email Worker (gadap-inbound-mail) e uma caixa postal será criada no Supabase/R2. O destino anterior será mantido como cópia híbrida durante a transição.`}
        confirmLabel="Migrar para M2"
        loading={migrating}
        onConfirm={handleMigrateConfirm}
        onCancel={() => setMigratingTarget(null)}
      />
    </div>
  );
}
