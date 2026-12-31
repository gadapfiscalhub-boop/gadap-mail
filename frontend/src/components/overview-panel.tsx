"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  ArrowRight,
  AtSign,
  Ban,
  Globe,
  MailCheck,
  RefreshCw,
  ShieldAlert,
} from "lucide-react";

import { ApiClientError, apiRequest, type DashboardSummary } from "@/lib/api-client";
import { StatusBadge } from "./status-badge";

export function OverviewPanel() {
  const [data, setData] = useState<DashboardSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const summary = await apiRequest<DashboardSummary>("dashboard/summary");
      setData(summary);
    } catch (err) {
      setError(
        err instanceof ApiClientError ? err.message : "Erro ao carregar resumo operacional."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    apiRequest<DashboardSummary>("dashboard/summary")
      .then((summary) => {
        if (active) setData(summary);
      })
      .catch((err) => {
        if (active) {
          setError(
            err instanceof ApiClientError ? err.message : "Erro ao carregar resumo operacional."
          );
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const dnsTone =
    data?.dns_overall_status === "healthy"
      ? "emerald"
      : data?.dns_overall_status === "warning"
        ? "amber"
        : "rose";

  const dnsLabel =
    data?.dns_overall_status === "healthy"
      ? "Saudável"
      : data?.dns_overall_status === "warning"
        ? "Atenção"
        : "Crítico";

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[#eef4fa]">Visão Geral</h1>
          <p className="mt-1 text-sm text-[#98aec4]">
            Estado operacional do Cloudflare Email Routing e conformidade DNS para{" "}
            <span className="font-mono text-[#d4e0ec]">@gadap.com.br</span>.
          </p>
        </div>

        <button
          type="button"
          onClick={load}
          disabled={loading}
          className="inline-flex items-center gap-2 rounded-lg border border-[#2b4560] bg-[#0d1824] px-3.5 py-2 text-sm font-medium text-[#eef4fa] transition hover:bg-[#132232] disabled:opacity-50"
        >
          <RefreshCw className={loading ? "h-4 w-4 animate-spin" : "h-4 w-4"} aria-hidden="true" />
          Atualizar
        </button>
      </div>

      {error ? (
        <div
          role="alert"
          className="flex items-start gap-3 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-200"
        >
          <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
          <div>
            <p className="font-medium">Falha ao consultar API</p>
            <p className="mt-0.5 text-xs text-rose-200/80">{error}</p>
          </div>
        </div>
      ) : null}

      {/* KPIs */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <article className="rounded-xl border border-[#1e3247] bg-[#0d1824] p-5">
          <div className="flex items-center justify-between text-[#98aec4]">
            <span className="text-xs font-medium uppercase tracking-wider">Aliases</span>
            <AtSign className="h-4 w-4 text-emerald-300" aria-hidden="true" />
          </div>
          <p className="tabular-nums mt-3 text-3xl font-semibold text-[#eef4fa]">
            {loading && !data ? "—" : data?.aliases_total ?? 0}
          </p>
          <p className="mt-1 text-xs text-[#98aec4]">
            {loading && !data ? "Carregando..." : `${data?.aliases_enabled ?? 0} ativo(s)`}
          </p>
        </article>

        <article className="rounded-xl border border-[#1e3247] bg-[#0d1824] p-5">
          <div className="flex items-center justify-between text-[#98aec4]">
            <span className="text-xs font-medium uppercase tracking-wider">Destinos</span>
            <MailCheck className="h-4 w-4 text-sky-300" aria-hidden="true" />
          </div>
          <p className="tabular-nums mt-3 text-3xl font-semibold text-[#eef4fa]">
            {loading && !data ? "—" : data?.destinations_verified ?? 0}
          </p>
          <p className="mt-1 text-xs text-[#98aec4]">
            {loading && !data
              ? "Carregando..."
              : `${data?.destinations_pending ?? 0} pendente(s) de verificação`}
          </p>
        </article>

        <article className="rounded-xl border border-[#1e3247] bg-[#0d1824] p-5">
          <div className="flex items-center justify-between text-[#98aec4]">
            <span className="text-xs font-medium uppercase tracking-wider">Catch-All</span>
            <Ban className="h-4 w-4 text-amber-300" aria-hidden="true" />
          </div>
          <div className="mt-3">
            {data ? (
              <StatusBadge
                label={data.catch_all_is_drop ? "DROP ativo" : `Ação: ${data.catch_all_action}`}
                tone={data.catch_all_is_drop ? "emerald" : "rose"}
              />
            ) : (
              <span className="text-sm text-[#98aec4]">—</span>
            )}
          </div>
          <p className="mt-2 text-xs text-[#98aec4]">
            {data?.catch_all_is_drop
              ? "Endereços inexistentes são descartados."
              : "Recomendado aplicar política DROP."}
          </p>
        </article>

        <article className="rounded-xl border border-[#1e3247] bg-[#0d1824] p-5">
          <div className="flex items-center justify-between text-[#98aec4]">
            <span className="text-xs font-medium uppercase tracking-wider">Saúde DNS</span>
            <Globe className="h-4 w-4 text-emerald-300" aria-hidden="true" />
          </div>
          <div className="mt-3 flex items-baseline gap-2.5">
            <span className="tabular-nums text-3xl font-semibold text-[#eef4fa]">
              {loading && !data ? "—" : `${data?.dns_score ?? 0}`}
            </span>
            <span className="text-xs text-[#7c94ad]">/100</span>
            {data ? <StatusBadge label={dnsLabel} tone={dnsTone} /> : null}
          </div>
          <p className="mt-1 text-xs text-[#98aec4]">MX · SPF · DMARC · Email Routing</p>
        </article>
      </div>

      {/* Atalhos rápidos */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <Link
          href="/admin/aliases"
          className="group flex items-center justify-between rounded-xl border border-[#1e3247] bg-[#0d1824] p-5 transition hover:border-emerald-500/40 hover:bg-[#10202f]"
        >
          <div>
            <h2 className="text-base font-semibold text-[#eef4fa]">Gerenciar Aliases @gadap.com.br</h2>
            <p className="mt-1 text-xs text-[#98aec4]">
              Crie, edite, pause ou remova regras literais de encaminhamento e descarte.
            </p>
          </div>
          <ArrowRight className="h-5 w-5 text-[#98aec4] transition group-hover:translate-x-0.5 group-hover:text-emerald-300" />
        </Link>

        <Link
          href="/admin/dns-audit"
          className="group flex items-center justify-between rounded-xl border border-[#1e3247] bg-[#0d1824] p-5 transition hover:border-emerald-500/40 hover:bg-[#10202f]"
        >
          <div>
            <h2 className="text-base font-semibold text-[#eef4fa]">Executar Auditoria MX / SPF / DMARC</h2>
            <p className="mt-1 text-xs text-[#98aec4]">
              Inspecione registros ao vivo na zona Cloudflare e copie recomendações prontas.
            </p>
          </div>
          <ArrowRight className="h-5 w-5 text-[#98aec4] transition group-hover:translate-x-0.5 group-hover:text-emerald-300" />
        </Link>
      </div>

      {data ? (
        <p className="text-xs text-[#7c94ad]">
          Armazenamento de auditoria:{" "}
          <span className="font-mono text-[#98aec4]">{data.audit_storage_mode}</span>
          {" · "}Fase: <span className="font-mono text-[#98aec4]">{data.architecture_phase}</span>
        </p>
      ) : null}
    </div>
  );
}
