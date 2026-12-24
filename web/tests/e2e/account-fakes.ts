// Someone with an account, for the tests: Supabase Auth, Google's script and our /me simulated, so
// none of them reaches the network (SPEC 17a), with what the account follows, is told and keeps
// (SPEC 17b).
import AxeBuilder from "@axe-core/playwright";

import type {
  Alerts,
  Follow,
  Note,
  Permission,
  SavedProfile,
  SavedSearch,
  SavedSimulation,
} from "../../src/lib/account/api";
import { expect, type Page, POLICY_IN_FORCE, type Route } from "./fixtures";

export const ID = "0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d";
export const EMAIL = "ana@ejemplo.com";
export const CODE = "123456";
// The API's hash of legal/notices/account/v1.es.md (migration 0017).
export const NOTICE_HASH = "76f98214b84ef30f49c3ce1fe533ef9e834e1a0925a43a916205859b8ab86a94";

// Draws a button that signs in, as Google's iframe would after its own window.
const FAKE_GOOGLE = `
window.google = { accounts: { id: {
  initialize(options) { window.__google = options; },
  renderButton(container, options) {
    window.__googleButton = options;
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "Continuar con Google";
    button.onclick = () => window.__google.callback({ credential: "google-id-token" });
    container.append(button);
  },
} } };
`;

type Recorded = { method: string; path: string; body: Record<string, unknown> | null; authorization: string | undefined };
type Options = {
  /** Whether GET /me finds an account from the start. */
  account?: boolean;
  /** Google's name for this person. */
  givenName?: string;
  /** Answers instead of the usual one, by "METHOD path", in order. */
  replies?: Record<string, { status: number; json: unknown }[]>;
  /** What the account follows and is told, from the start (SPEC 17b). */
  follows?: Follow[];
  searches?: SavedSearch[];
  alerts?: Partial<Alerts>;
  /** What the account keeps, from the start (SPEC 17b, part B). */
  simulation?: SavedSimulation;
  profile?: SavedProfile;
  notes?: Note[];
  permissions?: Permission[];
};

/** The day of everything the simulated API saves. */
export const NOW = "2026-12-24T15:00:00Z";

/** A yes, or a withdrawal, in the account. */
export const permission = (
  purpose_code: "account_sync" | "advisor_profile",
  version: number,
  granted = true,
): Permission => ({
  id: "22222222-2222-4333-8444-555555555555",
  purpose_code,
  purpose_version: version,
  policy_version: POLICY_IN_FORCE.version,
  granted,
  created_at: NOW,
});

export const CORS = {
  "access-control-allow-origin": "*",
  "access-control-allow-headers": "*, authorization",
  "access-control-allow-methods": "*",
  // auth-js reads the error's code only from an API of this version on.
  "access-control-expose-headers": "X-Supabase-Api-Version",
  "x-supabase-api-version": "2024-01-01",
};

export function me(name: string, permissions: Permission[] = []) {
  return {
    id: ID,
    display_name: name,
    email: EMAIL,
    sign_in_methods: ["email"],
    permissions: [
      {
        id: "11111111-2222-4333-8444-555555555555",
        purpose_code: "account",
        purpose_version: 1,
        policy_version: POLICY_IN_FORCE.version,
        granted: true,
        created_at: "2026-12-23T15:00:00Z",
      },
      ...permissions,
    ],
    created_at: "2026-12-23T15:00:00Z",
  };
}

