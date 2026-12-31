"use client";

import { useCallback, useEffect, useId, useState, type FormEvent } from "react";
import { Plus, RefreshCw, Trash2 } from "lucide-react";

import { ApiClientError, apiRequest, type DestinationAddress } from "@/lib/api-client";
import { formatDateTimePtBR } from "@/lib/utils";
import { ConfirmDialog } from "./confirm-dialog";
import { StatusBadge } from "./status-badge";

export function DestinationsManager() {
  const [items, setItems] = useState<DestinationAddress[]>([]);
  const [loading, setLoading] = useState(true);
  const [email, setEmail] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [deletingTarget, setDeletingTarget] = useState<DestinationAddress | null>(null);
  const [deleting, setDeleting] = useState(false);

  const emailId = useId();

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiRequest<DestinationAddress[]>("destinations");
      setItems(data);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Erro ao carregar destinos.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    apiRequest<DestinationAddress[]>("destinations")
      .then((data) => {
        if (active) setItems(data);
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof ApiClientError ? err.message : "Erro ao carregar destinos.");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleAdd(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setFeedback(null);
    if (!email.trim()) return;
    setSubmitting(true);
    try {
      await apiRequest<DestinationAddress>("destinations", {
        method: "POST",
        body: JSON.stringify({ email: email.trim().toLowerCase() }),
      });
      setFeedback(
        `Destino ${email.trim().toLowerCase()} cadastrado. A Cloudflare enviará um e-mail de confirmação para o proprietário.`
      );
      setEmail("");
      await load();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Falha ao cadastrar destino.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDeleteConfirm() {
    if (!deletingTarget) return;
    setDeleting(true);
    setError(null);
    try {
      await apiRequest(`destinations/${deletingTarget.id}`, { method: "DELETE" });
      setFeedback(`Destino ${deletingTarget.email} removido.`);
      setDeletingTarget(null);
      await load();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Erro ao excluir destino.");
    } finally {
      setDeleting(false);
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[#eef4fa]">
            Destinos Verificados
          </h1>
          <p className="mt-1 text-sm text-[#98aec4]">
            Endereços externos autorizados a receber encaminhamentos do Cloudflare Email Routing.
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

      <form
        onSubmit={handleAdd}
        className="flex flex-col gap-3 rounded-xl border border-[#1e3247] bg-[#0d1824] p-4 sm:flex-row sm:items-end"
      >
        <div className="flex-1">
          <label htmlFor={emailId} className="mb-1.5 block text-xs font-medium text-[#d4e0ec]">
            Adicionar novo destino (dispara verificação por e-mail)
          </label>
          <input
            id={emailId}
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="nome@gmail.com"
            className="w-full rounded-lg border border-[#2b4560] bg-[#071018] px-3 py-2 font-mono text-sm text-[#eef4fa] placeholder-[#607790] focus:border-emerald-500 focus:outline-none"
          />
        </div>
        <button
          type="submit"
          disabled={submitting}
          className="inline-flex items-center justify-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white transition hover:bg-emerald-500 disabled:opacity-60"
        >
          <Plus className="h-4 w-4" aria-hidden="true" />
          {submitting ? "Enviando..." : "Cadastrar destino"}
        </button>
      </form>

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

      <div className="overflow-hidden rounded-xl border border-[#1e3247] bg-[#0d1824]">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[600px] text-left text-sm">
            <caption className="sr-only">Lista de destinos verificados</caption>
            <thead className="border-b border-[#1e3247] bg-[#0a141e] text-xs uppercase tracking-wider text-[#98aec4]">
              <tr>
                <th scope="col" className="px-4 py-3">E-mail de destino</th>
                <th scope="col" className="px-4 py-3">Status</th>
                <th scope="col" className="px-4 py-3">Verificado em</th>
                <th scope="col" className="px-4 py-3 text-right">Ações</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1e3247]">
              {loading && items.length === 0 ? (
                <tr>
                  <td colSpan={4} className="px-4 py-8 text-center text-sm text-[#98aec4]">
                    Carregando destinos...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={4} className="px-4 py-8 text-center text-sm text-[#98aec4]">
                    Nenhum destino cadastrado ainda.
                  </td>
                </tr>
              ) : (
                items.map((item) => (
                  <tr key={item.id} className="transition hover:bg-[#112030]">
                    <td className="px-4 py-3.5 font-mono text-xs text-[#eef4fa]">{item.email}</td>
                    <td className="px-4 py-3.5">
                      <StatusBadge
                        label={item.is_verified ? "Verificado" : "Pendente"}
                        tone={item.is_verified ? "emerald" : "amber"}
                      />
                    </td>
                    <td className="tabular-nums px-4 py-3.5 text-xs text-[#98aec4]">
                      {formatDateTimePtBR(item.verified)}
                    </td>
                    <td className="px-4 py-3.5 text-right">
                      <button
                        type="button"
                        onClick={() => setDeletingTarget(item)}
                        aria-label={`Remover ${item.email}`}
                        className="rounded-lg border border-rose-500/30 p-1.5 text-rose-300 transition hover:bg-rose-500/15"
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
        open={Boolean(deletingTarget)}
        title="Remover destino"
        description={`Remover ${deletingTarget?.email || ""} impedirá novos encaminhamentos para esse endereço até nova verificação.`}
        confirmLabel="Remover destino"
        destructive
        loading={deleting}
        onConfirm={handleDeleteConfirm}
        onCancel={() => setDeletingTarget(null)}
      />
    </div>
  );
}
