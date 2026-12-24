import { describe, expect, it } from "vitest";
import openapi from "../../src/lib/api/openapi.json";
import {
  apiPath,
  cacheControl,
  type Env,
  forwardHeaders,
  handleApi,
  isAllowed,
  isBot,
  parseEvent,
  PROMPT_REASONS,
  responseHeaders,
  SITEVERIFY_URL,
  verifyTurnstile,
} from "../../worker/bridge";

const ENV: Env = {
  ASSETS: { fetch: async () => new Response("asset") },
  API_ORIGIN: "https://api.example",
  ORIGIN_SECRET: "origin-secret",
  TURNSTILE_SECRET_KEY: "turnstile-secret",
};
const SITE = "https://viviendasobreplano.com";

interface Call {
  url: string;
  init: RequestInit | undefined;
}

/** A fetch that answers Turnstile with `turnstile` and the API with `api`, and records calls. */
function fakeFetch(
  turnstile: unknown = { success: true },
  api: () => Response = () => new Response("{}", { status: 200 }),
) {
  const calls: Call[] = [];
  const fetchFn = async (input: Request | string, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input.url;
    calls.push({ url, init });
    if (url === SITEVERIFY_URL) return Response.json(turnstile);
    return api();
  };
  return { calls, fetchFn, apiCalls: () => calls.filter((call) => call.url !== SITEVERIFY_URL) };
}

function request(path: string, init: RequestInit & { headers?: Record<string, string> } = {}) {
  return new Request(`${SITE}${path}`, {
    ...init,
    headers: { "cf-connecting-ip": "203.0.113.7", ...init.headers },
  });
}

function sent(call: Call | undefined): Headers {
  return new Headers(call?.init?.headers);
}

describe("apiPath", () => {
  it.each([
    ["/api/projects", "/projects"],
    ["/api/projects/alpha", "/projects/alpha"],
    ["/api/advisor/chat/stream", "/advisor/chat/stream"],
    ["/api/", null],
    ["/api", null],
    ["/apix/projects", null],
    ["/projects", null],
  ])("%s -> %s", (pathname, expected) => {
    expect(apiPath(pathname)).toBe(expected);
  });
});

describe("isAllowed", () => {
  it.each([
    ["GET", "/projects", true],
    ["HEAD", "/projects/alpha", true],
    ["POST", "/advisor/chat/stream", true],
    ["POST", "/advisor/chat", true],
    ["POST", "/consents", true],
    ["POST", "/events", true],
    ["POST", "/me", true],
    ["PATCH", "/me", true],
    ["DELETE", "/me", true],
    ["GET", "/me/export", true],
    ["PUT", "/me/follows/velvet", true],
    ["DELETE", "/me/follows/velvet", true],
    ["POST", "/me/searches", true],
    ["DELETE", "/me/searches/0b6f1a52-6f0e-4f5e-9d2c-3a1b5c7d9e0f", true],
    ["PUT", "/me/alerts", true],
    ["PUT", "/me/finances", true],
    ["DELETE", "/me/finances", true],
    ["PUT", "/me/profile", true],
    ["DELETE", "/me/profile", true],
    ["POST", "/me/notes", true],
    ["DELETE", "/me/notes/0b6f1a52-6f0e-4f5e-9d2c-3a1b5c7d9e0f", true],
    ["PUT", "/me/permissions/account_sync", true],
    ["DELETE", "/me/permissions/advisor_profile", true],
    ["PUT", "/me/permissions/account", false],
    ["POST", "/me/finances", false],
    ["DELETE", "/me/notes", false],
    ["POST", "/alerts/unsubscribe", true],
    ["PUT", "/me", false],
    ["POST", "/me/follows/velvet", false],
    ["PUT", "/me/follows", false],
    ["PUT", "/me/follows/velvet/x", false],
    ["DELETE", "/me/searches", false],
    ["DELETE", "/me/alerts", false],
    ["PUT", "/alerts/unsubscribe", false],
    ["DELETE", "/me/export", false],
    ["PATCH", "/projects", false],
    ["DELETE", "/mexico", false],
    ["POST", "/projects", false],
    ["POST", "/minimum-wages", false],
    ["PUT", "/advisor/chat/stream", false],
    ["DELETE", "/projects/alpha", false],
    ["OPTIONS", "/projects", false],
  ])("%s %s -> %s", (method, path, expected) => {
    expect(isAllowed(method, path)).toBe(expected);
  });
});

