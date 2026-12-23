// Accounts (SPEC 17a) in the browser, with Supabase Auth, Google's script and our /me simulated:
// no test reaches them. The site must be built with accounts on (docs/frontend.md).
import AxeBuilder from "@axe-core/playwright";
import { readFileSync } from "node:fs";
import { expect, FAKE_TOKEN, hydrated, PAGES, type Page, type Route, settle, test, VIEWPORTS } from "./fixtures";

const ID = "0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d";
const EMAIL = "ana@ejemplo.com";
const CODE = "123456";
// The API's hash of legal/notices/account/v1.es.md (migration 0017).
const NOTICE_HASH = "76f98214b84ef30f49c3ce1fe533ef9e834e1a0925a43a916205859b8ab86a94";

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
};

const CORS = {
  "access-control-allow-origin": "*",
  "access-control-allow-headers": "*, authorization",
  "access-control-allow-methods": "*",
  // auth-js reads the error's code only from an API of this version on.
  "access-control-expose-headers": "X-Supabase-Api-Version",
  "x-supabase-api-version": "2024-01-01",
};

function me(name: string) {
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
        policy_version: 3,
        granted: true,
        created_at: "2026-12-23T15:00:00Z",
      },
    ],
    created_at: "2026-12-23T15:00:00Z",
  };
}

/** Simulates Supabase Auth, Google and /me, and records what they were asked. */
async function simulate(page: Page, { account = false, givenName, replies = {} }: Options = {}) {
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
      if (method === "GET") return name ? { status: 200, json: me(name) } : { status: 404, json: { detail: "no account" } };
      name = String(route.request().postDataJSON().display_name);
      return { status: method === "POST" ? 201 : 200, json: me(name) };
    });
  await page.route(/:\d+\/me$/, user);
  await page.route(/:\d+\/me\/export$/, (route) =>
    answer(route, "/me/export", () => ({ status: 200, json: { account: { display_name: name }, permissions: [] } })),
  );
  const to = (method: string, path: string) => requests.filter((r) => r.method === method && r.path === path);
  return { requests, to };
}