/** Simulates Supabase Auth, Google and /me, and records what they were asked. */
export async function simulate(
  page: Page,
  options: Options = {},
) {
  const { account = false, givenName, replies = {}, follows = [], searches = [], alerts = {} } = options;
  let followed = follows;
  let saved = searches;
  let told: Alerts = {
    projects: true,
    searches: true,
    subsidy: false,
    wage: false,
    frequency: "weekly",
    permission: "none",
    paused_reason: null,
    ...alerts,
  };
  let simulation = options.simulation ?? null;
  let profile = options.profile ?? null;
  let notes = options.notes ?? [];
  let permissions = options.permissions ?? [];
  const allowed = (purpose: string) => permissions.findLast((p) => p.purpose_code === purpose)?.granted === true;
  const requests: Recorded[] = [];
  let name: string | null = account ? "Ana" : null;
  let sessions = 0;
  const session = () => ({
    access_token: `access-${(sessions += 1)}`,
    token_type: "bearer",
    expires_in: 3600,
    expires_at: Math.floor(Date.now() / 1000) + 3600,
    refresh_token: `refresh-${sessions}`,
    user: { id: ID, email: EMAIL, aud: "authenticated", app_metadata: {}, user_metadata: givenName ? { given_name: givenName } : {} },
  });
  const answer = async (route: Route, path: string, usual: () => { status: number; json?: unknown }) => {
    const request = route.request();
    if (request.method() === "OPTIONS") return route.fulfill({ status: 204, headers: CORS });
    requests.push({
      method: request.method(),
      path,
      body: request.postDataJSON() as Record<string, unknown> | null,
      authorization: request.headers().authorization,
    });
    const reply = replies[`${request.method()} ${path}`]?.shift() ?? usual();
    await route.fulfill({
      status: reply.status,
      headers: CORS,
      ...(reply.json === undefined ? {} : { json: reply.json }),
    });
  };
  await page.route("https://accounts.google.com/gsi/client", (route) =>
    route.fulfill({ contentType: "text/javascript", body: FAKE_GOOGLE }),
  );
  await page.route("**/auth/v1/**", (route) => {
    const path = new URL(route.request().url()).pathname.replace("/auth/v1", "");
    return answer(route, path, () => {
      if (path === "/otp") return { status: 200, json: {} };
      if (path === "/logout") return { status: 204 };
      if (path === "/verify" && route.request().postDataJSON().token !== CODE) {
        return { status: 403, json: { code: "otp_expired", message: "Token has expired or is invalid" } };
      }
      return { status: 200, json: session() };
    });
  });
  const user = async (route: Route) =>
    answer(route, "/me", () => {
      const method = route.request().method();
      if (method === "DELETE") {
        name = null;
        return { status: 200, json: { id: ID, deleted_at: "2026-12-23T16:00:00Z" } };
      }
      if (method === "GET") return name ? { status: 200, json: me(name, permissions) } : { status: 404, json: { detail: "no account" } };
      name = String(route.request().postDataJSON().display_name);
      return { status: method === "POST" ? 201 : 200, json: me(name, permissions) };
    });
  await page.route(/:\d+\/me$/, user);
  await page.route(/:\d+\/me\/export$/, (route) =>
    answer(route, "/me/export", () => ({ status: 200, json: { account: { display_name: name }, permissions: [] } })),
  );
  // What the account follows and is told (SPEC 17b), kept as the API would.
  await page.route(/:\d+\/me\/(follows|searches|alerts)(\/[a-z0-9-]+)?$/, (route) => {
    const method = route.request().method();
    const path = new URL(route.request().url()).pathname;
    const [, , kind, key = ""] = path.split("/");
    return answer(route, path, () => {
      const body = route.request().postDataJSON();
      if (kind === "follows") {
        if (method === "GET") return { status: 200, json: { follows: followed } };
        followed = followed.filter(({ slug }) => slug !== key);
        const now = { slug: key, followed_at: "2026-12-24T15:00:00Z", last_change: null };
        if (method === "PUT") followed = [now, ...followed];
        return { status: 204 };
      }
      if (kind === "searches") {
        if (method === "GET") return { status: 200, json: { searches: saved } };
        if (method === "DELETE") {
          saved = saved.filter(({ id }) => id !== key);
          return { status: 204 };
        }
        const search = {
          ...body,
          id: "99999999-2222-4333-8444-555555555555",
          matching: 1,
          latest_match: null,
          created_at: "2026-12-24T15:00:00Z",
        };
        saved = [search, ...saved];
        return { status: 201, json: search };
      }
      if (method === "PUT") {
        const { answer: said, resume, ...choices } = body;
        const permission = said ? (said.granted ? "granted" : "refused") : told.permission;
        told = { ...choices, permission, paused_reason: resume ? null : told.paused_reason };
      }
      return { status: 200, json: told };
    });
  });
  // What the account keeps (SPEC 17b, part B), with the permission the API asks for.
  await page.route(/:\d+\/me\/(finances|profile|notes|permissions)(\/[a-z0-9_-]+)?$/, (route) => {
    const method = route.request().method();
    const path = new URL(route.request().url()).pathname;
    const [, , kind, key = ""] = path.split("/");
    return answer(route, path, () => {
      const body = route.request().postDataJSON();
      if (kind === "permissions") {
        const purpose = key as "account_sync" | "advisor_profile";
        const said = permission(purpose, body?.purpose_version ?? 1, method === "PUT");
        permissions = [...permissions, said];
        if (method === "PUT") return { status: 200, json: said };
        if (purpose === "account_sync") simulation = profile = null;
        return { status: 204 };
      }
      if (kind === "notes") {
        if (method === "GET") return { status: 200, json: { notes } };
        if (method === "DELETE") {
          notes = notes.filter(({ id }) => id !== key);
          return { status: 204 };
        }
        const note = { ...body, id: `33333333-2222-4333-8444-${String(notes.length).padStart(12, "0")}`, saved_at: NOW };
        notes = [note, ...notes];
        return { status: 201, json: note };
      }
      if (method === "GET") {
        return { status: 200, json: kind === "finances" ? { simulation } : { profile } };
      }
      if (method === "DELETE") {
        if (kind === "finances") simulation = null;
        else profile = null;
        return { status: 204 };
      }
      if (!allowed("account_sync")) return { status: 403, json: { detail: "account_sync permission required" } };
      const saved = { ...body, saved_at: NOW };
      if (kind === "finances") simulation = saved;
      else profile = saved;
      return { status: 200, json: saved };
    });
  });
  const to = (method: string, path: string) => requests.filter((r) => r.method === method && r.path === path);
  return { requests, to };
}

