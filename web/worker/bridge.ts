/**
 * The bridge from /api/* to the API's Lambda function URL (SPEC 12), as pure functions.
 *
 * Kept apart from worker/index.ts because workerd treats every named export of the main
 * module as an entrypoint.
 */

/** What the Worker is bound to: the static files and the settings in wrangler.jsonc. */
export interface Env {
  ASSETS: { fetch(request: Request): Promise<Response> };
  /** The function URL, without the final slash. A secret, so it stays out of the repo. */
  API_ORIGIN: string;
  ORIGIN_SECRET: string;
  TURNSTILE_SECRET_KEY: string;
}

type Fetch = (input: Request | string, init?: RequestInit) => Promise<Response>;

export const API_PREFIX = "/api";
export const STREAM_PATH = "/advisor/chat/stream";
export const CHAT_PATH = "/advisor/chat";
export const CONSENTS_PATH = "/consents";
export const EVENTS_PATH = "/events";
/** The account of whoever signed in (SPEC 17a), with what hangs from it. */
export const ME_PATH = "/me";
/** The link of an email, and the "unsubscribe" button of Gmail and others (SPEC 17b). */
export const UNSUBSCRIBE_PATH = "/alerts/unsubscribe";
export const TURNSTILE_HEADER = "x-turnstile-token";
export const SITEVERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify";
/** Why an invitation to open an account was shown: PromptReason of the API. */
export const PROMPT_REASONS = [
  "header",
  "advisor_quota",
  "advisor_budget",
  "follow",
  "saved_search",
  "topic",
  "save_note",
  "sync",
] as const;
/** What POST /events counts (SPEC 16); the API's EventKind. */
export const EVENT_KINDS = ["view", "site", "whatsapp", "tour", "video", "plan", "advisor_link"] as const;
export const MAX_EVENT_BYTES = 256;
const PROJECT_SLUG = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
// Crawlers, link previews, monitors and scripts that say what they are. One that lies passes:
// the limit per IP is what stops it. Cubot makes phones.
const BOT_AGENT =
  /(?<!cu)bot(?:\b|_)|crawl|spider|slurp|preview|facebookexternalhit|whatsapp\/|headless|lighthouse|pingdom|uptime|monitor|curl|wget|python|httpx|go-http-client|java\/|okhttp|axios|node-fetch|undici/i;
// Turnstile's documented maximum; a longer one is refused without asking Cloudflare.
const MAX_TOKEN_LENGTH = 2048;
// The only client headers the API needs; cookies and the rest never leave the edge.
const FORWARDED_HEADERS = ["content-type", "accept"] as const;
// Public and already in the static site; the detail is not here, see cacheControl. The
// minimum wages change once a year, so a day is enough (SPEC 15b).
const CACHED_PATHS = new Map([
  ["/projects", 300],
  ["/developers", 300],
  ["/minimum-wages", 86_400],
]);
// What each route of the account takes besides reading.
const ACCOUNT_METHODS: readonly (readonly [RegExp, readonly string[]])[] = [
  [/^\/me$/, ["POST", "PATCH", "DELETE"]],
  [/^\/me\/follows\/[a-z0-9-]+$/, ["PUT", "DELETE"]],
  [/^\/me\/searches$/, ["POST"]],
  [/^\/me\/searches\/[0-9a-f-]{36}$/, ["DELETE"]],
  [/^\/me\/alerts$/, ["PUT"]],
  [/^\/me\/(finances|profile)$/, ["PUT", "DELETE"]],
  [/^\/me\/notes$/, ["POST"]],
  [/^\/me\/notes\/[0-9a-f-]{36}$/, ["DELETE"]],
  [/^\/me\/permissions\/(account_sync|advisor_profile)$/, ["PUT", "DELETE"]],
];
const POST_PATHS = [STREAM_PATH, CHAT_PATH, CONSENTS_PATH, EVENTS_PATH, UNSUBSCRIBE_PATH];
// Lambda and its function URL add request ids and traces: they say what runs behind the edge.
const AWS_HEADER_PREFIXES = ["x-amzn-", "x-amz-"] as const;