/** Leaves someone signed in before the first page loads. */
async function signedIn(page: Page) {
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

const dialog = (page: Page, name: string) => page.getByRole("dialog", { name });
const signInButton = (page: Page) => page.getByRole("banner").getByRole("button", { name: "Ingresar" });
const accountMenu = (page: Page) => page.locator("[data-account-menu]");

async function expectNoViolations(page: Page) {
  const results = await new AxeBuilder({ page }).analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(", ")}`)).toEqual([]);
}

async function toCode(page: Page) {
  const first = dialog(page, "Ingresa o crea tu cuenta");
  await first.getByLabel("Correo electrónico").fill(EMAIL);
  await first.getByRole("button", { name: "Continuar", exact: true }).click();
  const second = dialog(page, "Revisa tu correo");
  await expect(second.getByLabel("Código")).toBeFocused();
  return second;
}

test.describe("the sign-in window", () => {
  test("creates an account with a code, without leaving the page", async ({ page }) => {
    const api = await simulate(page);
    await page.goto(PAGES.terms);
    await signInButton(page).click();
    await expect(dialog(page, "Ingresa o crea tu cuenta").getByLabel("Correo electrónico")).toBeFocused();
    const second = await toCode(page);
    expect(api.to("POST", "/otp")[0]?.body).toMatchObject({
      email: EMAIL,
      create_user: true,
      gotrue_meta_security: { captcha_token: `${FAKE_TOKEN}-1` },
    });
    await expect(second).toContainText(`${EMAIL}. Vence en 10 minutos.`);
    await expect(second.getByRole("button", { name: /^Reenviar en 0:\d\d$/ })).toBeDisabled();

    // A pasted code with spaces goes by itself at the sixth digit.
    await second.getByLabel("Código").fill("123 456");
    const third = dialog(page, "Termina de crear tu cuenta");
    await expect(third.getByLabel("¿Cómo te llamamos?")).toBeFocused();
    const create = third.getByRole("button", { name: "Crear mi cuenta" });
    await third.getByLabel("¿Cómo te llamamos?").fill("Ana");
    await expect(create).toBeDisabled();
    await expect(third.getByRole("checkbox")).toHaveCount(2);
    for (const box of await third.getByRole("checkbox").all()) await expect(box).not.toBeChecked();
    await third.getByLabel(/^Autorizo que Sobreplano trate mi correo/).check();
    await expect(create).toBeDisabled();
    await third.getByLabel("Confirmo que soy mayor de 18 años.").check();
    await create.click();

    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expect(page).toHaveURL(/\/terminos\/$/);
    await expect(accountMenu(page)).toContainText("Ana");
    await expect(accountMenu(page).locator("summary")).toBeFocused();
    await expect(signInButton(page)).toHaveCount(0);
    await expect(page.getByRole("banner").getByRole("link", { name: "Ver proyectos" })).toHaveCount(0);
    expect(api.to("POST", "/me")[0]?.body).toEqual({
      display_name: "Ana",
      reason: "header",
      purpose_version: 1,
      notice_version: 1,
      notice_hash: NOTICE_HASH,
      policy_version: 3,
      granted: true,
      age_confirmed: true,
      locale: "es",
    });
    // The session lasts to the next page.
    await page.goto(PAGES.developers);
    await expect(accountMenu(page)).toContainText("Ana");
  });

  test("lets an account in without the last screen, the same second screen as for a new email", async ({ page }) => {
    const api = await simulate(page, { account: true });
    await page.goto(PAGES.terms);
    await signInButton(page).click();
    await (await toCode(page)).getByLabel("Código").fill(CODE);
    await expect(accountMenu(page)).toContainText("Ana");
    expect(api.to("POST", "/me")).toHaveLength(0);
  });

  test("with Google suggests the first name and sends Supabase the nonce of the hash", async ({ page }) => {
    const api = await simulate(page, { givenName: "Ana" });
    await page.goto(PAGES.terms);
    await signInButton(page).click();
    await page.getByRole("button", { name: "Continuar con Google" }).click();
    await expect(dialog(page, "Termina de crear tu cuenta").getByLabel("¿Cómo te llamamos?")).toHaveValue("Ana");
    const body = api.to("POST", "/token")[0]?.body as { id_token: string; nonce: string };
    expect(body.id_token).toBe("google-id-token");
    expect(body).not.toHaveProperty("gotrue_meta_security.captcha_token");
    const google = await page.evaluate(async (nonce) => {
      const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(nonce));
      const hash = [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
      const { __google, __googleButton } = window as unknown as Record<string, Record<string, unknown>>;
      return { matches: __google?.nonce === hash, button: __googleButton };
    }, body.nonce);
    expect(google.matches).toBe(true);
    expect(google.button).toMatchObject({ type: "standard", theme: "outline", size: "large", text: "continue_with", locale: "es" });
  });

  test("leaves Google's layer over the iframe tappable, as Safari needs, and hides its stand-in", async ({ page }) => {
    await simulate(page);
    await page.route("https://accounts.google.com/gsi/client", (route) =>
      route.fulfill({
        contentType: "text/javascript",
        body: `window.google = { accounts: { id: { initialize() {}, renderButton(container) {
          container.innerHTML = '<div role="button">Provisional</div>'
            + '<div id="gsi-wrapper"><iframe srcdoc="Google"></iframe><div role="button" tabindex="0">Capa</div></div>';
          container.querySelector("iframe ~ div").addEventListener("click", () => { window.__tapped = true; });
        } } } };`,
      }),
    );
    await page.goto(PAGES.terms);
    await signInButton(page).click();
    const google = page.getByTestId("google");
    await expect(google.getByText("Capa")).toHaveCSS("visibility", "visible");
    await expect(google.getByText("Provisional")).toHaveCSS("visibility", "hidden");
    await google.getByText("Capa").dispatchEvent("click");
    expect(await page.evaluate(() => (window as unknown as { __tapped?: boolean }).__tapped)).toBe(true);
  });

  test("shows a block until Google's iframe arrives", async ({ page }) => {
    await simulate(page);
    await page.route("https://accounts.google.com/gsi/client", (route) =>
      route.fulfill({
        contentType: "text/javascript",
        body: `window.google = { accounts: { id: { initialize() {}, renderButton(container) {
          window.__draw = () => container.append(Object.assign(document.createElement("iframe"), { srcdoc: "Google" }));
        } } } };`,
      }),
    );
    await page.goto(PAGES.terms);
    await signInButton(page).click();
    await expect(page.getByTestId("google-loading")).toBeVisible();
    await page.waitForFunction(() => "__draw" in window);
    await page.evaluate(() => (window as unknown as { __draw: () => void }).__draw());
    await expect(page.getByTestId("google-loading")).toHaveCount(0);
  });

  test("says a wrong code, a wait and a lost connection in its own words", async ({ page }) => {
    const wait = "For security purposes, you can only request this after 42 seconds.";
    await simulate(page, {
      replies: {
        "POST /otp": [
          { status: 429, json: { code: "over_email_send_rate_limit", message: wait } },
          { status: 500, json: { code: "unexpected_failure", message: "boom" } },
        ],
      },
    });
    await page.goto(PAGES.terms);
    await signInButton(page).click();
    const first = dialog(page, "Ingresa o crea tu cuenta");
    const go = first.getByRole("button", { name: "Continuar", exact: true });
    await first.getByLabel("Correo electrónico").fill("ana@");
    await go.click();
    await expect(first.getByRole("alert")).toHaveText("Escribe un correo como nombre@ejemplo.com.");
    await first.getByLabel("Correo electrónico").fill(EMAIL);
    await go.click();
    await expect(first.getByRole("alert")).toHaveText("Pediste varios códigos. Espera 42 segundos y vuelve a intentar.");
    await go.click();
    await expect(first.getByRole("alert")).toHaveText("No pudimos continuar. Revisa tu conexión y vuelve a intentar.");
    const second = await toCode(page);
    await second.getByLabel("Código").fill("000000");
    await expect(second.getByRole("alert")).toHaveText("El código no es válido o ya venció. Pide uno nuevo.");
  });

  test("closed at the last screen there is no account, and it opens there again", async ({ page }) => {
    const api = await simulate(page);
    await page.goto(PAGES.terms);
    await signInButton(page).click();
    await (await toCode(page)).getByLabel("Código").fill(CODE);
    await expect(dialog(page, "Termina de crear tu cuenta")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expect(signInButton(page)).toBeFocused();
    expect(api.to("POST", "/me")).toHaveLength(0);
    await signInButton(page).click();
    await expect(dialog(page, "Termina de crear tu cuenta")).toBeVisible();
  });

  test.describe("inside Instagram's browser", () => {
    test.use({ userAgent: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) Mobile/22B83 Instagram 360.0.0.30.109" });
    test("there is no Google button and the code works", async ({ page }) => {
      await simulate(page, { account: true });
      const google: string[] = [];
      page.on("request", (r) => r.url().includes("google") && google.push(r.url()));
      await page.goto(PAGES.terms);
      await signInButton(page).click();
      const second = await toCode(page);
      expect(google).toEqual([]);
      await second.getByLabel("Código").fill(CODE);
      await expect(accountMenu(page)).toContainText("Ana");
    });
  });

  for (const [name, viewport] of Object.entries(VIEWPORTS)) {
    test(`has no axe violations on any screen at ${name}`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await simulate(page);
      await page.goto(PAGES.terms);
      if (name === "mobile") await page.locator("[data-site-menu] summary").click();
      await signInButton(page).click();
      await expect(page.getByRole("button", { name: "Continuar con Google" })).toBeVisible();
      await expectNoViolations(page);
      const second = await toCode(page);
      await expectNoViolations(page);
      await second.getByLabel("Código").fill(CODE);
      const notice = page.getByRole("region", { name: "Aviso de tu cuenta" });
      await expect(notice).toBeVisible();
      expect((await notice.boundingBox())?.height).toBeGreaterThanOrEqual(270);
      await expectNoViolations(page);
    });
  }
});

test.describe("no page asks Google, Supabase or Turnstile for anything until the window opens", () => {
  for (const [name, path] of Object.entries(PAGES)) {
    test(name, async ({ page }) => {
      const asked: string[] = [];
      page.on("request", (request) => {
        if (/accounts\.google|challenges\.cloudflare|\/auth\/v1\//.test(request.url())) asked.push(request.url());
      });
      await signedIn(page); // the worst case: with a session there is more to check
      await page.goto(path);
      await settle(page, path);
      await page.waitForLoadState("networkidle");
      expect(asked).toEqual([]);
    });
  }
});

test.describe("/cuenta/", () => {
  const ACCOUNT = "/cuenta/";

  test("is out of the search engines, and asks to sign in", async ({ page }) => {
    await simulate(page, { account: true });
    await page.goto(ACCOUNT);
    await expect(page.locator('meta[name="robots"]')).toHaveAttribute("content", "noindex");
    await page.getByRole("main").getByRole("button", { name: "Ingresar" }).click();
    await (await toCode(page)).getByLabel("Código").fill(CODE);
    await expect(page.getByLabel("Correo electrónico")).toHaveValue(EMAIL);
  });

  test("changes the name, and signs out", async ({ page }) => {
    await signedIn(page);
    const api = await simulate(page, { account: true });
    await page.goto(ACCOUNT);
    await page.getByLabel("Cómo te llamamos").fill("  Ana María ");
    await page.getByRole("button", { name: "Guardar cambios" }).click();
    await expect(page.getByText("Guardamos tu nombre.")).toBeVisible();
    expect(api.to("PATCH", "/me")[0]).toMatchObject({ body: { display_name: "Ana María" }, authorization: "Bearer access-0" });
    await expect(accountMenu(page)).toContainText("Ana María");
    await page.getByRole("main").getByRole("button", { name: "Cerrar sesión" }).click();
    await expect(page.getByText("Ingresa para ver tu cuenta")).toBeVisible();
    await expect(signInButton(page)).toBeVisible();
    expect(await page.evaluate(() => localStorage.getItem("sobreplano.sesion.v1"))).toBeNull();
  });

  test("downloads the data after a new code when the sign-in is old", async ({ page }) => {
    await signedIn(page);
    const api = await simulate(page, {
      account: true,
      replies: { "GET /me/export": [{ status: 403, json: { detail: "recent sign-in required" } }] },
    });
    await page.goto(`${ACCOUNT}#permisos`);
    await expect(page.getByText("Lo autorizaste el 23 dic 2026 · aviso v1 · política v3.")).toBeVisible();
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: "Descargar mis datos" }).click();
    const confirm = dialog(page, "Confirma que eres tú");
    await expect(confirm.getByLabel("Correo electrónico")).toHaveValue(EMAIL);
    await expect(confirm.getByRole("button", { name: "Continuar con Google" })).toHaveCount(0);
    await confirm.getByRole("button", { name: "Enviar código" }).click();
    await dialog(page, "Revisa tu correo").getByLabel("Código").fill(CODE);
    const file = await download;
    expect(file.suggestedFilename()).toBe("sobreplano-mi-cuenta.json");
    expect(JSON.parse(readFileSync(await file.path(), "utf8"))).toEqual({ account: { display_name: "Ana" }, permissions: [] });
    expect(api.to("GET", "/me/export").map((r) => r.authorization)).toEqual(["Bearer access-0", "Bearer access-1"]);
  });

  test("withdrawing the permission deletes the account and leaves its record's id", async ({ page }) => {
    await signedIn(page);
    const api = await simulate(page, { account: true });
    await page.goto(`${ACCOUNT}#permisos`);
    await page.getByRole("button", { name: "Retirar" }).click();
    const sure = dialog(page, "¿Borrar tu cuenta?");
    await sure.getByRole("button", { name: "Cancelar" }).click();
    expect(api.to("DELETE", "/me")).toHaveLength(0);
    await page.getByRole("button", { name: "Retirar" }).click();
    await sure.getByRole("button", { name: "Sí, borrar mi cuenta" }).click();
    await expect(page.getByRole("heading", { name: "Borramos tu cuenta" })).toBeFocused();
    await expect(page.getByText(ID)).toBeVisible();
    await expect(signInButton(page)).toBeVisible();
    await expectNoViolations(page);
  });

  test("after deleting, signing up again shows the new account", async ({ page }) => {
    await signedIn(page);
    const other = { ...me("Berta"), id: "99999999-2222-4333-8444-555555555555" };
    await simulate(page, {
      replies: {
        "GET /me": [
          { status: 200, json: me("Ana") },
          { status: 404, json: { detail: "no account" } },
          { status: 200, json: other },
        ],
        "POST /me": [{ status: 201, json: other }],
      },
    });
    await page.goto(ACCOUNT);
    await page.getByRole("button", { name: "Borrar mi cuenta" }).click();
    await dialog(page, "¿Borrar tu cuenta?").getByRole("button", { name: "Sí, borrar mi cuenta" }).click();
    await expect(page.getByRole("heading", { name: "Borramos tu cuenta" })).toBeVisible();

    await signInButton(page).click();
    await (await toCode(page)).getByLabel("Código").fill(CODE);
    const third = dialog(page, "Termina de crear tu cuenta");
    await third.getByLabel("¿Cómo te llamamos?").fill("Berta");
    for (const box of await third.getByRole("checkbox").all()) await box.check();
    await third.getByRole("button", { name: "Crear mi cuenta" }).click();
    await expect(page.getByLabel("Cómo te llamamos")).toHaveValue("Berta");
    await expect(page.getByRole("heading", { name: "Borramos tu cuenta" })).toHaveCount(0);
  });

  for (const [name, viewport] of Object.entries(VIEWPORTS)) {
    test(`has no axe violations nor sideways scroll at ${name}`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await signedIn(page);
      await simulate(page, { account: true });
      await page.goto(ACCOUNT);
      await expect(page.getByLabel("Cómo te llamamos")).toHaveValue("Ana");
      await expectNoViolations(page);
      await page.getByRole("link", { name: "Permisos y datos" }).click();
      await expect(page.getByRole("button", { name: "Descargar mis datos" })).toBeVisible();
      await expectNoViolations(page);
      await page.setViewportSize({ width: 320, height: 700 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
    });
  }
});