describe("forwardHeaders", () => {
  it("passes content-type and accept, adds the secret and the IP, and drops the rest", () => {
    const client = new Headers({
      "content-type": "application/json",
      accept: "text/event-stream",
      cookie: "session=1",
      authorization: "Bearer x",
      "x-forwarded-for": "10.0.0.1",
      "x-client-ip": "10.0.0.2",
      "x-origin-secret": "forged",
      "x-turnstile-token": "token",
      "user-agent": "curl",
    });
    const headers = forwardHeaders(client, "origin-secret", "203.0.113.7", "/projects");
    expect([...headers.entries()].sort()).toEqual([
      ["accept", "text/event-stream"],
      ["content-type", "application/json"],
      ["x-client-ip", "203.0.113.7"],
      ["x-origin-secret", "origin-secret"],
    ]);
  });
});

describe("the session", () => {
  it.each([
    ["/me", true],
    ["/me/export", true],
    ["/advisor/chat/stream", true],
    ["/projects", false],
    ["/projects/alpha", false],
    ["/consents", false],
    ["/events", false],
    ["/mexico", false],
  ])("is forwarded to %s: %s", (path, forwarded) => {
    const headers = forwardHeaders(new Headers({ authorization: "Bearer x" }), "s", "ip", path);
    expect(headers.get("authorization")).toBe(forwarded ? "Bearer x" : null);
  });

  it.each([
    ["GET", "/api/me"],
    ["GET", "/api/me/export"],
    ["POST", "/api/me"],
    ["PATCH", "/api/me"],
    ["DELETE", "/api/me"],
  ])("is needed for %s %s: 401 at the edge without it", async (method, path) => {
    const { calls, fetchFn } = fakeFetch();
    const response = await handleApi(request(path, { method }), ENV, fetchFn);
    expect([response.status, response.headers.get("www-authenticate")]).toEqual([401, "Bearer"]);
    expect(response.headers.get("cache-control")).toBe("no-store");
    expect(calls).toEqual([]);
  });

  it.each(["POST", "PATCH"])("lets %s /me through with its body and no Turnstile", async (method) => {
    const { calls, fetchFn } = fakeFetch();
    const body = '{"display_name":"Ana"}';
    const response = await handleApi(
      request("/api/me", { method, body, headers: { authorization: "Bearer x" } }),
      ENV,
      fetchFn,
    );
    expect(response.headers.get("cache-control")).toBe("no-store");
    expect(calls.map((call) => [call.url, call.init?.method])).toEqual([["https://api.example/me", method]]);
    expect(await new Response(calls[0]?.init?.body).text()).toBe(body);
  });

  it("passes the body of a PUT of the account", async () => {
    const { calls, fetchFn } = fakeFetch();
    const headers = { authorization: "Bearer x" };
    await handleApi(request("/api/me/alerts", { method: "PUT", body: "{}", headers }), ENV, fetchFn);
    expect(calls.map((call) => [call.url, call.init?.method])).toEqual([["https://api.example/me/alerts", "PUT"]]);
    expect(await new Response(calls[0]?.init?.body).text()).toBe("{}");
  });

  it("lets a mail client unsubscribe without Turnstile nor session, and drops its body", async () => {
    const { calls, fetchFn } = fakeFetch();
    const response = await handleApi(
      request("/api/alerts/unsubscribe?token=abc", {
        method: "POST",
        body: "List-Unsubscribe=One-Click",
        headers: { "content-type": "application/x-www-form-urlencoded" },
      }),
      ENV,
      fetchFn,
    );
    expect(response.headers.get("cache-control")).toBe("no-store");
    expect(calls.map((call) => call.url)).toEqual(["https://api.example/alerts/unsubscribe?token=abc"]);
    expect(calls[0]?.init?.body).toBeNull();
  });

  it("does not excuse the advisor from Turnstile", async () => {
    const { apiCalls, fetchFn } = fakeFetch({ success: false });
    const response = await handleApi(
      request("/api/advisor/chat/stream", {
        method: "POST",
        body: "{}",
        headers: { authorization: "Bearer x" },
      }),
      ENV,
      fetchFn,
    );
    expect(response.status).toBe(403);
    expect(apiCalls()).toEqual([]);
  });

  it("names the account's methods in its 405", async () => {
    const { fetchFn } = fakeFetch();
    const response = await handleApi(request("/api/me", { method: "PUT" }), ENV, fetchFn);
    expect(response.headers.get("allow")).toBe("GET, HEAD, POST, PATCH, DELETE");
  });
});

