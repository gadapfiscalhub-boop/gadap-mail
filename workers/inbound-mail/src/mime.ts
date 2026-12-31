import PostalMime from "postal-mime";

export interface ParsedAuthResults {
	spf: string | null;
	dkim: string | null;
	dmarc: string | null;
	raw: string | null;
}

export interface ParsedAttachment {
	filename: string;
	contentType: string;
	bytes: Uint8Array;
	sizeBytes: number;
}

export interface ParsedInboundEmail {
	messageId: string;
	inReplyTo: string | null;
	references: string[];
	fromAddress: string;
	fromName: string | null;
	toAddresses: string[];
	ccAddresses: string[];
	replyTo: string | null;
	subject: string;
	text: string;
	html: string;
	dateIso: string;
	authResults: ParsedAuthResults;
	attachments: ParsedAttachment[];
}

export function sanitizeFilename(name: string | undefined | null): string {
	const fallback = "attachment.bin";
	if (!name) return fallback;
	const cleaned = name
		.replaceAll("\\", "/")
		.replace(/(^|\/)\.\.(\/|$)/g, "/")
		.replace(/^\/+/, "")
		.replaceAll("/", "_")
		.replace(/[^\w.\-()+ ]+/g, "_")
		.replace(/\s+/g, "_")
		.replace(/^[._]+/, "")
		.slice(0, 120);
	return cleaned || fallback;
}

function parseAuthHeader(rawHeader: string | null): ParsedAuthResults {
	if (!rawHeader) {
		return { spf: null, dkim: null, dmarc: null, raw: null };
	}
	const spfMatch = rawHeader.match(/\bspf=([a-z]+)/i);
	const dkimMatch = rawHeader.match(/\bdkim=([a-z]+)/i);
	const dmarcMatch = rawHeader.match(/\bdmarc=([a-z]+)/i);
	return {
		spf: spfMatch?.[1]?.toLowerCase() ?? null,
		dkim: dkimMatch?.[1]?.toLowerCase() ?? null,
		dmarc: dmarcMatch?.[1]?.toLowerCase() ?? null,
		raw: rawHeader.slice(0, 1024),
	};
}

function parseReferencesHeader(value: string | null): string[] {
	if (!value) return [];
	return value
		.split(/\s+/)
		.map((part) => part.trim())
		.filter((part) => part.length > 0);
}

function toUint8Array(content: ArrayBuffer | Uint8Array | string): Uint8Array {
	if (content instanceof Uint8Array) return content;
	if (typeof content === "string") return new TextEncoder().encode(content);
	return new Uint8Array(content);
}

export async function parseRawEmail(
	rawBuffer: ArrayBuffer,
	envelopeFrom: string,
	envelopeTo: string,
	headers: Headers,
): Promise<ParsedInboundEmail> {
	const parsed = await PostalMime.parse(rawBuffer);

	const messageId =
		parsed.messageId?.trim() ||
		headers.get("message-id")?.trim() ||
		`<${crypto.randomUUID()}@inbound.gadap.com.br>`;

	const inReplyTo = parsed.inReplyTo?.trim() || headers.get("in-reply-to")?.trim() || null;
	const referencesHeader = parsed.references?.trim() || headers.get("references")?.trim() || null;
	const references = parseReferencesHeader(referencesHeader);

	const toAddresses = (parsed.to ?? [])
		.map((addr) => addr.address?.toLowerCase())
		.filter((addr): addr is string => Boolean(addr));
	if (toAddresses.length === 0 && envelopeTo) {
		toAddresses.push(envelopeTo.toLowerCase());
	}

	const ccAddresses = (parsed.cc ?? [])
		.map((addr) => addr.address?.toLowerCase())
		.filter((addr): addr is string => Boolean(addr));

	const replyTo = parsed.replyTo?.[0]?.address?.toLowerCase() ?? null;
	const authHeader = headers.get("authentication-results");

	const attachments: ParsedAttachment[] = (parsed.attachments ?? []).map((att) => {
		const bytes = toUint8Array(att.content);
		return {
			filename: sanitizeFilename(att.filename),
			contentType: att.mimeType || "application/octet-stream",
			bytes,
			sizeBytes: bytes.byteLength,
		};
	});

	let dateIso = new Date().toISOString();
	if (parsed.date) {
		const parsedDate = new Date(parsed.date);
		if (!Number.isNaN(parsedDate.getTime())) {
			dateIso = parsedDate.toISOString();
		}
	}

	return {
		messageId,
		inReplyTo,
		references,
		fromAddress: envelopeFrom.toLowerCase(),
		fromName: parsed.from?.name || null,
		toAddresses,
		ccAddresses,
		replyTo,
		subject: parsed.subject?.trim() || "(Sem assunto)",
		text: parsed.text || "",
		html: parsed.html || "",
		dateIso,
		authResults: parseAuthHeader(authHeader),
		attachments,
	};
}
