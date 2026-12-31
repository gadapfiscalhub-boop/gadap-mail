import { NextResponse, type NextRequest } from "next/server";

import { createServerSupabaseClient } from "@/lib/supabase/server";

const FASTAPI_INTERNAL_URL = (process.env.FASTAPI_INTERNAL_URL || "http://127.0.0.1:8000").replace(
  /\/$/,
  ""
);

async function proxyToFastAPI(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> }
) {
  const supabase = await createServerSupabaseClient();
  if (!supabase) {
    return NextResponse.json(
      {
        detail: {
          code: "SUPABASE_NOT_CONFIGURED",
          message:
            "Configure NEXT_PUBLIC_SUPABASE_URL e NEXT_PUBLIC_SUPABASE_ANON_KEY em frontend/.env.local.",
        },
      },
      { status: 503 }
    );
  }

  const {
    data: { session },
  } = await supabase.auth.getSession();

  if (!session?.access_token) {
    return NextResponse.json(
      { detail: { code: "AUTH_REQUIRED", message: "Sessão autenticada necessária." } },
      { status: 401 }
    );
  }

  const { path } = await context.params;
  const joinedPath = path.join("/");
  const search = request.nextUrl.search || "";
  const targetUrl = `${FASTAPI_INTERNAL_URL}/api/v1/${joinedPath}${search}`;

  const hasBody = !["GET", "HEAD", "DELETE"].includes(request.method.toUpperCase());
  const bodyText = hasBody ? await request.text() : undefined;

  try {
    const upstream = await fetch(targetUrl, {
      method: request.method,
      headers: {
        Authorization: `Bearer ${session.access_token}`,
        "Content-Type": request.headers.get("content-type") || "application/json",
        "X-Request-ID": request.headers.get("x-request-id") || crypto.randomUUID(),
      },
      body: bodyText && bodyText.length > 0 ? bodyText : undefined,
      cache: "no-store",
    });

    const contentType = upstream.headers.get("content-type") || "application/json";
    const text = await upstream.text();
    return new NextResponse(text, {
      status: upstream.status,
      headers: {
        "Content-Type": contentType,
        "X-Request-ID": upstream.headers.get("x-request-id") || "",
      },
    });
  } catch {
    return NextResponse.json(
      {
        detail: {
          code: "BACKEND_UNREACHABLE",
          message:
            "Não foi possível conectar ao backend FastAPI. Verifique se o serviço está ativo em FASTAPI_INTERNAL_URL.",
        },
      },
      { status: 502 }
    );
  }
}

export const GET = proxyToFastAPI;
export const POST = proxyToFastAPI;
export const PUT = proxyToFastAPI;
export const PATCH = proxyToFastAPI;
export const DELETE = proxyToFastAPI;
