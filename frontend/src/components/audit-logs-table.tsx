"use client";

import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";

import {
  ApiClientError,
  apiRequest,
  type AuditLogEntry,
  type AuditLogListResponse,
} from "@/lib/api-client";
import { formatDateTimePtBR } from "@/lib/utils";
import { StatusBadge } from "./status-badge";

export function AuditLogsTable() {
  const [items, setItems] = useState<AuditLogEntry[]>([]);
  const [storageMode, setStorageMode] = useState<"supabase" | "memory_fallback">("supabase");
  const [actionFilter, setActionFilter] = useState("");
  const [resourceFilter, setResourceFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [expandedId, setExpandedId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams({ limit: "100" });
      if (actionFilter.trim()) params.set("action", actionFilter.trim());
      if (resourceFilter.trim()) params.set("resource_type", resourceFilter.trim());
      const res = await apiRequest<AuditLogListResponse>(`audit-logs?${params.toString()}`);
      setItems(res.items);
      setStorageMode(res.storage_mode);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Erro ao consultar logs.");
    } finally {
      setLoading(false);
    }
  }, [actionFilter, resourceFilter]);

  useEffect(() => {
    let active = true;
    const params = new URLSearchParams({ limit: "100" });
    if (actionFilter.trim()) params.set("action", actionFilter.trim());
    if (resourceFilter.trim()) params.set("resource_type", resourceFilter.trim());
    apiRequest<AuditLogListResponse>(`audit-logs?${params.toString()}`)
      .then((res) => {
        if (!active) return;
        setItems(res.items);
        setStorageMode(res.storage_mode);
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof ApiClientError ? err.message : "Erro ao consultar logs.");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [actionFilter, resourceFilter]);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[#eef4fa]">
            Logs de Auditoria
          </h1>
          <p className="mt-1 text-sm text-[#98aec4]">
            Registro imutável (append-only) de ações administrativas autenticadas com MFA{" "}
            <code className="font-mono text-[#d4e0ec]">aal2</code>.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <StatusBadge
            label={storageMode === "supabase" ? "Supabase DB" : "Memória (dev)"}
            tone={storageMode === "supabase" ? "emerald" : "amber"}
          />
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

      <div className="flex flex-wrap gap-3">
        <select
          value={resourceFilter}
          onChange={(e) => setResourceFilter(e.target.value)}
          aria-label="Filtrar por tipo de recurso"
          className="rounded-lg border border-[#2b4560] bg-[#0d1824] px-3 py-2 text-sm text-[#eef4fa] focus:border-emerald-500 focus:outline-none"
        >
          <option value="">Todos os recursos</option>
          <option value="mail_alias">mail_alias</option>
          <option value="destination_address">destination_address</option>
          <option value="catch_all_rule">catch_all_rule</option>
          <option value="dns_zone">dns_zone</option>
        </select>

        <input
          type="text"
          value={actionFilter}
          onChange={(e) => setActionFilter(e.target.value)}
          placeholder="Filtrar ação (ex.: alias.create)"
          aria-label="Filtrar por ação"
          className="rounded-lg border border-[#2b4560] bg-[#0d1824] px-3 py-2 font-mono text-sm text-[#eef4fa] placeholder-[#607790] focus:border-emerald-500 focus:outline-none"
        />
      </div>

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
          <table className="w-full min-w-[720px] text-left text-sm">
            <caption className="sr-only">Histórico de auditoria</caption>
            <thead className="border-b border-[#1e3247] bg-[#0a141e] text-xs uppercase tracking-wider text-[#98aec4]">
              <tr>
                <th scope="col" className="px-4 py-3">Data/Hora</th>
                <th scope="col" className="px-4 py-3">Ator</th>
                <th scope="col" className="px-4 py-3">Ação</th>
                <th scope="col" className="px-4 py-3">Recurso</th>
                <th scope="col" className="px-4 py-3">Status</th>
                <th scope="col" className="px-4 py-3 text-right">Detalhes</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1e3247]">
              {loading && items.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-sm text-[#98aec4]">
                    Carregando logs...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-sm text-[#98aec4]">
                    Nenhum evento registrado para os filtros atuais.
                  </td>
                </tr>
              ) : (
                items.map((log) => {
                  const isOpen = expandedId === log.id;
                  return (
                    <tr key={log.id} className="align-top transition hover:bg-[#112030]">
                      <td className="tabular-nums whitespace-nowrap px-4 py-3 text-xs text-[#98aec4]">
                        {formatDateTimePtBR(log.created_at)}
                      </td>
                      <td className="px-4 py-3 text-xs">
                        <p className="text-[#eef4fa]">{log.actor_email || log.actor_user_id || "—"}</p>
                        <p className="font-mono text-[10px] text-emerald-300">{log.actor_aal}</p>
                      </td>
                      <td className="px-4 py-3 font-mono text-xs text-[#eef4fa]">{log.action}</td>
                      <td className="px-4 py-3 text-xs text-[#98aec4]">
                        <span className="font-mono text-[#d4e0ec]">{log.resource_type}</span>
                        {log.resource_id ? (
                          <p className="max-w-[180px] truncate font-mono text-[10px] text-[#7c94ad]">
                            {log.resource_id}
                          </p>
                        ) : null}
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge
                          label={log.status === "success" ? "Sucesso" : "Falha"}
                          tone={log.status === "success" ? "emerald" : "rose"}
                        />
                      </td>
                      <td className="px-4 py-3 text-right">
                        <button
                          type="button"
                          onClick={() => setExpandedId(isOpen ? null : log.id)}
                          className="rounded-lg border border-[#2b4560] px-2.5 py-1 text-xs font-medium text-[#d4e0ec] hover:bg-[#132232]"
                        >
                          {isOpen ? "Ocultar" : "Payload"}
                        </button>
                        {isOpen ? (
                          <pre className="mt-2 max-w-md overflow-x-auto rounded-lg border border-[#1e3247] bg-[#071018] p-2.5 text-left font-mono text-[10px] text-[#b9c9da]">
                            {JSON.stringify(
                              {
                                request_id: log.request_id,
                                error_message: log.error_message,
                                before_state: log.before_state,
                                after_state: log.after_state,
                              },
                              null,
                              2
                            )}
                          </pre>
                        ) : null}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
