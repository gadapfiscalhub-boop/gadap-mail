import { env } from "cloudflare:workers";

import { sha256Hex, signHmacSha256, verifyHmacSha256 } from "./hmac.ts";
import { parseRawEmail } from "./mime.ts";

interface StoredAttachmentMeta {
	r2_key: string;
	filename: string;
	content_type: string;
	size_bytes: number;
	sha256: string;
}

interface IngestResponseBody {
	hybrid_forward_to?: string | null;
}

function buildR2Key(recipient: string, filename: string): string {
	const now = new Date();
	const yyyy = String(now.getUTCFullYear());
	const mm = String(now.getUTCMonth() + 1).padStart(2, "0");
	const safeRecipient = recipient.toLowerCase().replace(/[^a-z0-9._+-@]/g, "_");
	return `mailboxes/${safeRecipient}/${yyyy}/${mm}/${crypto.randomUUID()}/${filename}`;
}

export interface InboundDeps {
	bucket: R2Bucket;
	ingestUrl: string;
	hmacSecret: string;
	maxAttachmentBytes: number;
	hybridForwardFallback?: string;
	fetchImpl?: typeof fetch;
}

export async function processInboundEmail(
	message: ForwardableEmailMessage,
	deps: InboundDeps,
): Promise<{ status: number; attachmentsStored: number; forwardedTo: string | null }> {
	// Bufferiza message.raw UMA única vez (ReadableStream single-use no Workers Runtime).
	const rawBuffer = await new Response(message.raw).arrayBuffer();
	const parsed = await parseRawEmail(rawBuffer, message.from, message.to, message.headers);

	const attachmentsMeta: StoredAttachmentMeta[] = [];
	for (const att of parsed.attachments) {
		if (att.sizeBytes > deps.maxAttachmentBytes) {
			console.warn(
				JSON.stringify({
					event: "attachment_skipped_size_limit",
					to: message.to,
					filename: att.filename,
					size_bytes: att.sizeBytes,
					max_bytes: deps.maxAttachmentBytes,
				}),
			);
			continue;
		}
		const r2Key = buildR2Key(message.to, att.filename);
		const sha256 = await sha256Hex(att.bytes);
		await deps.bucket.put(r2Key, att.bytes, {
			httpMetadata: { contentType: att.contentType },
			customMetadata: {
				filename: att.filename,
				sha256,
				recipient: message.to.toLowerCase(),
			},
		});
		attachmentsMeta.push({
			r2_key: r2Key,
			filename: att.filename,
			content_type: att.contentType,
			size_bytes: att.sizeBytes,
			sha256,
		});
	}

	const payload = {
		envelope_from: message.from.toLowerCase(),
		envelope_to: message.to.toLowerCase(),
		message_id: parsed.messageId,
		in_reply_to: parsed.inReplyTo,
		references_ids: parsed.references,
		from_name: parsed.fromName,
		to_addresses: parsed.toAddresses,
		cc_addresses: parsed.ccAddresses,
		reply_to: parsed.replyTo,
		subject: parsed.subject,
		body_text: parsed.text,
		body_html: parsed.html,
		raw_size_bytes: message.rawSize,
		received_at: parsed.dateIso,
		auth_results: parsed.authResults,
		attachments: attachmentsMeta,
		cf_metadata: {
			worker: "gadap-inbound-mail",
			has_attachments: attachmentsMeta.length > 0,
		},
	};

	const bodyText = JSON.stringify(payload);
	const timestamp = String(Math.floor(Date.now() / 1000));
	const signature = await signHmacSha256(deps.hmacSecret, timestamp, bodyText);
	const doFetch = deps.fetchImpl ?? fetch;

	const ingestResp = await doFetch(deps.ingestUrl, {
		method: "POST",
		headers: {
			"Content-Type": "application/json",
			"X-GADAP-Timestamp": timestamp,
			"X-GADAP-Signature": signature,
		},
		body: bodyText,
	});

	if (!ingestResp.ok) {
		console.error(
			JSON.stringify({
				event: "inbound_ingest_failed",
				to: message.to,
				status: ingestResp.status,
				message_id: parsed.messageId,
			}),
		);
		if (deps.hybridForwardFallback) {
			try {
				await message.forward(deps.hybridForwardFallback);
			} catch (err) {
				console.error(
					JSON.stringify({
						event: "hybrid_forward_fallback_failed",
						error: err instanceof Error ? err.message : "unknown",
					}),
				);
			}
		}
		if (ingestResp.status >= 400 && ingestResp.status < 500) {
			message.setReject(`Inbound message rejected (${ingestResp.status})`);
		}
		return { status: ingestResp.status, attachmentsStored: attachmentsMeta.length, forwardedTo: null };
	}

	let forwardTarget: string | null = null;
	try {
		const resJson = (await ingestResp.json()) as IngestResponseBody;
		forwardTarget = resJson.hybrid_forward_to || deps.hybridForwardFallback || null;
	} catch {
		forwardTarget = deps.hybridForwardFallback || null;
	}

	if (forwardTarget) {
		try {
			await message.forward(forwardTarget);
		} catch (err) {
			console.warn(
				JSON.stringify({
					event: "hybrid_forward_failed",
					to: message.to,
					error: err instanceof Error ? err.message : "unknown",
				}),
			);
			forwardTarget = null;
		}
	}

	console.log(
		JSON.stringify({
			event: "inbound_ingested",
			to: message.to,
			message_id: parsed.messageId,
			attachments: attachmentsMeta.length,
			hybrid_forwarded: Boolean(forwardTarget),
		}),
	);

	return {
		status: ingestResp.status,
		attachmentsStored: attachmentsMeta.length,
		forwardedTo: forwardTarget,
	};
}

