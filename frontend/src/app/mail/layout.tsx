import { redirect } from "next/navigation";

import { SetupRequiredBanner } from "@/components/setup-required-banner";
import { isSupabasePublicConfigured } from "@/lib/config";
import { createServerSupabaseClient } from "@/lib/supabase/server";

export const dynamic = "force-dynamic";

export default async function MailLayout({ children }: { children: React.ReactNode }) {
  if (!isSupabasePublicConfigured()) {
    return (
      <main className="min-h-screen bg-[#071018] p-8">
        <SetupRequiredBanner />
      </main>
    );
  }

  const supabase = await createServerSupabaseClient();
  if (!supabase) {
    return (
      <main className="min-h-screen bg-[#071018] p-8">
        <SetupRequiredBanner />
      </main>
    );
  }

  const { data: claimsData, error } = await supabase.auth.getClaims();
  if (error || !claimsData?.claims) {
    redirect("/login?next=/mail");
  }
  if (claimsData.claims.aal !== "aal2") {
    redirect("/mfa?next=/mail");
  }

  return <>{children}</>;
}