/** The API path of a request path: "/api/projects" -> "/projects". Null when there is none. */
export function apiPath(pathname: string): string | null {
  if (!pathname.startsWith(`${API_PREFIX}/`)) return null;
  const path = pathname.slice(API_PREFIX.length);
  return path === "/" ? null : path;
}

/** Whether an API path is the account's, which needs a session. */
export function isAccountPath(path: string): boolean {
  return path === ME_PATH || path.startsWith(`${ME_PATH}/`);
}

/** The methods an API path takes, for the bridge and its `Allow` header. */
export function allowedMethods(path: string): string[] {
  const reading = ["GET", "HEAD"];
  if (!isAccountPath(path)) return [...reading, "POST"];
  return [...reading, ...(ACCOUNT_METHODS.find(([route]) => route.test(path))?.[1] ?? [])];
}

/** Whether the bridge lets this method through to this API path. */
export function isAllowed(method: string, path: string): boolean {
  if (method === "POST" && !isAccountPath(path)) return POST_PATHS.includes(path);
  return allowedMethods(path).includes(method);
}

/**
 * The headers sent to the API: two of the client's, plus the origin secret and its IP. The
 * session goes only where it is read: /projects is cached and must not vary per person.
 */
export function forwardHeaders(
  client: Headers,
  originSecret: string,
  clientIp: string,
  path: string,
): Headers {
  const headers = new Headers();
  for (const name of FORWARDED_HEADERS) {
    const value = client.get(name);
    if (value !== null) headers.set(name, value);
  }
  const session = client.get("authorization");
  if (session !== null && (isAccountPath(path) || path === STREAM_PATH)) {
    headers.set("authorization", session);
  }
  headers.set("x-origin-secret", originSecret);
  headers.set("x-client-ip", clientIp);
  return headers;
}

/**
 * Cache-Control of an API response: five minutes for a 200 of the list and the developers,
 * a day for the minimum wages, no-store for everything else. Never the detail: a cached
 * /projects/{slug} would skip its rate limit per IP, the one that protects the price history.
 */
export function cacheControl(method: string, path: string, status: number): string {
  const read = method === "GET" || method === "HEAD";
  const maxAge = CACHED_PATHS.get(path);
  return read && status === 200 && maxAge !== undefined ? `public, max-age=${maxAge}` : "no-store";
}

/**
 * Ask Cloudflare whether a Turnstile token is valid for this client. Tokens are single use
 * and expire after 300 s. False when there is no token, it is too long or the check fails.
 */
export async function verifyTurnstile(
  token: string | null,
  clientIp: string,
  secret: string,
  fetchFn: Fetch,
): Promise<boolean> {
  if (!token || token.length > MAX_TOKEN_LENGTH) return false;
  const body = new FormData();
  body.set("secret", secret);
  body.set("response", token);
  body.set("remoteip", clientIp);
  try {
    const response = await fetchFn(SITEVERIFY_URL, { method: "POST", body });
    if (!response.ok) return false;
    const outcome: unknown = await response.json();
    return typeof outcome === "object" && outcome !== null && "success" in outcome
      ? outcome.success === true
      : false;
  } catch {
    // Cloudflare unreachable: refuse, as with a bad token. The person can retry.
    return false;
  }
}

/** Whether a user agent says it is not a person's browser; a missing one counts as a bot. */
export function isBot(userAgent: string | null): boolean {
  return !userAgent || BOT_AGENT.test(userAgent);
}

/**
 * The event of a body, rebuilt with only its two fields; null if it is too long or not one.
 * It is of a project (SPEC 16) or an invitation to open an account (SPEC 17a).
 */
export function parseEvent(body: string): string | null {
  if (new TextEncoder().encode(body).length > MAX_EVENT_BYTES) return null;
  let value: unknown;
  try {
    value = JSON.parse(body);
  } catch {
    return null;
  }
  if (typeof value !== "object" || value === null) return null;
  if ("site" in value && "detail" in value) {
    const reason = PROMPT_REASONS.find((name) => name === value.detail);
    if (value.site !== "auth_prompt" || reason === undefined) return null;
    return JSON.stringify({ site: "auth_prompt", detail: reason });
  }
  if (!("project" in value) || !("kind" in value)) return null;
  const { project, kind } = value;
  if (typeof project !== "string" || !PROJECT_SLUG.test(project)) return null;
  const known = EVENT_KINDS.find((name) => name === kind);
  return known === undefined ? null : JSON.stringify({ project, kind: known });
}