export default {
	async fetch(request: Request): Promise<Response> {
		const url = new URL(request.url);

		if (request.method === "GET" && url.pathname === "/health") {
			return Response.json({
				status: "ok",
				worker: "gadap-inbound-mail",
				domain: env.GADAP_DOMAIN,
				phase: "phase-2-model-2",
			});
		}

		// Endpoint interno autenticado por HMAC para download seguro de anexos R2 pelo FastAPI
		if (request.method === "GET" && url.pathname === "/internal/attachments") {
			const r2Key = url.searchParams.get("key") || "";
			if (!r2Key || r2Key.includes("..") || !r2Key.startsWith("mailboxes/")) {
				return Response.json({ error: "invalid_key" }, { status: 400 });
			}

			const timestamp = request.headers.get("X-GADAP-Timestamp") || "";
			const signature = request.headers.get("X-GADAP-Signature") || "";
			const secret = env.INBOUND_WORKER_HMAC_SECRET || "";
			const valid = await verifyHmacSha256(secret, timestamp, signature, r2Key);
			if (!valid) {
				return Response.json({ error: "unauthorized" }, { status: 401 });
			}

			const object = await env.ATTACHMENTS_BUCKET.get(r2Key);
			if (!object) {
				return Response.json({ error: "not_found" }, { status: 404 });
			}

			const headers = new Headers();
			headers.set("Content-Type", object.httpMetadata?.contentType || "application/octet-stream");
			headers.set("X-Content-Type-Options", "nosniff");
			headers.set("Cache-Control", "private, no-store");
			return new Response(object.body, { status: 200, headers });
		}

		return Response.json({ error: "not_found" }, { status: 404 });
	},

	async email(message: ForwardableEmailMessage): Promise<void> {
		const maxAttachmentBytes = Number.parseInt(env.MAX_ATTACHMENT_BYTES || "10485760", 10);
		await processInboundEmail(message, {
			bucket: env.ATTACHMENTS_BUCKET,
			ingestUrl: env.FASTAPI_INGEST_URL,
			hmacSecret: env.INBOUND_WORKER_HMAC_SECRET,
			maxAttachmentBytes: Number.isFinite(maxAttachmentBytes) ? maxAttachmentBytes : 10485760,
			hybridForwardFallback: env.HYBRID_FORWARD_FALLBACK || undefined,
		});
	},
} satisfies ExportedHandler;
