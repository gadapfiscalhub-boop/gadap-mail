import type { NextRequest } from "next/server";

import { updateSessionAndEnforceAal2 } from "@/lib/supabase/proxy";

export async function proxy(request: NextRequest) {
  return updateSessionAndEnforceAal2(request);
}

export const config = {
  matcher: ["/admin/:path*", "/mail/:path*"],
};
