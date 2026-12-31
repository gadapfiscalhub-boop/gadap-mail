import { bindings, defineConfig } from "cf/config";
import * as entrypoint from "./src/index.ts" with { type: "cf-worker" };

export default defineConfig({
	worker: {
		name: "gadap-inbound-mail",
		compatibilityDate: "2026-12-29",
		entrypoint,
		observability: {
			enabled: true,
			logs: { enabled: true },
			traces: { enabled: true, headSamplingRate: 0.05 },
			issues: { enabled: true },
		},
		env: {
			ATTACHMENTS_BUCKET: bindings.r2({
				name: "gadap-mail-attachments",
			}),
			EMAIL: bindings.sendEmail(),
			GADAP_DOMAIN: bindings.text("gadap.com.br"),
			MAX_ATTACHMENT_BYTES: bindings.text("10485760"),
			FASTAPI_INGEST_URL: bindings.text("https://api.gadap.com.br/api/v1/internal/inbound-ingest"),
			HYBRID_FORWARD_FALLBACK: bindings.text(""),
			INBOUND_WORKER_HMAC_SECRET: bindings.secret(),
		},
	},
});
