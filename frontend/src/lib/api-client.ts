export type RoutingMode = "forward" | "drop" | "worker" | "mailbox";
export type AuditOverallStatus = "healthy" | "warning" | "critical";

export interface AliasRule {
  id: string;
  tag: string | null;
  name: string | null;
  alias_email: string | null;
  local_part: string | null;
  routing_mode: RoutingMode;
  destination_emails: string[];
  enabled: boolean;
  priority: number;
}

export interface DestinationAddress {
  id: string;
  tag: string | null;
  email: string;
  verified: string | null;
  is_verified: boolean;
  created: string | null;
  modified: string | null;
}

export interface CatchAllRule {
  id: string | null;
  tag: string | null;
  name: string | null;
  enabled: boolean;
  action_type: "drop" | "forward" | "worker" | "unknown";
  action_values: string[];
  is_drop_enforced: boolean;
}

export interface DnsRecordSummary {
  id: string | null;
  type: string;
  name: string;
  content: string;
  priority: number | null;
  proxied: boolean | null;
  ttl: number | null;
}

export interface DnsCheckItem {
  key: "email_routing_enabled" | "mx_records" | "spf_record" | "dmarc_record" | "dkim_record";
  title: string;
  status: AuditOverallStatus;
  score: number;
  max_score: number;
  summary: string;
  records_found: string[];
  recommendation: string | null;
}

export interface DnsAuditReport {
  domain: string;
  zone_id: string;
  overall_status: AuditOverallStatus;
  score: number;
  audited_at: string;
  checks: DnsCheckItem[];
  all_relevant_records: DnsRecordSummary[];
}

export interface AuditLogEntry {
  id: string;
  actor_user_id: string | null;
  actor_email: string | null;
  actor_aal: string;
  action: string;
  resource_type: string;
  resource_id: string | null;
  request_id: string | null;
  status: "success" | "failure";
  before_state: Record<string, unknown> | null;
  after_state: Record<string, unknown> | null;
  error_message: string | null;
  created_at: string;
}

export interface AuditLogListResponse {
  items: AuditLogEntry[];
  storage_mode: "supabase" | "memory_fallback";
}

export interface DashboardSummary {
  domain: string;
  zone_id: string;
  architecture_phase: string;
  aliases_total: number;
  aliases_enabled: number;
  aliases_worker_mode?: number;
  mailboxes_total?: number;
  unread_threads_total?: number;
  destinations_total: number;
  destinations_verified: number;
  destinations_pending: number;
  catch_all_is_drop: boolean;
  catch_all_action: string;
  dns_overall_status: AuditOverallStatus;
  dns_score: number;
  email_routing_enabled: boolean;
  audit_storage_mode: "supabase" | "memory_fallback";
}

// ---- Fase 2: Caixas Postais, Webmail & Entregabilidade ----
export type MailFolder = "inbox" | "sent" | "archive" | "trash" | "spam";
export type MailboxMemberRole = "owner" | "member" | "readonly";

export interface Mailbox {
  id: string;
  alias_id: string | null;
  local_part: string;
  address: string;
  display_name: string;
  quota_mb: number;
  hybrid_forward_to: string | null;
  is_active: boolean;
  unread_count: number;
  created_at: string | null;
}

export interface MailboxMember {
  mailbox_id: string;
  user_id: string;
  member_role: MailboxMemberRole;
  created_at: string | null;
}

export interface MigrateAliasResponse {
  alias_id: string;
  alias_email: string;
  routing_mode: string;
  worker_name: string;
  mailbox: Mailbox;
}

export interface MailAttachment {
  id: string;
  message_id: string;
  mailbox_id: string;
  r2_key: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
}

export interface MailMessage {
  id: string;
  thread_id: string;
  mailbox_id: string;
  direction: "inbound" | "outbound";
  from_address: string;
  from_name: string | null;
  to_addresses: string[];
  cc_addresses: string[];
  subject: string;
  message_id: string;
  in_reply_to: string | null;
  body_text: string;
  body_html_sanitized: string;
  is_read: boolean;
  delivery_status: string;
  auth_results: { spf?: string | null; dkim?: string | null; dmarc?: string | null };
  attachments: MailAttachment[];
  sent_or_received_at: string;
}

export interface MailThreadSummary {
  id: string;
  mailbox_id: string;
  subject: string;
  snippet: string;
  folder: MailFolder;
  unread_count: number;
  message_count: number;
  last_message_at: string;
}

export interface MailThreadDetail {
  thread: MailThreadSummary;
  messages: MailMessage[];
}

export interface SendEmailResult {
  delivered: string[];
  queued: string[];
  permanent_bounces: string[];
  thread_id: string | null;
  message_db_id: string | null;
}

export interface SuppressionEntry {
  id: string;
  email: string;
  reason: string;
  created_at: string | null;
  expires_at: string | null;
}

export interface DeliverabilitySummary {
  domain: string;
  zone_id: string;
  provider?: string;
  daily_quota: number | null;
  monthly_quota?: number | null;
  quota_unit: string;
  suppressions_count: number;
  dkim_status: AuditOverallStatus;
  dkim_records: string[];
  sending_configured: boolean;
  error_message: string | null;
}

export class ApiClientError extends Error {
  status: number;
  code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const cleanPath = path.startsWith("/") ? path.slice(1) : path;
  const response = await fetch(`/api/backend/${cleanPath}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
    cache: "no-store",
  });

  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }

  if (!response.ok) {
    const obj = (payload && typeof payload === "object" ? payload : {}) as {
      detail?: { code?: string; message?: string } | string;
      error?: string;
    };
    if (typeof obj.detail === "object" && obj.detail) {
      throw new ApiClientError(
        response.status,
        obj.detail.code || "API_ERROR",
        obj.detail.message || `Erro HTTP ${response.status}`
      );
    }
    const msg =
      (typeof obj.detail === "string" && obj.detail) ||
      obj.error ||
      `Erro na requisição (HTTP ${response.status}).`;
    throw new ApiClientError(response.status, "API_ERROR", msg);
  }

  return payload as T;
}