test.describe("the advisor's invitation", () => {
  const ADVISOR = "/asesor/";
  const box = (page: Page) => page.getByLabel("Tu pregunta para el asesor");

  type Reply = { status: number; detail?: string; remaining?: number };
  /** Answers each question with the next reply, and records who asked. */
  async function routeStream(page: Page, replies: Reply[]) {
    const asked: (string | undefined)[] = [];
    await page.route("**/advisor/chat/stream", async (route) => {
      if (route.request().method() === "OPTIONS") return route.fulfill({ status: 204, headers: CORS });
      asked.push(route.request().headers().authorization);
      const reply = replies.shift() ?? { status: 200, remaining: 29 };
      if (reply.status !== 200) {
        return route.fulfill({
          status: reply.status,
          json: { detail: reply.detail ?? "too many requests" },
          headers: { ...CORS, "access-control-expose-headers": "Retry-After", "retry-after": "7200" },
        });
      }
      const answer = {
        thread_id: "6f1c2b9e-1d1e-4c55-9c1b-0b8a4f1d2e3f",
        reply: "Hay dos proyectos.",
        tools_used: [],
        projects: [],
        remaining_today: reply.remaining,
      };
      await route.fulfill({
        headers: { ...CORS, "content-type": "text/event-stream" },
        body: `event: answer\ndata: ${JSON.stringify(answer)}\n\n`,
      });
    });
    return asked;
  }
  async function ask(page: Page, question: string) {
    await box(page).fill(question);
    await box(page).press("Enter");
  }

  test("shows with the last free answer, and the account goes on from there", async ({ page }) => {
    await simulate(page, { account: true });
    const asked = await routeStream(page, [{ status: 200, remaining: 0 }]);
    await page.goto(ADVISOR);
    await hydrated(page);
    await ask(page, "¿Qué hay en Itagüí?");
    await expect(page.getByRole("log").getByText("Hay dos proyectos.")).toBeVisible();
    await expect(page.getByText("Llegaste a las 10 preguntas gratis de hoy desde esta conexión.")).toBeVisible();
    await expect(page.getByRole("link", { name: "Seguir con la búsqueda" })).toHaveAttribute("href", "/proyectos/");
    await expectNoViolations(page);
    await page.getByRole("button", { name: "Crear cuenta o ingresar" }).click();
    await expect(page.getByText("Con tu cuenta gratis tienes 30 preguntas al día.")).toBeVisible();
    await (await toCode(page)).getByLabel("Código").fill(CODE);
    await expect(page.getByText(/^Llegaste a las 10 preguntas/)).toHaveCount(0);
    await expect(box(page)).toBeFocused();
    await ask(page, "¿Y en Envigado?");
    await expect.poll(() => asked).toEqual([undefined, "Bearer access-1"]);
  });

  test("a refused question waits in the box, and the person sends it", async ({ page }) => {
    await simulate(page, { account: true });
    const asked = await routeStream(page, [{ status: 429 }]);
    await page.goto(ADVISOR);
    await hydrated(page);
    await ask(page, "¿Qué hay en Itagüí?");
    await expect(page.getByRole("alert")).toContainText("Llegaste a las 10 preguntas gratis de hoy");
    await page.getByRole("button", { name: "Crear cuenta o ingresar" }).click();
    await (await toCode(page)).getByLabel("Código").fill(CODE);
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expect(box(page)).toHaveValue("¿Qué hay en Itagüí?");
    expect(asked).toHaveLength(1);
  });

  test("the budget without an account invites with its own words", async ({ page }) => {
    await simulate(page);
    await routeStream(page, [{ status: 503, detail: "advisor budget without an account exhausted for today" }]);
    await page.goto(ADVISOR);
    await hydrated(page);
    await ask(page, "Hola");
    await expect(page.getByRole("alert")).toContainText("Con tu cuenta gratis todavía puedes preguntarle hoy.");
    await page.getByRole("button", { name: "Crear cuenta o ingresar" }).click();
    await expect(page.getByText("Con tu cuenta todavía puedes preguntarle hoy.")).toBeVisible();
  });

  test("with an account the limit has no invitation, and a refused session is renewed", async ({ page }) => {
    await signedIn(page);
    await simulate(page, { account: true });
    const asked = await routeStream(page, [{ status: 401 }, { status: 200, remaining: 0 }, { status: 429 }]);
    await page.goto(ADVISOR);
    await hydrated(page);
    await ask(page, "Hola");
    await expect(page.getByRole("log").getByText("Hay dos proyectos.")).toBeVisible();
    expect(asked).toEqual(["Bearer access-0", "Bearer access-1"]);
    await expect(page.getByRole("button", { name: "Crear cuenta o ingresar" })).toHaveCount(0);
    await ask(page, "¿Y ahora?");
    await expect(page.getByRole("alert")).toContainText(/Llegaste a tus 30 preguntas de hoy\. Podrás seguir /);
    await expect(page.getByRole("button", { name: "Crear cuenta o ingresar" })).toHaveCount(0);
  });
});
