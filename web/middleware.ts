import { NextResponse, type NextRequest } from "next/server";

import {
  CSP_NONCE_HEADER,
  ConfigurationError,
  buildCspHeader,
  buildSecurityHeaders,
  generateCspNonce,
  resolveApiBaseUrl,
} from "./lib/security";

function configurationErrorResponse(): NextResponse {
  const headers = new Headers(
    buildSecurityHeaders("default-src 'none'; frame-ancestors 'none'"),
  );
  headers.set("Content-Type", "text/plain; charset=utf-8");
  headers.set("Cache-Control", "no-store");
  return new NextResponse(
    "LexGround configuration error: the local API base URL is invalid. " +
      "Set NEXT_PUBLIC_LEXGROUND_API_BASE_URL to a loopback http(s) origin.\n",
    { status: 500, headers },
  );
}

export function middleware(request: NextRequest): NextResponse {
  let apiBaseUrl: string;
  try {
    apiBaseUrl = resolveApiBaseUrl(process.env.NEXT_PUBLIC_LEXGROUND_API_BASE_URL);
  } catch (error) {
    if (error instanceof ConfigurationError) {
      return configurationErrorResponse();
    }
    throw error;
  }
  const nonce = generateCspNonce();
  const csp = buildCspHeader({
    nonce,
    apiBaseUrl,
    isDevelopment: process.env.NODE_ENV === "development",
  });
  const requestHeaders = new Headers(request.headers);
  requestHeaders.set(CSP_NONCE_HEADER, nonce);
  requestHeaders.set("Content-Security-Policy", csp);
  const response = NextResponse.next({ request: { headers: requestHeaders } });
  for (const [name, value] of Object.entries(buildSecurityHeaders(csp))) {
    response.headers.set(name, value);
  }
  return response;
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"],
};
