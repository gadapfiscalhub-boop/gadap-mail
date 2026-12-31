"use client";

import { useCallback, useEffect, useState } from "react";
import { Check, Copy, RefreshCw, ShieldAlert } from "lucide-react";

import { ApiClientError, apiRequest, type DnsAuditReport } from "@/lib/api-client";
import { formatDateTimePtBR } from "@/lib/utils";
import { StatusBadge } from "./status-badge";

function toneForStatus(status: "healthy" | "warning" | "critical") {
  if (status === "healthy") return "emerald" as const;
  if (status === "warning") return "amber" as const;
  return "rose" as const;
}

function labelForStatus(status: "healthy" | "warning" | "critical") {
  if (status === "healthy") return "Saudável";
  if (status === "warning") return "Atenção";
  return "Crítico";
}

export function DnsAuditPanel() {
  const [report, setReport] = useState<DnsAuditReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  const runAudit = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiRequest<DnsAuditReport>("dns-audit");
      setReport(data);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Erro ao executar auditoria DNS.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    apiRequest<DnsAuditReport>("dns-audit")
      .then((data) => {
        if (active) setReport(data);
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof ApiClientError ? err.message : "Erro ao executar auditoria DNS.");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  async function copyRecommendation(key: string, text: string) {
    await navigator.clipboard.writeText(text);
    setCopiedKey(key);
    setTimeout(() => setCopiedKey(null), 1600);
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[#eef4fa]">Auditoria DNS</h1>
          <p className="mt-1 text-sm text-[#98aec4]">
            Verificação ao vivo de Email Routing, registros MX, unicidade SPF (RFC 7208) e política
            DMARC.
          </p>
        </div>

        <button
          type="button"
          onClick={runAudit}
          disabled={loading}
          className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 px-3.5 py-2 text-sm font-medium text-white transition hover:bg-emerald-500 disabled:opacity-60"
        >
          <RefreshCw className={loading ? "h-4 w-4 animate-spin" : "h-4 w-4"} aria-hidden="true" />
          {loading ? "Auditando..." : "Executar auditoria"}
        </button>
      </div>

      {error ? (
        <div
          role="alert"
          className="flex items-start gap-3 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-200"
        >
          <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
          <span>{error}</span>
        </div>
      ) : null}

      {report ? (
        <>
          {/* Resumo */}
          <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-[#1e3247] bg-[#0d1824] p-5">
            <div>
              <p className="text-xs uppercase tracking-wider text-[#98aec4]">
                Pontuação geral ({report.domain})
              </p>
              <div className="mt-2 flex items-baseline gap-3">
                <span className="tabular-nums text-4xl font-semibold text-[#eef4fa]">
                  {report.score}
                </span>
                <span className="text-sm text-[#7c94ad]">/ 100</span>
                <StatusBadge
                  label={labelForStatus(report.overall_status)}
                  tone={toneForStatus(report.overall_status)}
                />
              </div>
            </div>
            <div className="text-right text-xs text-[#98aec4]">
              <p>Zone ID: <span className="font-mono text-[#d4e0ec]">{report.zone_id}</span></p>
              <p className="mt-1">
                Auditado em: <span className="tabular-nums">{formatDateTimePtBR(report.audited_at)}</span>
              </p>
            </div>
          </div>

          {/* 4 pilares */}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            {report.checks.map((check) => (
              <article
                key={check.key}
                className="flex flex-col gap-3 rounded-xl border border-[#1e3247] bg-[#0d1824] p-5"
              >
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h2 className="text-base font-semibold text-[#eef4fa]">{check.title}</h2>
                    <p className="mt-1 text-xs leading-relaxed text-[#98aec4]">{check.summary}</p>
                  </div>
                  <StatusBadge
                    label={`${check.score}/${check.max_score}`}
                    tone={toneForStatus(check.status)}
                  />
                </div>

                {check.records_found.length > 0 ? (
                  <ul className="space-y-1 rounded-lg border border-[#1e3247] bg-[#071018] p-2.5">
                    {check.records_found.map((rec, idx) => (
                      <li key={idx} className="break-all font-mono text-[11px] text-[#d4e0ec]">
                        {rec}
                      </li>
                    ))}
                  </ul>
                ) : null}

                {check.recommendation ? (
                  <div className="mt-auto rounded-lg border border-amber-500/25 bg-amber-500/10 p-3 text-xs text-amber-100">
                    <div className="flex items-start justify-between gap-2">
                      <p className="leading-relaxed">{check.recommendation}</p>
                      <button
                        type="button"
                        onClick={() => copyRecommendation(check.key, check.recommendation || "")}
                        className="shrink-0 rounded p-1 text-amber-200 hover:bg-amber-500/20"
                        title="Copiar recomendação"
                        aria-label={`Copiar recomendação de ${check.title}`}
                      >
                        {copiedKey === check.key ? (
                          <Check className="h-3.5 w-3.5 text-emerald-300" />
                        ) : (
                          <Copy className="h-3.5 w-3.5" />
                        )}
                      </button>
                    </div>
                  </div>
                ) : null}
              </article>
            ))}
          </div>

          {/* Tabela de registros encontrados */}
          <div className="overflow-hidden rounded-xl border border-[#1e3247] bg-[#0d1824]">
            <div className="border-b border-[#1e3247] px-4 py-3">
              <h2 className="text-sm font-semibold text-[#eef4fa]">
                Registros MX / SPF / DMARC encontrados
              </h2>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[640px] text-left text-sm">
                <caption className="sr-only">Registros DNS relevantes encontrados</caption>
                <thead className="border-b border-[#1e3247] bg-[#0a141e] text-xs uppercase tracking-wider text-[#98aec4]">
                  <tr>
                    <th scope="col" className="px-4 py-2.5">Tipo</th>
                    <th scope="col" className="px-4 py-2.5">Nome</th>
                    <th scope="col" className="px-4 py-2.5">Conteúdo</th>
                    <th scope="col" className="px-4 py-2.5">Prioridade</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#1e3247]">
                  {report.all_relevant_records.length === 0 ? (
                    <tr>
                      <td colSpan={4} className="px-4 py-6 text-center text-xs text-[#98aec4]">
                        Nenhum registro relevante retornado.
                      </td>
                    </tr>
                  ) : (
                    report.all_relevant_records.map((rec, i) => (
                      <tr key={rec.id || i} className="transition hover:bg-[#112030]">
                        <td className="px-4 py-2.5 font-mono text-xs text-emerald-300">
                          {rec.type}
                        </td>
                        <td className="px-4 py-2.5 font-mono text-xs text-[#d4e0ec]">
                          {rec.name}
                        </td>
                        <td className="break-all px-4 py-2.5 font-mono text-xs text-[#eef4fa]">
                          {rec.content}
                        </td>
                        <td className="tabular-nums px-4 py-2.5 font-mono text-xs text-[#98aec4]">
                          {rec.priority ?? "—"}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </>
      ) : loading ? (
        <p className="py-10 text-center text-sm text-[#98aec4]">Executando auditoria DNS...</p>
      ) : null}
    </div>
  );
}
