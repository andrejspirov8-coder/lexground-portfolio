import assert from "node:assert/strict";
import test from "node:test";

import {
  DEFAULT_API_BASE_URL,
  buildCspHeader,
  buildSecurityHeaders,
  generateCspNonce,
  normalizeLoopbackOrigin,
  resolveApiBaseUrl,
} from "../../lib/security.ts";

test("normalizeLoopbackOrigin accepts canonical loopback origins", () => {
  assert.equal(normalizeLoopbackOrigin("http://127.0.0.1:8000"), "http://127.0.0.1:8000");
  assert.equal(normalizeLoopbackOrigin("http://localhost:8000/"), "http://localhost:8000");
  assert.equal(normalizeLoopbackOrigin("https://[::1]:8443"), "https://[::1]:8443");
  assert.equal(normalizeLoopbackOrigin("HTTP://127.0.0.1:8000"), "http://127.0.0.1:8000");
});

test("normalizeLoopbackOrigin rejects non-loopback and malformed origins", () => {
  const rejected = [
    "",
    "   ",
    " http://127.0.0.1:8000",
    "http://127.0.0.1:8000 ",
    "http://127.0.0.1.evil.example:8000",
    "https://example.com",
    "file:///tmp/x",
    "http://user:pass@127.0.0.1:8000",
    "http://127.0.0.1:8000/api",
    "http://127.0.0.1:8000?x=1",
    "http://127.0.0.1:8000#fragment",
    "http://127.0.0.1:notaport",
    "http://127.0.0.1:8000\n",
    "http://127.0.0.1:80\u0000",
  ];
  for (const value of rejected) {
    assert.throws(() => normalizeLoopbackOrigin(value), { name: "ConfigurationError" }, value);
  }
});

test("resolveApiBaseUrl defaults only when unset and fails closed on empty", () => {
  assert.equal(resolveApiBaseUrl(undefined), DEFAULT_API_BASE_URL);
  assert.equal(resolveApiBaseUrl(null), DEFAULT_API_BASE_URL);
  assert.equal(resolveApiBaseUrl("http://127.0.0.1:9000"), "http://127.0.0.1:9000");
  assert.throws(() => resolveApiBaseUrl(""), { name: "ConfigurationError" });
  assert.throws(() => resolveApiBaseUrl("https://example.com"), { name: "ConfigurationError" });
});

test("generateCspNonce returns unique URL/base64-safe nonces", () => {
  const seen = new Set<string>();
  for (let index = 0; index < 50; index += 1) {
    const nonce = generateCspNonce();
    assert.match(nonce, /^[A-Za-z0-9+/]{20,26}={0,2}$/);
    assert.equal(seen.has(nonce), false);
    seen.add(nonce);
  }
});

test("buildCspHeader is strict in production", () => {
  const nonce = generateCspNonce();
  const csp = buildCspHeader({
    nonce,
    apiBaseUrl: "http://127.0.0.1:8000",
  });
  assert.match(csp, /default-src 'self'/);
  assert.match(csp, new RegExp(`script-src 'self' 'nonce-${nonce.replace(/[+/=]/g, "\\$&")}' 'strict-dynamic'`));
  assert.match(csp, /connect-src 'self' http:\/\/127\.0\.0\.1:8000/);
  assert.match(csp, /style-src 'self'/);
  assert.match(csp, /object-src 'none'/);
  assert.match(csp, /base-uri 'self'/);
  assert.match(csp, /form-action 'self'/);
  assert.match(csp, /frame-ancestors 'none'/);
  assert.equal(csp.includes("unsafe-inline"), false);
  assert.equal(csp.includes("unsafe-eval"), false);
  assert.equal(csp.includes("ws://"), false);
  assert.equal(csp.includes("https://"), false);
});

test("buildCspHeader allows only dev eval and HMR websockets outside unsafe-inline", () => {
  const csp = buildCspHeader({
    nonce: generateCspNonce(),
    apiBaseUrl: "http://localhost:8000",
    isDevelopment: true,
  });
  assert.match(csp, /'unsafe-eval'/);
  assert.match(csp, /connect-src 'self' http:\/\/localhost:8000 ws:\/\/127\.0\.0\.1:3000 ws:\/\/localhost:3000/);
  assert.equal(csp.includes("unsafe-inline"), false);
});

test("buildCspHeader rejects invalid nonces and non-loopback API origins", () => {
  assert.throws(
    () =>
      buildCspHeader({
        nonce: "short",
        apiBaseUrl: "http://127.0.0.1:8000",
      }),
    { name: "ConfigurationError" },
  );
  assert.throws(
    () =>
      buildCspHeader({
        nonce: "abc'; script-src *; x='aaaaaaaaaaaaaaaa",
        apiBaseUrl: "http://127.0.0.1:8000",
      }),
    { name: "ConfigurationError" },
  );
  assert.throws(
    () =>
      buildCspHeader({
        nonce: generateCspNonce(),
        apiBaseUrl: "https://example.com",
      }),
    { name: "ConfigurationError" },
  );
});

test("buildSecurityHeaders emits the required static headers", () => {
  const headers = buildSecurityHeaders("default-src 'self'");
  assert.equal(headers["Content-Security-Policy"], "default-src 'self'");
  assert.equal(headers["X-Content-Type-Options"], "nosniff");
  assert.equal(headers["Referrer-Policy"], "no-referrer");
  assert.equal(headers["X-Frame-Options"], "DENY");
  assert.match(headers["Permissions-Policy"], /camera=\(\)/);
  assert.match(headers["Permissions-Policy"], /microphone=\(\)/);
  assert.equal(headers["Cross-Origin-Opener-Policy"], "same-origin");
});
