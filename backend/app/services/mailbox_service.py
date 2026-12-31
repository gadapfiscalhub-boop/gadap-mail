from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Any

from app.clients.supabase_admin import SupabaseAdminClient
from app.core.security import AuthenticatedAdmin
from app.schemas.mailbox import (
    AttachmentResponse,
    InboundIngestPayload,
    InboundIngestResponse,
    MailboxCreateRequest,
    MailboxMemberRequest,
    MailboxMemberResponse,
    MailboxResponse,
    MailboxUpdateRequest,
    MailFolder,
    MessageResponse,
    ThreadDetailResponse,
    ThreadSummaryResponse,
    ThreadUpdateRequest,
)
from app.services.html_sanitizer import sanitize_email_html

_PREFIX_RE = re.compile(r"^\s*((re|fwd?|enc|res)\s*:\s*)+", re.IGNORECASE)


def normalize_subject(subject: str) -> str:
    cleaned = _PREFIX_RE.sub("", subject or "").strip().lower()
    return cleaned or "(sem assunto)"


def make_snippet(text: str, html_str: str) -> str:
    source = (text or "").strip()
    if not source and html_str:
        source = re.sub(r"<[^>]+>", " ", html_str)
    collapsed = re.sub(r"\s+", " ", source).strip()
    return collapsed[:180]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class MailboxService:
    """Serviço Fase 2 para caixas postais, membros, threads, mensagens e anexos.

    Usa Supabase REST via service_role quando configurado e mantém fallback
    em memória completo para desenvolvimento/testes determinísticos.
    """

    def __init__(self, supabase: SupabaseAdminClient, domain: str = "gadap.com.br") -> None:
        self._supabase = supabase
        self._domain = domain.lower()

        # Memory fallback store
        self._mailboxes: dict[str, dict[str, Any]] = {}
        self._members: dict[tuple[str, str], dict[str, Any]] = {}
        self._threads: dict[str, dict[str, Any]] = {}
        self._messages: dict[str, dict[str, Any]] = {}
        self._attachments: dict[str, dict[str, Any]] = {}

    @property
    def storage_mode(self) -> str:
        return "supabase" if self._supabase.is_configured else "memory_fallback"

    def _to_mailbox_response(self, row: dict[str, Any]) -> MailboxResponse:
        mid = str(row["id"])
        unread = sum(
            int(t.get("unread_count", 0))
            for t in self._threads.values()
            if str(t.get("mailbox_id")) == mid and t.get("folder") == "inbox"
        )
        return MailboxResponse(
            id=mid,
            alias_id=row.get("alias_id"),
            local_part=row["local_part"],
            address=row.get("address") or f"{row['local_part']}@{self._domain}",
            display_name=row["display_name"],
            quota_mb=int(row.get("quota_mb", 1024)),
            hybrid_forward_to=row.get("hybrid_forward_to"),
            is_active=bool(row.get("is_active", True)),
            unread_count=unread,
            created_at=row.get("created_at"),
        )

    # ---- Mailboxes ----
    async def list_mailboxes(self, actor: AuthenticatedAdmin) -> list[MailboxResponse]:
        if self._supabase.is_configured:
            rows = await self._supabase.select_rows("mailboxes", {"select": "*", "order": "local_part.asc"})
            if actor.role in ("super_admin", "admin", "auditor"):
                return [self._to_mailbox_response(r) for r in rows]
            member_rows = await self._supabase.select_rows(
                "mailbox_members",
                {"select": "mailbox_id", "user_id": f"eq.{actor.user_id}"},
            )
            allowed_ids = {str(m["mailbox_id"]) for m in member_rows}
            return [self._to_mailbox_response(r) for r in rows if str(r["id"]) in allowed_ids]

        items = sorted(self._mailboxes.values(), key=lambda r: r["local_part"])
        return [self._to_mailbox_response(r) for r in items]

    async def get_mailbox(self, mailbox_id: str) -> MailboxResponse | None:
        if self._supabase.is_configured:
            rows = await self._supabase.select_rows("mailboxes", {"select": "*", "id": f"eq.{mailbox_id}", "limit": "1"})
            return self._to_mailbox_response(rows[0]) if rows else None
        row = self._mailboxes.get(mailbox_id)
        return self._to_mailbox_response(row) if row else None

    async def get_mailbox_by_address(self, address: str) -> MailboxResponse | None:
        local_part = address.lower().split("@", 1)[0]
        if self._supabase.is_configured:
            rows = await self._supabase.select_rows(
                "mailboxes", {"select": "*", "local_part": f"eq.{local_part}", "limit": "1"}
            )
            return self._to_mailbox_response(rows[0]) if rows else None
        for row in self._mailboxes.values():
            if row["local_part"] == local_part:
                return self._to_mailbox_response(row)
        return None

    async def create_mailbox(
        self, payload: MailboxCreateRequest, actor: AuthenticatedAdmin
    ) -> MailboxResponse:
        row: dict[str, Any] = {
            "local_part": payload.local_part,
            "display_name": payload.display_name,
            "quota_mb": payload.quota_mb,
            "hybrid_forward_to": payload.hybrid_forward_to,
            "alias_id": payload.alias_id,
            "is_active": True,
            "created_by": actor.user_id,
        }
        if self._supabase.is_configured:
            saved = await self._supabase.insert_row("mailboxes", row)
            if saved:
                await self._supabase.insert_row(
                    "mailbox_members",
                    {
                        "mailbox_id": saved["id"],
                        "user_id": actor.user_id,
                        "member_role": "owner",
                    },
                )
                return self._to_mailbox_response(saved)

        for existing in self._mailboxes.values():
            if existing["local_part"] == payload.local_part:
                raise ValueError(f"Caixa postal '{payload.local_part}@{self._domain}' já existe.")

        mid = str(uuid.uuid4())
        stored = {
            "id": mid,
            **row,
            "address": f"{payload.local_part}@{self._domain}",
            "created_at": _now_iso(),
        }
        self._mailboxes[mid] = stored
        self._members[(mid, actor.user_id)] = {
            "mailbox_id": mid,
            "user_id": actor.user_id,
            "member_role": "owner",
            "created_at": _now_iso(),
        }
        return self._to_mailbox_response(stored)

    async def update_mailbox(
        self, mailbox_id: str, payload: MailboxUpdateRequest
    ) -> MailboxResponse | None:
        patch: dict[str, Any] = {}
        if payload.display_name is not None:
            patch["display_name"] = payload.display_name
        if payload.quota_mb is not None:
            patch["quota_mb"] = payload.quota_mb
        if payload.hybrid_forward_to is not None:
            patch["hybrid_forward_to"] = payload.hybrid_forward_to or None
        if payload.is_active is not None:
            patch["is_active"] = payload.is_active

        if self._supabase.is_configured:
            updated = await self._supabase.update_rows("mailboxes", {"id": f"eq.{mailbox_id}"}, patch)
            return self._to_mailbox_response(updated[0]) if updated else None

        existing = self._mailboxes.get(mailbox_id)
        if not existing:
            return None
        existing.update(patch)
        return self._to_mailbox_response(existing)

    # ---- Members ----
    async def list_members(self, mailbox_id: str) -> list[MailboxMemberResponse]:
        if self._supabase.is_configured:
            rows = await self._supabase.select_rows(
                "mailbox_members",
                {"select": "*", "mailbox_id": f"eq.{mailbox_id}", "order": "created_at.asc"},
            )
            return [MailboxMemberResponse(**r) for r in rows]
        return [
            MailboxMemberResponse(**m)
            for (mid, _uid), m in self._members.items()
            if mid == mailbox_id
        ]

    async def add_member(
        self, mailbox_id: str, payload: MailboxMemberRequest
    ) -> MailboxMemberResponse:
        row = {
            "mailbox_id": mailbox_id,
            "user_id": payload.user_id,
            "member_role": payload.member_role,
        }
        if self._supabase.is_configured:
            saved = await self._supabase.upsert_row("mailbox_members", row, on_conflict="mailbox_id,user_id")
            if saved:
                return MailboxMemberResponse(**saved)
        stored = {**row, "created_at": _now_iso()}
        self._members[(mailbox_id, payload.user_id)] = stored
        return MailboxMemberResponse(**stored)

    async def remove_member(self, mailbox_id: str, user_id: str) -> bool:
        if self._supabase.is_configured:
            return await self._supabase.delete_rows(
                "mailbox_members",
                {"mailbox_id": f"eq.{mailbox_id}", "user_id": f"eq.{user_id}"},
            )
        return self._members.pop((mailbox_id, user_id), None) is not None

    # ---- Inbound Ingest (idempotente + threading + sanitização XSS) ----
    async def ingest_inbound(self, payload: InboundIngestPayload) -> InboundIngestResponse:
        mailbox = await self.get_mailbox_by_address(payload.envelope_to)
        if not mailbox:
            # Auto-cria caixa postal no primeiro recebimento caso o Worker já esteja roteando o alias
            local_part = payload.envelope_to.split("@", 1)[0]
            sys_actor = AuthenticatedAdmin(
                user_id="00000000-0000-0000-0000-000000000000",
                email="system@gadap.com.br",
                aal="aal2",
                role="super_admin",
            )
            mailbox = await self.create_mailbox(
                MailboxCreateRequest(local_part=local_part, display_name=local_part.title()),
                sys_actor,
            )

        # Idempotência por (mailbox_id, message_id)
        existing_msg = await self._find_message_by_msgid(mailbox.id, payload.message_id)
        if existing_msg:
            return InboundIngestResponse(
                status="duplicate",
                mailbox_id=mailbox.id,
                thread_id=str(existing_msg["thread_id"]),
                message_db_id=str(existing_msg["id"]),
                hybrid_forward_to=mailbox.hybrid_forward_to,
            )

        norm_subj = normalize_subject(payload.subject)
        thread_id = await self._resolve_thread_id(
            mailbox_id=mailbox.id,
            in_reply_to=payload.in_reply_to,
            references_ids=payload.references_ids,
            normalized_subj=norm_subj,
        )

        received_at = payload.received_at or _now_iso()
        sanitized_html = sanitize_email_html(payload.body_html)
        snippet = make_snippet(payload.body_text, sanitized_html)

        if thread_id is None:
            thread_row = {
                "mailbox_id": mailbox.id,
                "subject": payload.subject or "(Sem assunto)",
                "normalized_subject": norm_subj,
                "snippet": snippet,
                "folder": "inbox",
                "unread_count": 1,
                "message_count": 1,
                "last_message_at": received_at,
            }
            thread_id = await self._insert_thread(thread_row)
        else:
            await self._bump_thread(
                thread_id=thread_id,
                snippet=snippet,
                last_message_at=received_at,
                increment_unread=True,
                move_to_inbox=True,
            )

        msg_row = {
            "thread_id": thread_id,
            "mailbox_id": mailbox.id,
            "direction": "inbound",
            "from_address": payload.envelope_from,
            "from_name": payload.from_name,
            "to_addresses": payload.to_addresses or [payload.envelope_to],
            "cc_addresses": payload.cc_addresses,
            "bcc_addresses": [],
            "reply_to": payload.reply_to,
            "subject": payload.subject or "(Sem assunto)",
            "message_id": payload.message_id,
            "in_reply_to": payload.in_reply_to,
            "references_ids": payload.references_ids,
            "body_text": payload.body_text,
            "body_html_sanitized": sanitized_html,
            "raw_size_bytes": payload.raw_size_bytes,
            "is_read": False,
            "delivery_status": "received",
            "auth_results": payload.auth_results,
            "cf_metadata": payload.cf_metadata,
            "sent_or_received_at": received_at,
        }
        msg_db_id = await self._insert_message(msg_row)

        for att in payload.attachments:
            await self._insert_attachment(
                {
                    "message_id": msg_db_id,
                    "mailbox_id": mailbox.id,
                    "r2_key": att.r2_key,
                    "filename": att.filename,
                    "content_type": att.content_type,
                    "size_bytes": att.size_bytes,
                    "sha256": att.sha256,
                }
            )

        return InboundIngestResponse(
            status="ingested",
            mailbox_id=mailbox.id,
            thread_id=thread_id,
            message_db_id=msg_db_id,
            hybrid_forward_to=mailbox.hybrid_forward_to,
        )

    # ---- Outbound persistence ----
    async def record_outbound_message(
        self,
        *,
        mailbox: MailboxResponse,
        to: list[str],
        cc: list[str],
        bcc: list[str],
        subject: str,
        text: str,
        html: str,
        message_id: str,
        delivery_status: str,
        thread_id: str | None = None,
        in_reply_to: str | None = None,
        references_ids: list[str] | None = None,
    ) -> tuple[str, str]:
        sent_at = _now_iso()
        sanitized_html = sanitize_email_html(html)
        snippet = make_snippet(text, sanitized_html)

        if thread_id is None:
            thread_id = await self._insert_thread(
                {
                    "mailbox_id": mailbox.id,
                    "subject": subject,
                    "normalized_subject": normalize_subject(subject),
                    "snippet": snippet,
                    "folder": "sent",
                    "unread_count": 0,
                    "message_count": 1,
                    "last_message_at": sent_at,
                }
            )
        else:
            await self._bump_thread(
                thread_id=thread_id,
                snippet=snippet,
                last_message_at=sent_at,
                increment_unread=False,
                move_to_inbox=False,
            )

        msg_db_id = await self._insert_message(
            {
                "thread_id": thread_id,
                "mailbox_id": mailbox.id,
                "direction": "outbound",
                "from_address": mailbox.address,
                "from_name": mailbox.display_name,
                "to_addresses": to,
                "cc_addresses": cc,
                "bcc_addresses": bcc,
                "reply_to": mailbox.address,
                "subject": subject,
                "message_id": message_id,
                "in_reply_to": in_reply_to,
                "references_ids": references_ids or [],
                "body_text": text,
                "body_html_sanitized": sanitized_html,
                "raw_size_bytes": len(text.encode("utf-8")) + len(sanitized_html.encode("utf-8")),
                "is_read": True,
                "delivery_status": delivery_status,
                "auth_results": {},
                "cf_metadata": {},
                "sent_or_received_at": sent_at,
            }
        )
        return thread_id, msg_db_id

    # ---- Threads & Attachments ----
    async def list_threads(
        self,
        mailbox_id: str,
        *,
        folder: MailFolder = "inbox",
        search: str | None = None,
    ) -> list[ThreadSummaryResponse]:
        if self._supabase.is_configured:
            rows = await self._supabase.select_rows(
                "mail_threads",
                {
                    "select": "*",
                    "mailbox_id": f"eq.{mailbox_id}",
                    "folder": f"eq.{folder}",
                    "order": "last_message_at.desc",
                    "limit": "100",
                },
            )
        else:
            rows = sorted(
                [
                    t
                    for t in self._threads.values()
                    if str(t["mailbox_id"]) == mailbox_id and t["folder"] == folder
                ],
                key=lambda x: x["last_message_at"],
                reverse=True,
            )

        q = (search or "").strip().lower()
        result: list[ThreadSummaryResponse] = []
        for r in rows:
            if q and q not in str(r.get("subject", "")).lower() and q not in str(r.get("snippet", "")).lower():
                continue
            result.append(ThreadSummaryResponse(**r))
        return result

    async def get_thread_detail(self, thread_id: str) -> ThreadDetailResponse | None:
        if self._supabase.is_configured:
            t_rows = await self._supabase.select_rows(
                "mail_threads", {"select": "*", "id": f"eq.{thread_id}", "limit": "1"}
            )
            if not t_rows:
                return None
            m_rows = await self._supabase.select_rows(
                "mail_messages",
                {"select": "*", "thread_id": f"eq.{thread_id}", "order": "sent_or_received_at.asc"},
            )
            a_rows = await self._supabase.select_rows(
                "mail_attachments",
                {"select": "*", "mailbox_id": f"eq.{t_rows[0]['mailbox_id']}"},
            )
            att_by_msg: dict[str, list[AttachmentResponse]] = {}
            for a in a_rows:
                att_by_msg.setdefault(str(a["message_id"]), []).append(AttachmentResponse(**a))
            messages = [
                MessageResponse(**m, attachments=att_by_msg.get(str(m["id"]), []))
                for m in m_rows
            ]
            return ThreadDetailResponse(thread=ThreadSummaryResponse(**t_rows[0]), messages=messages)

        thread = self._threads.get(thread_id)
        if not thread:
            return None
        msgs = sorted(
            [m for m in self._messages.values() if m["thread_id"] == thread_id],
            key=lambda x: x["sent_or_received_at"],
        )
        messages = []
        for m in msgs:
            atts = [
                AttachmentResponse(**a)
                for a in self._attachments.values()
                if a["message_id"] == m["id"]
            ]
            messages.append(MessageResponse(**m, attachments=atts))
        return ThreadDetailResponse(thread=ThreadSummaryResponse(**thread), messages=messages)

    async def update_thread(
        self, thread_id: str, payload: ThreadUpdateRequest
    ) -> ThreadSummaryResponse | None:
        patch: dict[str, Any] = {}
        if payload.folder is not None:
            patch["folder"] = payload.folder
        if payload.is_read is not None:
            patch["unread_count"] = 0 if payload.is_read else 1

        if self._supabase.is_configured:
            rows = await self._supabase.update_rows("mail_threads", {"id": f"eq.{thread_id}"}, patch)
            if not rows:
                return None
            if payload.is_read is not None:
                await self._supabase.update_rows(
                    "mail_messages",
                    {"thread_id": f"eq.{thread_id}"},
                    {"is_read": payload.is_read},
                )
            return ThreadSummaryResponse(**rows[0])

        thread = self._threads.get(thread_id)
        if not thread:
            return None
        thread.update(patch)
        if payload.is_read is not None:
            for m in self._messages.values():
                if m["thread_id"] == thread_id:
                    m["is_read"] = payload.is_read
        return ThreadSummaryResponse(**thread)

    async def get_attachment(self, attachment_id: str) -> AttachmentResponse | None:
        if self._supabase.is_configured:
            rows = await self._supabase.select_rows(
                "mail_attachments", {"select": "*", "id": f"eq.{attachment_id}", "limit": "1"}
            )
            return AttachmentResponse(**rows[0]) if rows else None
        att = self._attachments.get(attachment_id)
        return AttachmentResponse(**att) if att else None

    async def count_stats(self) -> tuple[int, int]:
        if self._supabase.is_configured:
            mbs = await self._supabase.select_rows("mailboxes", {"select": "id"})
            ths = await self._supabase.select_rows(
                "mail_threads", {"select": "id,unread_count", "folder": "eq.inbox", "unread_count": "gt.0"}
            )
            return len(mbs), len(ths)
        unread_threads = sum(
            1
            for t in self._threads.values()
            if t.get("folder") == "inbox" and int(t.get("unread_count", 0)) > 0
        )
        return len(self._mailboxes), unread_threads

    # ---- Private helpers ----
    async def _find_message_by_msgid(self, mailbox_id: str, message_id: str) -> dict[str, Any] | None:
        if self._supabase.is_configured:
            rows = await self._supabase.select_rows(
                "mail_messages",
                {"select": "id,thread_id", "mailbox_id": f"eq.{mailbox_id}", "message_id": f"eq.{message_id}", "limit": "1"},
            )
            return rows[0] if rows else None
        for m in self._messages.values():
            if m["mailbox_id"] == mailbox_id and m["message_id"] == message_id:
                return m
        return None

    async def _resolve_thread_id(
        self,
        *,
        mailbox_id: str,
        in_reply_to: str | None,
        references_ids: list[str],
        normalized_subj: str,
    ) -> str | None:
        candidate_ids = [cid for cid in ([in_reply_to] + list(references_ids)) if cid]
        for cid in candidate_ids:
            ref = await self._find_message_by_msgid(mailbox_id, cid)
            if ref:
                return str(ref["thread_id"])

        # Fallback por assunto normalizado recente na mesma caixa
        if self._supabase.is_configured:
            rows = await self._supabase.select_rows(
                "mail_threads",
                {
                    "select": "id",
                    "mailbox_id": f"eq.{mailbox_id}",
                    "normalized_subject": f"eq.{normalized_subj}",
                    "order": "last_message_at.desc",
                    "limit": "1",
                },
            )
            return str(rows[0]["id"]) if rows else None

        for t in sorted(self._threads.values(), key=lambda x: x["last_message_at"], reverse=True):
            if t["mailbox_id"] == mailbox_id and t["normalized_subject"] == normalized_subj:
                return str(t["id"])
        return None

    async def _insert_thread(self, row: dict[str, Any]) -> str:
        if self._supabase.is_configured:
            saved = await self._supabase.insert_row("mail_threads", row)
            if saved:
                return str(saved["id"])
        tid = str(uuid.uuid4())
        self._threads[tid] = {"id": tid, **row}
        return tid

    async def _bump_thread(
        self,
        *,
        thread_id: str,
        snippet: str,
        last_message_at: str,
        increment_unread: bool,
        move_to_inbox: bool,
    ) -> None:
        if self._supabase.is_configured:
            rows = await self._supabase.select_rows("mail_threads", {"select": "*", "id": f"eq.{thread_id}", "limit": "1"})
            if not rows:
                return
            current = rows[0]
            patch: dict[str, Any] = {
                "snippet": snippet,
                "last_message_at": last_message_at,
                "message_count": int(current.get("message_count", 0)) + 1,
            }
            if increment_unread:
                patch["unread_count"] = int(current.get("unread_count", 0)) + 1
            if move_to_inbox:
                patch["folder"] = "inbox"
            await self._supabase.update_rows("mail_threads", {"id": f"eq.{thread_id}"}, patch)
            return

        current = self._threads.get(thread_id)
        if not current:
            return
        current["snippet"] = snippet
        current["last_message_at"] = last_message_at
        current["message_count"] = int(current.get("message_count", 0)) + 1
        if increment_unread:
            current["unread_count"] = int(current.get("unread_count", 0)) + 1
        if move_to_inbox:
            current["folder"] = "inbox"

    async def _insert_message(self, row: dict[str, Any]) -> str:
        if self._supabase.is_configured:
            saved = await self._supabase.insert_row("mail_messages", row)
            if saved:
                return str(saved["id"])
        mid = str(uuid.uuid4())
        self._messages[mid] = {"id": mid, **row}
        return mid

    async def _insert_attachment(self, row: dict[str, Any]) -> str:
        if self._supabase.is_configured:
            saved = await self._supabase.insert_row("mail_attachments", row)
            if saved:
                return str(saved["id"])
        aid = str(uuid.uuid4())
        self._attachments[aid] = {"id": aid, **row}
        return aid
