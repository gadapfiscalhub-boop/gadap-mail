import { redirect } from "next/navigation";

import { AdminShell } from "@/components/admin-shell";
import { SetupRequiredBanner } from "@/components/setup-required-banner";
import { isSupabasePublicConfigured } from "@/lib/config";
import { createServerSupabaseClient } from "@/lib/supabase/server";

export const dynamic = "force-dynamic";

export default async function AdminLayout({ children }: { children: React.ReactNode }) {
  const configured = isSupabasePublicConfigured();

  if (!configured) {
    return (
      <AdminShell userEmail={null} userRole={null} supabaseConfigured={false}>
        <SetupRequiredBanner />
      </AdminShell>
    );
  }

  const supabase = await createServerSupabaseClient();
  if (!supabase) {
    return (
      <AdminShell userEmail={null} userRole={null} supabaseConfigured={false}>
        <SetupRequiredBanner />
      </AdminShell>
    );
  }

  const { data: claimsData, error } = await supabase.auth.getClaims();
  if (error || !claimsData?.claims) {
    redirect("/login");
  }

  if (claimsData.claims.aal !== "aal2") {
    redirect("/mfa");
  }

  const email = typeof claimsData.claims.email === "string" ? claimsData.claims.email : null;
  const appMeta = claimsData.claims.app_metadata as Record<string, unknown> | undefined;
  const role = typeof appMeta?.gadap_role === "string" ? appMeta.gadap_role : null;

  return (
    <AdminShell userEmail={email} userRole={role} supabaseConfigured={true}>
      {children}
    </AdminShell>
  );
}
