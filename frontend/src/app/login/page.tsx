"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useId, useState, type FormEvent } from "react";
import { Lock, ShieldCheck } from "lucide-react";

import { GADAP_DOMAIN, isSupabasePublicConfigured } from "@/lib/config";
import { createClient } from "@/lib/supabase/client";
import { SetupRequiredBanner } from "@/components/setup-required-banner";

function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const nextPath = searchParams.get("next") || "/admin";

  const emailId = useId();
  const passwordId = useId();
  const errorId = useId();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  if (!isSupabasePublicConfigured()) {
    return <SetupRequiredBanner />;
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!email.trim() || !password) {
      setError("Informe seu e-mail institucional e senha.");
      return;
    }

    setLoading(true);
    try {
      const supabase = createClient();
      const { error: signInError } = await supabase.auth.signInWithPassword({
        email: email.trim().toLowerCase(),
        password,
      });

      if (signInError) {
        setError("Credenciais inválidas ou acesso não autorizado.");
        return;
      }

      const { data: aalData } = await supabase.auth.mfa.getAuthenticatorAssuranceLevel();
      if (aalData?.currentLevel === "aal2") {
        router.push(nextPath.startsWith("/admin") ? nextPath : "/admin");
      } else {
        router.push(`/mfa?next=${encodeURIComponent(nextPath)}`);
      }
      router.refresh();
    } catch {
      setError("Erro inesperado ao autenticar. Tente novamente.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="mx-auto w-full max-w-md rounded-2xl border border-[#1e3247] bg-[#0d1824] p-7 shadow-2xl">
      <div className="mb-6 flex items-center gap-3">
        <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-500/30">
          <ShieldCheck className="h-5 w-5" aria-hidden="true" />
        </div>
        <div>
          <h1 className="text-xl font-semibold text-[#eef4fa]">GADAP Mail</h1>
          <p className="text-xs text-[#98aec4]">Acesso administrativo · @{GADAP_DOMAIN}</p>
        </div>
      </div>

      <form onSubmit={handleSubmit} noValidate className="space-y-4">
        <div>
          <label htmlFor={emailId} className="mb-1.5 block text-xs font-medium text-[#d4e0ec]">
            E-mail institucional
          </label>
          <input
            id={emailId}
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder={`admin@${GADAP_DOMAIN}`}
            aria-invalid={Boolean(error)}
            aria-describedby={error ? errorId : undefined}
            className="w-full rounded-lg border border-[#2b4560] bg-[#071018] px-3.5 py-2.5 text-sm text-[#eef4fa] placeholder-[#607790] focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
          />
        </div>

        <div>
          <label htmlFor={passwordId} className="mb-1.5 block text-xs font-medium text-[#d4e0ec]">
            Senha
          </label>
          <input
            id={passwordId}
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="••••••••••••"
            aria-invalid={Boolean(error)}
            aria-describedby={error ? errorId : undefined}
            className="w-full rounded-lg border border-[#2b4560] bg-[#071018] px-3.5 py-2.5 text-sm text-[#eef4fa] placeholder-[#607790] focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
          />
        </div>

        {error ? (
          <p
            id={errorId}
            role="alert"
            className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-200"
          >
            {error}
          </p>
        ) : null}

        <button
          type="submit"
          disabled={loading}
          className="flex w-full items-center justify-center gap-2 rounded-lg bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-emerald-500 disabled:opacity-60"
        >
          <Lock className="h-4 w-4" aria-hidden="true" />
          {loading ? "Validando..." : "Entrar com MFA obrigatório"}
        </button>
      </form>

      <p className="mt-5 text-center text-xs text-[#7c94ad]">
        Acesso protegido por Supabase Auth + MFA TOTP (<code className="font-mono">aal2</code>) e
        RLS restritivo.
      </p>
    </div>
  );
}

export default function LoginPage() {
  return (
    <main className="flex min-h-screen items-center justify-center px-4 py-12">
      <Suspense fallback={<div className="text-sm text-[#98aec4]">Carregando...</div>}>
        <LoginForm />
      </Suspense>
    </main>
  );
}
