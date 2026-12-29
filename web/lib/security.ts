/** Browser/UI security helpers shared by Next middleware and Node tests. */

export const DEFAULT_API_BASE_URL = "http://127.0.0.1:8000";
export const CSP_NONCE_HEADER = "x-nonce";

const LOOPBACK_HOSTS = new Set(["127.0.0.1", "localhost", "::1", "[::1]"]);
const NONCE_PATTERN = /^[A-Za-z0-9+/=_-]{16,128}$/;

export class ConfigurationError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "ConfigurationError";
  }
}

function hasControlCharacter(value: string): boolean {
  for (let index = 0; index < value.length; index += 1) {
    const code = value.charCodeAt(index);
    if (code < 32 || code === 127) {
      return true;
    }
  }
  return false;
}

/**
 * Validate and canonicalise a loopback http(s) origin (API base URL).
 * Rejects credentials, paths other than "/", queries, fragments and non-loopback hosts.
 */
export function normalizeLoopbackOrigin(value: string, fieldName = "API base URL"): string {
  if (typeof value !== "string" || value.length === 0) {
    throw new ConfigurationError(`${fieldName} must be a loopback http(s) origin.`);
  }
  if (value !== value.trim() || hasControlCharacter(value)) {
    throw new ConfigurationError(`${fieldName} must be a loopback http(s) origin.`);
  }
  if (value.includes("?") || value.includes("#")) {
    throw new ConfigurationError(`${fieldName} must be a loopback origin without query or fragment.`);
  }
  let parsed: URL;
  try {
    parsed = new URL(value);
  } catch {
    throw new ConfigurationError(`${fieldName} must be a loopback http(s) origin.`);
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    throw new ConfigurationError(`${fieldName} must be a loopback http(s) origin.`);
  }
  const hostname = parsed.hostname.toLowerCase();
  if (!LOOPBACK_HOSTS.has(hostname)) {
    throw new ConfigurationError(`${fieldName} must be a loopback http(s) origin.`);
  }
  if (parsed.username !== "" || parsed.password !== "") {
    throw new ConfigurationError(`${fieldName} must not contain credentials.`);
  }
  if (parsed.pathname !== "/" && parsed.pathname !== "") {
    throw new ConfigurationError(`${fieldName} must be a loopback origin without a path.`);
  }
  if (parsed.search !== "" || parsed.hash !== "") {
    throw new ConfigurationError(`${fieldName} must be a loopback origin without query or fragment.`);
  }
  return parsed.origin.toLowerCase();
}

/** Resolve the build-time API base URL, defaulting to loopback port 8000. */
export function resolveApiBaseUrl(raw?: string | null): string {
  if (raw === undefined || raw === null) {
    return DEFAULT_API_BASE_URL;
  }
  return normalizeLoopbackOrigin(raw, "NEXT_PUBLIC_LEXGROUND_API_BASE_URL");
}

/** Generate a fresh base64 CSP nonce from the platform cryptographic RNG. */
export function generateCspNonce(): string {
  const bytes = new Uint8Array(16);
  globalThis.crypto.getRandomValues(bytes);
  let binary = "";
  for (const value of bytes) {
    binary += String.fromCharCode(value);
  }
  return btoa(binary);
}

export interface CspOptions {
  nonce: string;
  apiBaseUrl: string;
  isDevelopment?: boolean;
}

/** Build the Content-Security-Policy header value for the UI shell. */
export function buildCspHeader({ nonce, apiBaseUrl, isDevelopment = false }: CspOptions): string {
  if (!NONCE_PATTERN.test(nonce)) {
    throw new ConfigurationError("CSP nonce is invalid.");
  }
  const apiOrigin = normalizeLoopbackOrigin(apiBaseUrl, "NEXT_PUBLIC_LEXGROUND_API_BASE_URL");
  const scriptSrc = ["'self'", `'nonce-${nonce}'`, "'strict-dynamic'"];
  if (isDevelopment) {
    scriptSrc.push("'unsafe-eval'");
  }
  const connectSrc = ["'self'", apiOrigin];
  if (isDevelopment) {
    connectSrc.push("ws://127.0.0.1:3000", "ws://localhost:3000");
  }
  return [
    "default-src 'self'",
    `script-src ${scriptSrc.join(" ")}`,
    "style-src 'self'",
    "img-src 'self' data:",
    "font-src 'self'",
    `connect-src ${connectSrc.join(" ")}`,
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");
}

/** Static security headers paired with the per-request CSP. */
export function buildSecurityHeaders(csp: string): Record<string, string> {
  return {
    "Content-Security-Policy": csp,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "camera=(), geolocation=(), microphone=(), payment=(), usb=()",
    "Cross-Origin-Opener-Policy": "same-origin",
  };
}
