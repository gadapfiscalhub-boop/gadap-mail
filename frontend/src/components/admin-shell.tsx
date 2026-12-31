"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
import {
  Activity,
  AtSign,
  Ban,
  FileText,
  Globe,
  Inbox,
  LogOut,
  Mail,
  MailCheck,
  Menu,
  Send,
  ShieldCheck,
  X,
} from "lucide-react";

import { CLOUDFLARE_ZONE_ID, GADAP_DOMAIN } from "@/lib/config";
import { createClient } from "@/lib/supabase/client";
import { cn } from "@/lib/utils";
import { StatusBadge } from "./status-badge";

const NAV_ITEMS = [
  { href: "/admin", label: "Visão Geral", icon: Activity },
  { href: "/admin/aliases", label: "Aliases (M1 → M2)", icon: AtSign },
  { href: "/admin/mailboxes", label: "Caixas Postais", icon: Inbox },
  { href: "/admin/destinations", label: "Destinos", icon: MailCheck },
  { href: "/admin/catch-all", label: "Catch-All", icon: Ban },
  { href: "/admin/dns-audit", label: "Auditoria DNS", icon: Globe },
  { href: "/admin/deliverability", label: "Entregabilidade", icon: Send },
  { href: "/admin/audit-logs", label: "Logs de Auditoria", icon: FileText },
];

export function AdminShell({
  userEmail,
  userRole,
  supabaseConfigured,
  children,
}: {
  userEmail: string | null;
  userRole: string | null;
  supabaseConfigured: boolean;
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [signingOut, setSigningOut] = useState(false);

  async function handleSignOut() {
    if (!supabaseConfigured) return;
    setSigningOut(true);
    try {
      const supabase = createClient();
      await supabase.auth.signOut();
      router.push("/login");
      router.refresh();
    } finally {
      setSigningOut(false);
    }
  }

  return (
    <div className="min-h-screen bg-[#071018] text-[#eef4fa] lg:flex">
      {/* Backdrop mobile */}
      {mobileMenuOpen ? (
        <button
          type="button"
          aria-label="Fechar menu"
          onClick={() => setMobileMenuOpen(false)}
          className="fixed inset-0 z-30 bg-black/60 lg:hidden"
        />
      ) : null}

      {/* Sidebar */}
      <aside
        className={cn(
          "fixed inset-y-0 left-0 z-40 flex w-64 shrink-0 flex-col border-r border-[#1e3247] bg-[#0a141e] transition-transform lg:static lg:translate-x-0",
          mobileMenuOpen ? "translate-x-0" : "-translate-x-full"
        )}
      >
        <div className="flex h-16 items-center justify-between border-b border-[#1e3247] px-5">
          <Link href="/admin" className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-500/30">
              <ShieldCheck className="h-4.5 w-4.5" aria-hidden="true" />
            </div>
            <div>
              <p className="text-sm font-semibold leading-none text-[#eef4fa]">GADAP Mail</p>
              <p className="mt-1 font-mono text-[10px] leading-none text-[#98aec4]">
                @{GADAP_DOMAIN}
              </p>
            </div>
          </Link>
          <button
            type="button"
            onClick={() => setMobileMenuOpen(false)}
            aria-label="Fechar navegação"
            className="rounded-lg p-1 text-[#98aec4] hover:bg-[#132232] lg:hidden"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <nav aria-label="Navegação administrativa" className="flex-1 space-y-1 px-3 py-4">
          {NAV_ITEMS.map(({ href, label, icon: Icon }) => {
            const active =
              href === "/admin" ? pathname === "/admin" : pathname.startsWith(href);
            return (
              <Link
                key={href}
                href={href}
                onClick={() => setMobileMenuOpen(false)}
                className={cn(
                  "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition",
                  active
                    ? "bg-emerald-500/15 text-emerald-200 ring-1 ring-emerald-500/25"
                    : "text-[#98aec4] hover:bg-[#132232] hover:text-[#eef4fa]"
                )}
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{label}</span>
              </Link>
            );
          })}
          <Link
            href="/mail"
            onClick={() => setMobileMenuOpen(false)}
            className="mt-4 flex items-center justify-center gap-2 rounded-lg border border-emerald-500/35 bg-emerald-500/10 px-3 py-2 text-sm font-medium text-emerald-200 transition hover:bg-emerald-500/20"
          >
            <Mail className="h-4 w-4" aria-hidden="true" />
            Abrir Webmail
          </Link>
        </nav>

        <div className="space-y-3 border-t border-[#1e3247] p-4">
          <div className="rounded-lg border border-[#1e3247] bg-[#0d1824] p-3 text-xs">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[#98aec4]">Arquitetura</span>
              <span className="font-mono text-[11px] text-emerald-300">M1 → M2</span>
            </div>
            <p className="mt-1.5 font-mono text-[10px] text-[#7c94ad]" title={CLOUDFLARE_ZONE_ID}>
              Zone: {CLOUDFLARE_ZONE_ID.slice(0, 12)}…
            </p>
          </div>

          {userEmail ? (
            <div className="space-y-2">
              <div className="truncate px-1">
                <p className="truncate text-xs font-medium text-[#d4e0ec]">{userEmail}</p>
                <p className="font-mono text-[10px] uppercase tracking-wider text-[#98aec4]">
                  {userRole || "admin"}
                </p>
              </div>
              <button
                type="button"
                onClick={handleSignOut}
                disabled={signingOut}
                className="flex w-full items-center justify-center gap-2 rounded-lg border border-[#2b4560] px-3 py-1.5 text-xs font-medium text-[#d4e0ec] transition hover:bg-[#132232] disabled:opacity-50"
              >
                <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                {signingOut ? "Saindo..." : "Encerrar sessão"}
              </button>
            </div>
          ) : null}
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-16 items-center justify-between gap-4 border-b border-[#1e3247] bg-[#071018]/90 px-4 backdrop-blur lg:px-8">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              aria-label="Abrir menu"
              className="rounded-lg border border-[#1e3247] p-2 text-[#98aec4] hover:bg-[#132232] lg:hidden"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-xs text-[#98aec4]">zona:</span>
              <span className="rounded border border-[#1e3247] bg-[#0d1824] px-2 py-0.5 font-mono text-xs text-[#eef4fa]">
                {GADAP_DOMAIN}
              </span>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <StatusBadge
              label={supabaseConfigured ? "MFA AAL2" : "Setup pendente"}
              tone={supabaseConfigured ? "emerald" : "amber"}
            />
            <StatusBadge label="Fase 2 · M1 → M2" tone="sky" className="hidden sm:inline-flex" />
          </div>
        </header>

        <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 lg:px-8 lg:py-8">
          {children}
        </main>
      </div>
    </div>
  );
}