describe("cacheControl", () => {
  it.each([
    ["GET", "/projects", 200, "public, max-age=300"],
    ["HEAD", "/developers", 200, "public, max-age=300"],
    ["GET", "/minimum-wages", 200, "public, max-age=86400"],
    ["GET", "/minimum-wages", 429, "no-store"],
    ["POST", "/consents", 201, "no-store"],
    ["GET", "/projects", 429, "no-store"],
    ["GET", "/projects", 500, "no-store"],
    ["GET", "/projects/alpha", 200, "no-store"],
    ["GET", "/health", 200, "no-store"],
    ["GET", "/me", 200, "no-store"],
    ["GET", "/me/export", 200, "no-store"],
    ["POST", "/advisor/chat/stream", 200, "no-store"],
  ])("%s %s %i -> %s", (method, path, status, expected) => {
    expect(cacheControl(method, path, status)).toBe(expected);
  });
});

describe("responseHeaders", () => {
  it("drops every x-amzn-* and x-amz-* header, in any case, and keeps the rest", () => {
    const upstream = new Headers({
      "content-type": "application/json",
      "retry-after": "40",
      "x-amzn-requestid": "1f0c",
      "X-Amzn-Trace-Id": "Root=1-abc",
      "x-amzn-remapped-content-length": "2",
      "x-amz-cf-id": "xyz",
      "x-amz-apigw-id": "abc",
      "x-amazing": "kept: only the exact prefixes go",
    });
    const headers = responseHeaders(upstream, "no-store");
    expect([...headers.keys()].sort()).toEqual([
      "cache-control",
      "content-type",
      "retry-after",
      "x-amazing",
    ]);
    expect(headers.get("cache-control")).toBe("no-store");
  });
});

describe("verifyTurnstile", () => {
  it("sends the secret, the token and the client IP to siteverify", async () => {
    const { calls, fetchFn } = fakeFetch({ success: true });
    expect(await verifyTurnstile("token", "203.0.113.7", "turnstile-secret", fetchFn)).toBe(true);
    expect(calls).toHaveLength(1);
    const body = calls[0]?.init?.body as FormData;
    expect(calls[0]?.url).toBe(SITEVERIFY_URL);
    expect(calls[0]?.init?.method).toBe("POST");
    expect(body.get("secret")).toBe("turnstile-secret");
    expect(body.get("response")).toBe("token");
    expect(body.get("remoteip")).toBe("203.0.113.7");
  });

  it.each([
    ["an invalid token", { success: false, "error-codes": ["invalid-input-response"] }],
    ["a malformed answer", { ok: true }],
    ["a non-object answer", "success"],
  ])("refuses %s", async (_, answer) => {
    const { fetchFn } = fakeFetch(answer);
    expect(await verifyTurnstile("token", "203.0.113.7", "s", fetchFn)).toBe(false);
  });

  it("refuses without asking when the token is missing or too long", async () => {
    const { calls, fetchFn } = fakeFetch();
    expect(await verifyTurnstile(null, "203.0.113.7", "s", fetchFn)).toBe(false);
    expect(await verifyTurnstile("", "203.0.113.7", "s", fetchFn)).toBe(false);
    expect(await verifyTurnstile("x".repeat(2049), "203.0.113.7", "s", fetchFn)).toBe(false);
    expect(calls).toHaveLength(0);
  });

  it("refuses when siteverify is down or unreachable", async () => {
    const down = async () => new Response("error", { status: 500 });
    const unreachable = async () => {
      throw new TypeError("network");
    };
    expect(await verifyTurnstile("token", "203.0.113.7", "s", down)).toBe(false);
    expect(await verifyTurnstile("token", "203.0.113.7", "s", unreachable)).toBe(false);
  });
});

