"use client";

import { useCallback, useEffect, useId, useState, type FormEvent } from "react";
import { Plus, RefreshCw, ShieldAlert, Trash2 } from "lucide-react";

import {
  ApiClientError,
  apiRequest,
  type DeliverabilitySummary,
  type SuppressionEntry,
} from "@/lib/api-client";
import { formatDateTimePtBR } from "@/lib/utils";
import { ConfirmDialog } from "./confirm-dialog";
import { StatusBadge } from "./status-badge";

export function DeliverabilityPanel() {
  const [summary, setSummary] = useState<DeliverabilitySummary | null>(null);
  const [suppressions, setSuppressions] = useState<SuppressionEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [newEmail, setNewEmail] = useState("");
  const [adding, setAdding] = useState(false);
  const [removingTarget, setRemovingTarget] = useState<SuppressionEntry | null>(null);
  const [removing, setRemoving] = useState(false);
  const emailId = useId();

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [sum, list] = await Promise.all([
        apiRequest<DeliverabilitySummary>("deliverability/summary"),
        apiRequest<SuppressionEntry[]>("deliverability/suppressions").catch(() => []),
      ]);
      setSummary(sum);
      setSuppressions(list);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Erro ao carregar entregabilidade.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([
      apiRequest<DeliverabilitySummary>("deliverability/summary"),
      apiRequest<SuppressionEntry[]>("deliverability/suppressions").catch(() => []),
    ])
      .then(([sum, list]) => {
        if (!active) return;
        setSummary(sum);
        setSuppressions(list);
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof ApiClientError ? err.message : "Erro ao carregar entregabilidade.");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleAddSuppression(e: FormEvent) {
    e.preventDefault();
    if (!newEmail.trim()) return;
    setAdding(true);
    setError(null);
    setFeedback(null);
    try {
      await apiRequest<SuppressionEntry>("deliverability/suppressions", {
        method: "POST",
        body: JSON.stringify({ email: newEmail.trim().toLowerCase() }),
      });
      setFeedback(`Endereço ${newEmail.trim().toLowerCase()} adicionado à lista de supressões.`);
      setNewEmail("");
      await load();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Erro ao suprimir endereço.");
    } finally {
      setAdding(false);
    }
  }

  async function handleRemoveConfirm() {
    if (!removingTarget) return;
    setRemoving(true);
    setError(null);
    try {
      await apiRequest(`deliverability/suppressions/${removingTarget.id}`, { method: "DELETE" });
      setFeedback(`Supressão de ${removingTarget.email} removida.`);
      setRemovingTarget(null);
      await load();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Erro ao remover supressão.");
    } finally {
      setRemoving(false);
    }
  }

  const dkimTone =
    summary?.dkim_status === "healthy"
      ? "emerald"
      : summary?.dkim_status === "warning"
        ? "amber"
        : "rose";

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[#eef4fa]">
            Entregabilidade ({summary?.provider === "cloudflare" ? "Cloudflare Email Sending" : "Resend"})
          </h1>
          <p className="mt-1 text-sm text-[#98aec4]">
            Quota compartilhada da conta, registros DKIM/Return-Path e supressões.
          </p>
        </div>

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

      {summary?.error_message ? (
        <div className="flex items-start gap-3 rounded-xl border border-amber-500/30 bg-amber-500/10 p-4 text-xs text-amber-100">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span>{summary.error_message}</span>
        </div>
      ) : null}

      {error ? (
        <div role="alert" className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-200">
          {error}
        </div>
      ) : null}

      {feedback ? (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-200">
          {feedback}
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <article className="rounded-xl border border-[#1e3247] bg-[#0d1824] p-5">
          <p className="text-xs uppercase tracking-wider text-[#98aec4]">
            Quota de Envio ({summary?.provider === "cloudflare" ? "Cloudflare" : "Resend"})
          </p>
          <p className="tabular-nums mt-2 text-3xl font-semibold text-[#eef4fa]">
            {summary?.daily_quota != null ? summary.daily_quota.toLocaleString("pt-BR") : "—"}
          </p>
          <p className="mt-1 text-xs text-[#98aec4]">
            por {summary?.quota_unit || "day"}
            {summary?.monthly_quota != null
              ? ` · ${summary.monthly_quota.toLocaleString("pt-BR")}/mês (compartilhado)`
              : ""}
          </p>
        </article>

        <article className="rounded-xl border border-[#1e3247] bg-[#0d1824] p-5">
          <p className="text-xs uppercase tracking-wider text-[#98aec4]">Status DKIM</p>
          <div className="mt-3">
            <StatusBadge
              label={
                summary?.dkim_status === "healthy"
                  ? "Ativo"
                  : summary?.dkim_status === "warning"
                    ? "Pendente onboarding"
                    : "Ausente"
              }
              tone={dkimTone}
            />
          </div>
          <p className="mt-2 text-xs text-[#98aec4]">
            {summary?.dkim_records.length || 0} registro(s) em <code className="font-mono">*._domainkey</code>
          </p>
        </article>

        <article className="rounded-xl border border-[#1e3247] bg-[#0d1824] p-5">
          <p className="text-xs uppercase tracking-wider text-[#98aec4]">Supressões</p>
          <p className="tabular-nums mt-2 text-3xl font-semibold text-[#eef4fa]">
            {summary?.suppressions_count ?? suppressions.length}
          </p>
          <p className="mt-1 text-xs text-[#98aec4]">endereços bloqueados automaticamente/manual</p>
        </article>
      </div>

      {summary?.dkim_records.length ? (
        <div className="rounded-xl border border-[#1e3247] bg-[#0d1824] p-4">
          <h2 className="text-sm font-semibold text-[#eef4fa]">Registros DKIM detectados</h2>
          <ul className="mt-2 space-y-1">
            {summary.dkim_records.map((rec, i) => (
              <li key={i} className="break-all rounded bg-[#071018] px-3 py-1.5 font-mono text-xs text-[#d4e0ec]">
                {rec}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      <form
        onSubmit={handleAddSuppression}
        className="flex flex-col gap-3 rounded-xl border border-[#1e3247] bg-[#0d1824] p-4 sm:flex-row sm:items-end"
      >
        <div className="flex-1">
          <label htmlFor={emailId} className="mb-1.5 block text-xs font-medium text-[#d4e0ec]">
            Suprimir endereço manualmente
          </label>
          <input
            id={emailId}
            type="email"
            required
            value={newEmail}
            onChange={(e) => setNewEmail(e.target.value)}
            placeholder="invalido@exemplo.com"
            className="w-full rounded-lg border border-[#2b4560] bg-[#071018] px-3 py-2 font-mono text-sm text-[#eef4fa] placeholder-[#607790] focus:border-emerald-500 focus:outline-none"
          />
        </div>
        <button
          type="submit"
          disabled={adding}
          className="inline-flex items-center justify-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white transition hover:bg-emerald-500 disabled:opacity-60"
        >
          <Plus className="h-4 w-4" aria-hidden="true" />
          {adding ? "Suprimindo..." : "Adicionar supressão"}
        </button>
      </form>

      <div className="overflow-hidden rounded-xl border border-[#1e3247] bg-[#0d1824]">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[600px] text-left text-sm">
            <caption className="sr-only">Lista de supressões Cloudflare Email Sending</caption>
            <thead className="border-b border-[#1e3247] bg-[#0a141e] text-xs uppercase tracking-wider text-[#98aec4]">
              <tr>
                <th scope="col" className="px-4 py-3">E-mail</th>
                <th scope="col" className="px-4 py-3">Motivo</th>
                <th scope="col" className="px-4 py-3">Criado em</th>
                <th scope="col" className="px-4 py-3 text-right">Ações</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1e3247]">
              {suppressions.length === 0 ? (
                <tr>
                  <td colSpan={4} className="px-4 py-8 text-center text-sm text-[#98aec4]">
                    Nenhum endereço na lista de supressões.
                  </td>
                </tr>
              ) : (
                suppressions.map((sup) => (
                  <tr key={sup.id} className="transition hover:bg-[#112030]">
                    <td className="px-4 py-3 font-mono text-xs text-[#eef4fa]">{sup.email}</td>
                    <td className="px-4 py-3">
                      <StatusBadge label={sup.reason} tone={sup.reason === "hard_bounce" ? "rose" : "amber"} />
                    </td>
                    <td className="tabular-nums px-4 py-3 text-xs text-[#98aec4]">
                      {formatDateTimePtBR(sup.created_at)}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <button
                        type="button"
                        onClick={() => setRemovingTarget(sup)}
                        aria-label={`Remover supressão de ${sup.email}`}
                        className="rounded-lg border border-rose-500/30 p-1.5 text-rose-300 hover:bg-rose-500/15"
                      >
                        <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      <ConfirmDialog
        open={Boolean(removingTarget)}
        title="Remover supressão"
        description={`Permitir novamente envios para ${removingTarget?.email || ""}? Remova apenas se tiver certeza de que o endereço é válido.`}
        confirmLabel="Remover"
        destructive
        loading={removing}
        onConfirm={handleRemoveConfirm}
        onCancel={() => setRemovingTarget(null)}
      />
    </div>
  );
}
