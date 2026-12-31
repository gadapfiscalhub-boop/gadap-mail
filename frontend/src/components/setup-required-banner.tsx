import { ShieldAlert } from "lucide-react";

import { CLOUDFLARE_ZONE_ID, GADAP_DOMAIN } from "@/lib/config";

export function SetupRequiredBanner() {
  return (
    <div className="mx-auto max-w-2xl rounded-xl border border-amber-500/30 bg-amber-500/10 p-6 text-[#eef4fa]">
      <div className="flex items-start gap-3">
        <ShieldAlert className="mt-0.5 h-6 w-6 shrink-0 text-amber-300" aria-hidden="true" />
        <div className="space-y-3">
          <h2 className="text-lg font-semibold text-amber-200">
            Configuração de Ambiente Pendente
          </h2>
          <p className="text-sm leading-relaxed text-[#d4e0ec]">
            O painel GADAP Mail (<span className="font-mono">{GADAP_DOMAIN}</span>, Zone ID{" "}
            <span className="font-mono">{CLOUDFLARE_ZONE_ID}</span>) está pronto, mas as variáveis
            públicas do Supabase ainda não foram preenchidas em{" "}
            <code className="rounded bg-[#071018] px-1.5 py-0.5 font-mono text-xs text-emerald-300">
              frontend/.env.local
            </code>
            .
          </p>
          <pre className="overflow-x-auto rounded-lg border border-[#2b4560] bg-[#071018] p-3 font-mono text-xs text-[#b9c9da]">
{`NEXT_PUBLIC_SUPABASE_URL=https://<project-ref>.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=<publishable-or-anon-key>
NEXT_PUBLIC_GADAP_DOMAIN=gadap.com.br
NEXT_PUBLIC_CLOUDFLARE_ZONE_ID=ffef134c75fa1a719ad0eeefc047d937
FASTAPI_INTERNAL_URL=http://127.0.0.1:8000`}
          </pre>
          <p className="text-xs text-[#98aec4]">
            Nunca coloque o token da Cloudflare API ou a chave privilegiada do servidor Supabase no
            frontend. Eles pertencem exclusivamente a{" "}
            <code className="font-mono">backend/.env</code>.
          </p>
        </div>
      </div>
    </div>
  );
}
