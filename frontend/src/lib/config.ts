export const GADAP_DOMAIN = process.env.NEXT_PUBLIC_GADAP_DOMAIN || "gadap.com.br";
export const CLOUDFLARE_ZONE_ID =
  process.env.NEXT_PUBLIC_CLOUDFLARE_ZONE_ID || "ffef134c75fa1a719ad0eeefc047d937";

export function isSupabasePublicConfigured(): boolean {
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL?.trim();
  const anonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY?.trim();
  return Boolean(url && anonKey);
}
