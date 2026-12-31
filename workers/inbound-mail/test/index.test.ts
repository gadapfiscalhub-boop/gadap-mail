import { exports } from "cloudflare:workers";
import { describe, expect, it, vi } from "vite-plus/test";

import { sha256Hex, signHmacSha256, verifyHmacSha256 } from "../src/hmac.ts";
import { processInboundEmail } from "../src/index.ts";
import { parseRawEmail, sanitizeFilename } from "../src/mime.ts";

describe("GADAP Mail Inbound Worker", () => {
	it("responde /health sem expor segredos", async () => {
		const response = await exports.default.fetch("https://example.com/health");
		expect(response.status).toBe(200);
		const body = (await response.json()) as Record<string, unknown>;
		expect(body.status).toBe("ok");
		expect(body.worker).toBe("gadap-inbound-mail");
		expect(body.phase).toBe("phase-2-model-2");
		expect(JSON.stringify(body)).not.toContain("HMAC_SECRET");
	});

	it("bloqueia /internal/attachments sem assinatura HMAC válida", async () => {
		const response = await exports.default.fetch(
			"https://example.com/internal/attachments?key=mailboxes/contato@gadap.com.br/2026/12/id/doc.pdf",
		);
		expect(response.status).toBe(401);
	});

	it("assina e valida HMAC-SHA256 com proteção anti-replay", async () => {
		const secret = "test_hmac_secret_123456789";
		const ts = String(Math.floor(Date.now() / 1000));
		const body = '{"ok":true}';
		const sig = await signHmacSha256(secret, ts, body);

		expect(await verifyHmacSha256(secret, ts, sig, body)).toBe(true);
		expect(await verifyHmacSha256(secret, ts, sig, '{"ok":false}')).toBe(false);
		expect(await verifyHmacSha256(secret, String(Number(ts) - 600), sig, body)).toBe(false);
	});

	it("sanitiza nomes de anexos e parseia MIME com headers de thread", async () => {
		expect(sanitizeFilename("../../evil/doc?.pdf")).toBe("evil_doc_.pdf");

		const rawMime = [
			"From: Cliente <cliente@exemplo.com.br>",
			"To: contato@gadap.com.br",
			"Subject: Re: Proposta GADAP",
			"Message-ID: <msg-2@exemplo.com.br>",
			"In-Reply-To: <msg-1@gadap.com.br>",
			"References: <msg-0@gadap.com.br> <msg-1@gadap.com.br>",
			"MIME-Version: 1.0",
			'Content-Type: text/plain; charset="utf-8"',
			"",
			"Corpo da mensagem de teste.",
		].join("\r\n");

		const headers = new Headers({
			"authentication-results": "cloudflare.net; spf=pass; dkim=pass; dmarc=pass",
		});
		const parsed = await parseRawEmail(
			new TextEncoder().encode(rawMime).buffer,
			"cliente@exemplo.com.br",
			"contato@gadap.com.br",
			headers,
		);

		expect(parsed.messageId).toBe("<msg-2@exemplo.com.br>");
		expect(parsed.inReplyTo).toBe("<msg-1@gadap.com.br>");
		expect(parsed.references).toEqual(["<msg-0@gadap.com.br>", "<msg-1@gadap.com.br>"]);
		expect(parsed.authResults.spf).toBe("pass");
		expect(parsed.authResults.dkim).toBe("pass");
		expect(parsed.authResults.dmarc).toBe("pass");
		expect(parsed.text).toContain("Corpo da mensagem de teste.");
	});

	it("processa e-mail com anexo, salva no R2 e envia payload assinado via HMAC", async () => {
		const storedObjects = new Map<string, Uint8Array>();
		const mockBucket = {
			put: vi.fn(async (key: string, value: Uint8Array) => {
				storedObjects.set(key, value);
			}),
		} as unknown as R2Bucket;

		let capturedHeaders: Headers | null = null;
		let capturedBody = "";
		const mockFetch = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
			capturedHeaders = new Headers(init?.headers);
			capturedBody = String(init?.body || "");
			return new Response(JSON.stringify({ hybrid_forward_to: "backup@gmail.com" }), {
				status: 201,
				headers: { "Content-Type": "application/json" },
			});
		});

		const rawMime = [
			"From: Origem <origem@exemplo.com>",
			"To: contato@gadap.com.br",
			"Subject: Contrato Anexo",
			"Message-ID: <msg-att-1@exemplo.com>",
			"MIME-Version: 1.0",
			'Content-Type: multipart/mixed; boundary="b123"',
			"",
			"--b123",
			'Content-Type: text/plain; charset="utf-8"',
			"",
			"Segue contrato em anexo.",
			"--b123",
			'Content-Type: text/plain; name="contrato.txt"',
			'Content-Disposition: attachment; filename="contrato.txt"',
			"Content-Transfer-Encoding: base64",
			"",
			btoa("conteudo-do-contrato"),
			"--b123--",
		].join("\r\n");

		const rawBytes = new TextEncoder().encode(rawMime);
		const forwardMock = vi.fn(async () => {});
		const mockMessage = {
			from: "origem@exemplo.com",
			to: "contato@gadap.com.br",
			headers: new Headers(),
			raw: new Response(rawBytes).body!,
			rawSize: rawBytes.byteLength,
			forward: forwardMock,
			setReject: vi.fn(),
			reply: vi.fn(),
		} as unknown as ForwardableEmailMessage;

		const secret = "worker_secret_abcdef_123456";
		const result = await processInboundEmail(mockMessage, {
			bucket: mockBucket,
			ingestUrl: "https://api.gadap.com.br/api/v1/internal/inbound-ingest",
			hmacSecret: secret,
			maxAttachmentBytes: 1024 * 1024,
			fetchImpl: mockFetch,
		});

		expect(result.status).toBe(201);
		expect(result.attachmentsStored).toBe(1);
		expect(result.forwardedTo).toBe("backup@gmail.com");
		expect(storedObjects.size).toBe(1);
		expect(forwardMock).toHaveBeenCalledWith("backup@gmail.com");
		expect(capturedHeaders).not.toBeNull();

		const ts = capturedHeaders!.get("X-GADAP-Timestamp")!;
		const sig = capturedHeaders!.get("X-GADAP-Signature")!;
		expect(await verifyHmacSha256(secret, ts, sig, capturedBody)).toBe(true);

		const parsedPayload = JSON.parse(capturedBody) as {
			attachments: Array<{ sha256: string; filename: string }>;
		};
		expect(parsedPayload.attachments[0]?.filename).toBe("contrato.txt");
		expect(parsedPayload.attachments[0]?.sha256).toBe(
			await sha256Hex(new TextEncoder().encode("conteudo-do-contrato")),
		);
	});
});