describe("handleApi", () => {
  it("bridges a read to the function URL, with the query, the secret and the IP", async () => {
    const { apiCalls, fetchFn } = fakeFetch();
    const response = await handleApi(
      request("/api/projects?limit=1", { headers: { cookie: "a=1", "x-forwarded-for": "1.1.1.1" } }),
      ENV,
      fetchFn,
    );
    expect(response.status).toBe(200);
    expect(response.headers.get("cache-control")).toBe("public, max-age=300");
    const [call] = apiCalls();
    expect(call?.url).toBe("https://api.example/projects?limit=1");
    expect(call?.init?.method).toBe("GET");
    expect(call?.init?.redirect).toBe("manual");
    const headers = sent(call);
    expect(headers.get("x-origin-secret")).toBe("origin-secret");
    expect(headers.get("x-client-ip")).toBe("203.0.113.7");
    expect(headers.get("cookie")).toBeNull();
    expect(headers.get("x-forwarded-for")).toBeNull();
  });

  it("asks the API with GET for a HEAD, and returns only the headers", async () => {
    const { apiCalls, fetchFn } = fakeFetch(undefined, () =>
      new Response('{"slug":"alpha"}', { headers: { "content-type": "application/json" } }),
    );
    const response = await handleApi(request("/api/projects/alpha", { method: "HEAD" }), ENV, fetchFn);
    expect(apiCalls()[0]?.init?.method).toBe("GET");
    expect(response.status).toBe(200);
    expect(response.headers.get("content-type")).toBe("application/json");
    expect(response.headers.get("cache-control")).toBe("no-store");
    expect(response.body).toBeNull();
  });

  it("never caches the detail, and passes its status and Retry-After on", async () => {
    const limited = () =>
      new Response('{"detail":"too many requests"}', { status: 429, headers: { "retry-after": "40" } });
    const { fetchFn } = fakeFetch(undefined, limited);
    const response = await handleApi(request("/api/projects/alpha"), ENV, fetchFn);
    expect(response.status).toBe(429);
    expect(response.headers.get("retry-after")).toBe("40");
    expect(response.headers.get("cache-control")).toBe("no-store");
    expect(await response.json()).toEqual({ detail: "too many requests" });
  });

  it("overrides whatever Cache-Control the API sent", async () => {
    const cached = () => new Response("{}", { headers: { "cache-control": "public, max-age=86400" } });
    const { fetchFn } = fakeFetch(undefined, cached);
    const response = await handleApi(request("/api/projects/alpha"), ENV, fetchFn);
    expect(response.headers.get("cache-control")).toBe("no-store");
  });

  it("never shows the API's AWS headers to the client", async () => {
    const lambda = () =>
      new Response("{}", {
        headers: { "x-amzn-requestid": "1f0c", "x-amzn-trace-id": "Root=1", "x-amz-cf-id": "xyz" },
      });
    const { fetchFn } = fakeFetch(undefined, lambda);
    const response = await handleApi(request("/api/health"), ENV, fetchFn);
    expect([...response.headers.keys()].filter((name) => name.startsWith("x-amz"))).toEqual([]);
  });

  it("answers 502 in JSON, never cached, when the function URL does not answer", async () => {
    const { fetchFn } = fakeFetch(undefined, () => {
      throw new TypeError("fetch failed");
    });
    const response = await handleApi(request("/api/health"), ENV, fetchFn);
    expect(response.status).toBe(502);
    expect(response.headers.get("content-type")).toBe("application/json");
    expect(response.headers.get("cache-control")).toBe("no-store");
    expect(await response.json()).toEqual({ detail: "upstream unavailable" });
  });

  it("answers 404 for /api/ alone without calling the API", async () => {
    const { calls, fetchFn } = fakeFetch();
    const response = await handleApi(request("/api/"), ENV, fetchFn);
    expect(response.status).toBe(404);
    expect(calls).toHaveLength(0);
  });

  it.each([
    ["PUT", "/api/projects"],
    ["DELETE", "/api/projects/alpha"],
    ["POST", "/api/projects"],
  ])("answers 405 to %s %s without calling the API", async (method, path) => {
    const { calls, fetchFn } = fakeFetch();
    const response = await handleApi(request(path, { method }), ENV, fetchFn);
    expect(response.status).toBe(405);
    expect(response.headers.get("allow")).toBe("GET, HEAD, POST");
    expect(calls).toHaveLength(0);
  });

  it("always refuses POST /advisor/chat: the web only uses the stream", async () => {
    const { calls, fetchFn } = fakeFetch();
    const response = await handleApi(
      request("/api/advisor/chat", {
        method: "POST",
        body: '{"message":"hola"}',
        headers: { "x-turnstile-token": "token" },
      }),
      ENV,
      fetchFn,
    );
    expect(response.status).toBe(403);
    expect(calls).toHaveLength(0);
  });

  it("refuses a consent event without a token, like every POST", async () => {
    const { apiCalls, fetchFn } = fakeFetch();
    const response = await handleApi(
      request("/api/consents", { method: "POST", body: "{}" }),
      ENV,
      fetchFn,
    );
    expect(response.status).toBe(403);
    expect(await response.json()).toEqual({ detail: "turnstile failed" });
    expect(apiCalls()).toHaveLength(0);
  });

  it("refuses an advisor message without a token, and never wakes the Lambda", async () => {
    const { apiCalls, fetchFn } = fakeFetch();
    const response = await handleApi(
      request("/api/advisor/chat/stream", { method: "POST", body: '{"message":"hola"}' }),
      ENV,
      fetchFn,
    );
    expect(response.status).toBe(403);
    expect(await response.json()).toEqual({ detail: "turnstile failed" });
    expect(response.headers.get("cache-control")).toBe("no-store");
    expect(apiCalls()).toHaveLength(0);
  });

  it("refuses an advisor message with a token Cloudflare rejects", async () => {
    const { apiCalls, fetchFn } = fakeFetch({ success: false });
    const response = await handleApi(
      request("/api/advisor/chat/stream", {
        method: "POST",
        body: '{"message":"hola"}',
        headers: { "x-turnstile-token": "bad" },
      }),
      ENV,
      fetchFn,
    );
    expect(response.status).toBe(403);
    expect(apiCalls()).toHaveLength(0);
  });

  it("streams an advisor answer through without reading it", async () => {
    const events = "event: step\ndata: {}\n\nevent: answer\ndata: {}\n\n";
    const stream = () =>
      new Response(events, { headers: { "content-type": "text/event-stream" } });
    const { apiCalls, fetchFn } = fakeFetch({ success: true }, stream);
    const response = await handleApi(
      request("/api/advisor/chat/stream", {
        method: "POST",
        body: '{"message":"hola"}',
        headers: {
          "content-type": "application/json",
          accept: "text/event-stream",
          "x-turnstile-token": "good",
        },
      }),
      ENV,
      fetchFn,
    );
    expect(response.status).toBe(200);
    expect(response.headers.get("content-type")).toBe("text/event-stream");
    expect(response.headers.get("cache-control")).toBe("no-store");
    expect(await response.text()).toBe(events);
    const [call] = apiCalls();
    expect(call?.url).toBe("https://api.example/advisor/chat/stream");
    expect(call?.init?.method).toBe("POST");
    expect(call?.init?.body).toBeInstanceOf(ReadableStream);
    const headers = sent(call);
    expect(headers.get("content-type")).toBe("application/json");
    expect(headers.get("accept")).toBe("text/event-stream");
    expect(headers.get("x-turnstile-token")).toBeNull();
  });
});

