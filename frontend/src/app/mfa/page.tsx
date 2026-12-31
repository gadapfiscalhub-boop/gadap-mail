"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useId, useState, type FormEvent } from "react";
import { Check, Copy, KeyRound, ShieldCheck } from "lucide-react";

import { isSupabasePublicConfigured } from "@/lib/config";
import { createClient } from "@/lib/supabase/client";
import { SetupRequiredBanner } from "@/components/setup-required-banner";

interface TotpEnrollment {
  factorId: string;
  qrCodeSvg: string;
  secret: string;
}

function MfaFlow() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const nextPath = searchParams.get("next") || "/admin";
  const codeId = useId();
  const errorId = useId();

  const configured = isSupabasePublicConfigured();
  const [initializing, setInitializing] = useState(configured);
  const [factorId, setFactorId] = useState<string | null>(null);
  const [enrollment, setEnrollment] = useState<TotpEnrollment | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [verifying, setVerifying] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!configured) {
      return;
    }

    let cancelled = false;
    async function loadFactorState() {
      try {
        const supabase = createClient();
        const {
          data: { user },
        } = await supabase.auth.getUser();

        if (!user) {
          router.replace("/login");
          return;
        }

        const { data: aalData } = await supabase.auth.mfa.getAuthenticatorAssuranceLevel();
        if (aalData?.currentLevel === "aal2") {
          router.replace(nextPath.startsWith("/admin") ? nextPath : "/admin");
          return;
        }

        const { data: factorsData, error: listErr } = await supabase.auth.mfa.listFactors();
        if (listErr) {
          if (!cancelled) setError("Não foi possível consultar fatores MFA.");
          return;
        }

        const verifiedTotp = factorsData?.totp?.find((f) => f.status === "verified");
        if (verifiedTotp) {
          if (!cancelled) setFactorId(verifiedTotp.id);
          return;
        }

        // Primeiro acesso: inicia enroll TOTP automaticamente
        const { data: enrollData, error: enrollErr } = await supabase.auth.mfa.enroll({
          factorType: "totp",
          friendlyName: "GADAP Mail Admin Authenticator",
        });

        if (enrollErr || !enrollData) {
          if (!cancelled) {
            setError("Falha ao iniciar cadastro de MFA TOTP. Verifique as configurações do Supabase.");
          }
          return;
        }

        if (!cancelled) {
          setFactorId(enrollData.id);
          setEnrollment({
            factorId: enrollData.id,
            qrCodeSvg: enrollData.totp.qr_code,
            secret: enrollData.totp.secret,
          });
        }
      } finally {
        if (!cancelled) setInitializing(false);
      }
    }

    loadFactorState();
    return () => {
      cancelled = true;
    };
  }, [configured, nextPath, router]);

  if (!configured) {
    return <SetupRequiredBanner />;
  }

  async function handleCopySecret() {
    if (!enrollment?.secret) return;
    await navigator.clipboard.writeText(enrollment.secret);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  }

  async function handleVerify(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const cleaned = code.replace(/\D/g, "");
    if (!factorId || cleaned.length !== 6) {
      setError("Informe o código TOTP de 6 dígitos gerado pelo seu aplicativo autenticador.");
      return;
    }

    setVerifying(true);
    try {
      const supabase = createClient();
      const { error: verifyErr } = await supabase.auth.mfa.challengeAndVerify({
        factorId,
        code: cleaned,
      });

      if (verifyErr) {
        setError("Código inválido ou expirado. Tente o próximo código do autenticador.");
        return;
      }

      router.replace(nextPath.startsWith("/admin") ? nextPath : "/admin");
      router.refresh();
    } catch {
      setError("Erro inesperado ao validar código MFA.");
    } finally {
      setVerifying(false);
    }
  }

  return (
    <div className="mx-auto w-full max-w-md rounded-2xl border border-[#1e3247] bg-[#0d1824] p-7 shadow-2xl">
      <div className="mb-6 flex items-center gap-3">
        <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-500/30">
          <KeyRound className="h-5 w-5" aria-hidden="true" />
        </div>
        <div>
          <h1 className="text-xl font-semibold text-[#eef4fa]">Verificação MFA (AAL2)</h1>
          <p className="text-xs text-[#98aec4]">
            {enrollment
              ? "Configure seu aplicativo autenticador (TOTP)"
              : "Confirme o código de 6 dígitos para acessar o painel"}
          </p>
        </div>
      </div>

      {initializing ? (
        <p className="py-6 text-center text-sm text-[#98aec4]">Verificando status do MFA...</p>
      ) : (
        <form onSubmit={handleVerify} noValidate className="space-y-5">
          {enrollment ? (
            <div className="space-y-3 rounded-xl border border-[#1e3247] bg-[#071018] p-4">
              <p className="text-xs text-[#b9c9da]">
                Escaneie o QR code no Google Authenticator, 1Password ou Authy:
              </p>
              <div className="mx-auto flex w-fit items-center justify-center rounded-lg bg-white p-2">
                {/* qr_code é SVG data URI gerado pelo próprio Supabase Auth */}
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={enrollment.qrCodeSvg}
                  alt="QR Code para configuração do MFA TOTP"
                  className="h-44 w-44"
                />
              </div>
              <div className="flex items-center justify-between gap-2 rounded-lg border border-[#1e3247] bg-[#0d1824] px-3 py-2">
                <code className="truncate font-mono text-xs text-emerald-300">
                  {enrollment.secret}
                </code>
                <button
                  type="button"
                  onClick={handleCopySecret}
                  className="inline-flex shrink-0 items-center gap-1 rounded px-2 py-1 text-xs font-medium text-[#d4e0ec] hover:bg-[#132232]"
                >
                  {copied ? (
                    <>
                      <Check className="h-3.5 w-3.5 text-emerald-300" /> Copiado
                    </>
                  ) : (
                    <>
                      <Copy className="h-3.5 w-3.5" /> Copiar
                    </>
                  )}
                </button>
              </div>
            </div>
          ) : null}

          <div>
            <label htmlFor={codeId} className="mb-1.5 block text-xs font-medium text-[#d4e0ec]">
              Código de verificação (6 dígitos)
            </label>
            <input
              id={codeId}
              type="text"
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={6}
              required
              value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
              placeholder="000000"
              aria-invalid={Boolean(error)}
              aria-describedby={error ? errorId : undefined}
              className="tabular-nums w-full rounded-lg border border-[#2b4560] bg-[#071018] px-3.5 py-2.5 text-center font-mono text-xl tracking-[0.45em] text-[#eef4fa] placeholder-[#4a627c] focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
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
            disabled={verifying || !factorId}
            className="flex w-full items-center justify-center gap-2 rounded-lg bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-emerald-500 disabled:opacity-60"
          >
            <ShieldCheck className="h-4 w-4" aria-hidden="true" />
            {verifying ? "Validando..." : "Validar e elevar para AAL2"}
          </button>
        </form>
      )}
    </div>
  );
}

export default function MfaPage() {
  return (
    <main className="flex min-h-screen items-center justify-center px-4 py-12">
      <Suspense fallback={<div className="text-sm text-[#98aec4]">Carregando MFA...</div>}>
        <MfaFlow />
      </Suspense>
    </main>
  );
}
