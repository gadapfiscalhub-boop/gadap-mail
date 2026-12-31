const encoder = new TextEncoder();

function toHex(buffer: ArrayBuffer): string {
	const bytes = new Uint8Array(buffer);
	let out = "";
	for (const b of bytes) {
		out += b.toString(16).padStart(2, "0");
	}
	return out;
}

export async function sha256Hex(data: ArrayBuffer | Uint8Array): Promise<string> {
	const bytes = data instanceof Uint8Array ? data : new Uint8Array(data);
	const copy = new Uint8Array(bytes.byteLength);
	copy.set(bytes);
	const digest = await crypto.subtle.digest("SHA-256", copy);
	return toHex(digest);
}

export async function signHmacSha256(
	secret: string,
	timestamp: string,
	payload: string,
): Promise<string> {
	const keyData = encoder.encode(secret);
	const key = await crypto.subtle.importKey(
		"raw",
		keyData,
		{ name: "HMAC", hash: "SHA-256" },
		false,
		["sign"],
	);
	const signedInput = encoder.encode(`${timestamp}.${payload}`);
	const signature = await crypto.subtle.sign("HMAC", key, signedInput);
	return toHex(signature);
}

export async function verifyHmacSha256(
	secret: string,
	timestamp: string,
	signatureHex: string,
	payload: string,
	maxSkewSeconds = 300,
): Promise<boolean> {
	if (!secret || !timestamp || !signatureHex) {
		return false;
	}
	const ts = Number.parseInt(timestamp, 10);
	if (!Number.isFinite(ts)) {
		return false;
	}
	const nowSec = Math.floor(Date.now() / 1000);
	if (Math.abs(nowSec - ts) > maxSkewSeconds) {
		return false;
	}
	const expected = await signHmacSha256(secret, timestamp, payload);
	if (expected.length !== signatureHex.length) {
		return false;
	}
	// Comparação em tempo constante
	let diff = 0;
	const norm = signatureHex.toLowerCase();
	for (let i = 0; i < expected.length; i += 1) {
		diff |= expected.charCodeAt(i) ^ norm.charCodeAt(i);
	}
	return diff === 0;
}