describe("POST /api/events", () => {
  const BROWSER = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Safari/604.1";
  const post = (body: string, userAgent: string | null = BROWSER) =>
    request("/api/events", {
      method: "POST",
      body,
      headers: { "content-type": "application/json", ...(userAgent ? { "user-agent": userAgent } : {}) },
    });
  const EVENT = '{"project":"altos-de-niquia","kind":"whatsapp"}';

  it("reaches the API without Turnstile, with the client's IP for its limit", async () => {
    const { calls, fetchFn } = fakeFetch({}, () => new Response(null, { status: 204 }));
    const response = await handleApi(post(EVENT), ENV, fetchFn);
    expect(response.status).toBe(204);
    expect(calls.map((call) => call.url)).toEqual(["https://api.example/events"]);
    expect(calls[0]?.init?.body).toBe(EVENT);
    expect(sent(calls[0]).get("x-client-ip")).toBe("203.0.113.7");
    // Nothing else about the visitor leaves the edge.
    expect(sent(calls[0]).has("user-agent")).toBe(false);
  });

  it.each([
    ["not JSON", "hola"],
    ["an unknown kind", '{"project":"altos","kind":"purchase"}'],
    ["a slug with a path", '{"project":"../altos","kind":"view"}'],
    ["no project", '{"kind":"view"}'],
    ["a list", "[]"],
    ["an unknown reason", '{"site":"auth_prompt","detail":"popup"}'],
    ["a total only the API counts", '{"site":"account_created","detail":"header"}'],
  ])("refuses %s without calling the API", async (_name, body) => {
    const { calls, fetchFn } = fakeFetch();
    expect((await handleApi(post(body), ENV, fetchFn)).status).toBe(422);
    expect(calls).toEqual([]);
  });

  it("passes on an invitation with only its two fields", async () => {
    const { calls, fetchFn } = fakeFetch({}, () => new Response(null, { status: 204 }));
    const body = '{"site":"auth_prompt","detail":"header","email":"a@b.co"}';
    expect((await handleApi(post(body), ENV, fetchFn)).status).toBe(204);
    expect(calls[0]?.init?.body).toBe('{"site":"auth_prompt","detail":"header"}');
  });

  it("knows the same reasons for an invitation as the API", () => {
    expect([...PROMPT_REASONS]).toEqual(openapi.components.schemas.PromptReason.enum);
  });

  it("refuses more than 256 bytes", async () => {
    const { calls, fetchFn } = fakeFetch();
    const response = await handleApi(post(EVENT + " ".repeat(256)), ENV, fetchFn);
    expect([413, 422]).toContain(response.status);
    expect(calls).toEqual([]);
  });

  it("answers a known bot without counting it", async () => {
    const { calls, fetchFn } = fakeFetch();
    const response = await handleApi(post(EVENT, "Mozilla/5.0 (compatible; Googlebot/2.1)"), ENV, fetchFn);
    expect(response.status).toBe(204);
    expect(calls).toEqual([]);
  });

  it("passes on the API's 429", async () => {
    const { fetchFn } = fakeFetch({}, () => new Response("{}", { status: 429, headers: { "retry-after": "9" } }));
    const response = await handleApi(post(EVENT), ENV, fetchFn);
    expect([response.status, response.headers.get("retry-after")]).toEqual([429, "9"]);
  });

  it("sends only the two fields it knows", () => {
    expect(parseEvent('{"project":"altos","kind":"view","email":"a@b.co"}')).toBe('{"project":"altos","kind":"view"}');
  });
});

describe("isBot", () => {
  it.each([
    [null, true],
    ["", true],
    ["Mozilla/5.0 (compatible; bingbot/2.0; +http://www.bing.com/bingbot.htm)", true],
    ["facebookexternalhit/1.1", true],
    ["WhatsApp/2.23.20.0", true],
    ["curl/8.7.1", true],
    ["python-httpx/0.28", true],
    ["Mozilla/5.0 HeadlessChrome/140.0", true],
    ["Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/140.0.0.0 Safari/537.36", false],
    ["Mozilla/5.0 (Linux; Android 14; Cubot X70) AppleWebKit/537.36 Chrome/140.0.0.0 Mobile Safari/537.36", false],
    ["Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 [FB_IAB/FB4A;FBAV/480.0]", false],
  ])("%s -> %s", (agent, expected) => {
    expect(isBot(agent)).toBe(expected);
  });
});