/** Leaves someone signed in before the first page loads. */
export async function signedIn(page: Page) {
  await page.addInitScript(
    ([id]) => {
      if (sessionStorage.getItem("session-seeded")) return;
      sessionStorage.setItem("session-seeded", "1");
      localStorage.setItem("sobreplano.cuenta.v1", JSON.stringify({ id, displayName: "Ana" }));
      localStorage.setItem(
        "sobreplano.sesion.v1",
        JSON.stringify({
          access_token: "access-0",
          refresh_token: "refresh-0",
          token_type: "bearer",
          expires_in: 3600,
          expires_at: Math.floor(Date.now() / 1000) + 3600,
          user: { id, email: "ana@ejemplo.com", user_metadata: {} },
        }),
      );
    },
    [ID] as const,
  );
}

export const dialog = (page: Page, name: string) => page.getByRole("dialog", { name });
export const signInButton = (page: Page) => page.getByRole("banner").getByRole("button", { name: "Ingresar" });
export const accountMenu = (page: Page) => page.locator("[data-account-menu]");

export async function expectNoViolations(page: Page) {
  const results = await new AxeBuilder({ page }).analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(", ")}`)).toEqual([]);
}

export async function toCode(page: Page) {
  const first = dialog(page, "Ingresa o crea tu cuenta");
  await first.getByLabel("Correo electrónico").fill(EMAIL);
  await first.getByRole("button", { name: "Continuar", exact: true }).click();
  const second = dialog(page, "Revisa tu correo");
  await expect(second.getByLabel("Código")).toBeFocused();
  return second;
}
