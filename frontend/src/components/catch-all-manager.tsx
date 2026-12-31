"use client";

import { useCallback, useEffect, useState } from "react";
import { Ban, RefreshCw, ShieldAlert, ShieldCheck } from "lucide-react";

import { ApiClientError, apiRequest, type CatchAllRule } from "@/lib/api-client";
import { ConfirmDialog } from "./confirm-dialog";
import { StatusBadge } from "./status-badge";

export function CatchAllManager() {
  const [policy, setPolicy] = useState<CatchAllRule | null>(null);
  const [loading, setLoading] = useState(true);
  const [enforcing, setEnforcing] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiRequest<CatchAllRule>("catch-all");
      setPolicy(data);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Erro ao consultar Catch-All.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    apiRequest<CatchAllRule>("catch-all")
      .then((data) => {
        if (active) setPolicy(data);
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof ApiClientError ? err.message : "Erro ao consultar Catch-All.");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleEnforceDrop() {
    setEnforcing(true);
    setError(null);
    setFeedback(null);
    try {
      const updated = await apiRequest<CatchAllRule>("catch-all/enforce-drop", {
        method: "POST",
      });
      setPolicy(updated);
      setFeedback("Política Catch-All atualizada para DROP com sucesso.");
      setConfirmOpen(false);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Erro ao aplicar política DROP.");
    } finally {
      setEnforcing(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[#eef4fa]">
            Política Catch-All
          </h1>
          <p className="mt-1 text-sm text-[#98aec4]">
            Define o destino de e-mails enviados para endereços inexistentes em{" "}
            <span className="font-mono text-[#d4e0ec]">@gadap.com.br</span>.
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

      {policy && !policy.is_drop_enforced ? (
        <div className="flex items-start gap-3 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-200">
          <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
          <div>
            <p className="font-semibold">Atenção: Catch-All não está em modo DROP</p>
            <p className="mt-1 text-xs text-rose-200/85">
              Para reduzir spam e evitar exposição de caixas arbitrárias na Fase 1 (Modelo 1),
              recomenda-se aplicar a política <strong>DROP</strong> imediatamente.
            </p>
          </div>
        </div>
      ) : null}

      <div className="rounded-xl border border-[#1e3247] bg-[#0d1824] p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex items-start gap-3">
            <div
              className={
                policy?.is_drop_enforced
                  ? "flex h-11 w-11 items-center justify-center rounded-xl bg-emerald-500/15 text-emerald-300"
                  : "flex h-11 w-11 items-center justify-center rounded-xl bg-rose-500/15 text-rose-300"
              }
            >
              {policy?.is_drop_enforced ? (
                <ShieldCheck className="h-6 w-6" aria-hidden="true" />
              ) : (
                <Ban className="h-6 w-6" aria-hidden="true" />
              )}
            </div>
            <div>
              <h2 className="text-base font-semibold text-[#eef4fa]">
                {policy?.name || "Regra Catch-All da Zona"}
              </h2>
              <p className="mt-1 text-xs text-[#98aec4]">
                Matcher: <code className="font-mono text-[#d4e0ec]">{`{ "type": "all" }`}</code>
              </p>
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <StatusBadge
                  label={policy?.enabled ? "Habilitada" : "Desabilitada"}
                  tone={policy?.enabled ? "emerald" : "slate"}
                />
                <StatusBadge
                  label={`Ação: ${(policy?.action_type || "unknown").toUpperCase()}`}
                  tone={policy?.is_drop_enforced ? "emerald" : "amber"}
                />
              </div>
              {policy?.action_values?.length ? (
                <p className="mt-3 text-xs text-[#98aec4]">
                  Destino atual:{" "}
                  <span className="font-mono text-[#eef4fa]">{policy.action_values.join(", ")}</span>
                </p>
              ) : null}
            </div>
          </div>

          <button
            type="button"
            onClick={() => setConfirmOpen(true)}
            disabled={loading || enforcing || Boolean(policy?.is_drop_enforced)}
            className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-emerald-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Ban className="h-4 w-4" aria-hidden="true" />
            {policy?.is_drop_enforced ? "Política DROP ativa" : "Aplicar Política Drop"}
          </button>
        </div>
      </div>

      <ConfirmDialog
        open={confirmOpen}
        title="Aplicar política Catch-All DROP"
        description="Qualquer e-mail enviado para endereços @gadap.com.br que não correspondam a um alias ativo será descartado silenciosamente pela Cloudflare. A ação será registrada em audit_logs."
        confirmLabel="Aplicar DROP"
        destructive
        loading={enforcing}
        onConfirm={handleEnforceDrop}
        onCancel={() => setConfirmOpen(false)}
      />
    </div>
  );
}