/** The API's response headers without AWS's own (x-amzn-*, x-amz-*), and with our Cache-Control. */
export function responseHeaders(upstream: Headers, cache: string): Headers {
  const headers = new Headers();
  upstream.forEach((value, name) => {
    if (!AWS_HEADER_PREFIXES.some((prefix) => name.toLowerCase().startsWith(prefix))) {
      headers.append(name, value);
    }
  });
  headers.set("cache-control", cache);
  return headers;
}

function json(status: number, detail: string, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify({ detail }), {
    status,
    headers: { "content-type": "application/json", "cache-control": "no-store", ...headers },
  });
}

/** Bridge one /api/* request to the API, or refuse it at the edge. */
export async function handleApi(request: Request, env: Env, fetchFn: Fetch): Promise<Response> {
  const url = new URL(request.url);
  const path = apiPath(url.pathname);
  if (path === null) return json(404, "Not Found");
  if (!isAllowed(request.method, path)) {
    return json(405, "Method Not Allowed", { allow: allowedMethods(path).join(", ") });
  }
  // The JSON endpoint has no Turnstile; the site only uses the stream.
  if (request.method === "POST" && path === CHAT_PATH) return json(403, "forbidden");

  const account = isAccountPath(path);
  // Refused here, so it never wakes the Lambda; whether the token is good, the API says.
  if (account && !request.headers.has("authorization")) {
    return json(401, "sign in required", { "www-authenticate": "Bearer" });
  }

  const clientIp = request.headers.get("cf-connecting-ip") ?? "";
  let body: BodyInit | null = ["POST", "PUT", "PATCH"].includes(request.method) ? request.body : null;
  if (request.method === "POST" && path === EVENTS_PATH) {
    // No Turnstile: a beacon cannot solve one. A declared length over the limit is not read.
    if (Number(request.headers.get("content-length") ?? 0) > MAX_EVENT_BYTES) return json(413, "body too large");
    const event = parseEvent(await request.text());
    if (event === null) return json(422, "invalid event");
    // Answered like a counted one: a crawler that runs the page has nothing to retry.
    if (isBot(request.headers.get("user-agent"))) return new Response(null, { status: 204 });
    body = event;
  } else if (request.method === "POST" && path === UNSUBSCRIBE_PATH) {
    // No Turnstile: a mail client cannot solve one. The signed token in the URL is the proof.
    body = null;
  } else if (request.method === "POST" && !account) {
    // Not for /me*: whoever has a session already passed Turnstile or Google.
    const token = request.headers.get(TURNSTILE_HEADER);
    if (!(await verifyTurnstile(token, clientIp, env.TURNSTILE_SECRET_KEY, fetchFn))) {
      return json(403, "turnstile failed");
    }
  }

  const head = request.method === "HEAD";
  let upstream: Response;
  try {
    upstream = await fetchFn(`${env.API_ORIGIN}${path}${url.search}`, {
      // FastAPI answers HEAD with 405 on its GET routes: ask with GET, return only the headers.
      method: head ? "GET" : request.method,
      headers: forwardHeaders(request.headers, env.ORIGIN_SECRET, clientIp, path),
      body,
      redirect: "manual",
    });
  } catch {
    // The function URL did not answer: JSON the site can read, not Cloudflare's 1101 page.
    return json(502, "upstream unavailable");
  }
  // The body is passed on as a stream, never read: the advisor's steps arrive as they happen.
  const headers = responseHeaders(
    upstream.headers,
    cacheControl(request.method, path, upstream.status),
  );
  if (head) await upstream.body?.cancel();
  return new Response(head ? null : upstream.body, {
    status: upstream.status,
    statusText: upstream.statusText,
    headers,
  });
}
