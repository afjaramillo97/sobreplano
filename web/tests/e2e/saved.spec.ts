// What an account keeps (SPEC 17b, part B) in the browser, with the account and the advisor
// simulated. The site must be built with accounts and saving on (docs/frontend.md).
import type { Note, SavedProfile, SavedSimulation } from "../../src/lib/account/api";
import {
  accountMenu,
  CODE,
  dialog,
  expectNoViolations,
  NOW,
  permission,
  signedIn,
  simulate,
  toCode,
} from "./account-fakes";
import { expect, hydrated, PAGES, type Page, saveFinances, test, VIEWPORTS } from "./fixtures";

// The API's hashes of legal/notices/account_sync/v1.es.md and advisor_profile/v2.es.md (0020).
const SYNC_HASH = /^49140bcf[0-9a-f]{49}eea80fb$/;
const PROFILE_HASH = "a2f4e56ea248488fdcff14bf281dad6a217c8af8362be717210f2c2f54284cd9";
const INCOME = "Ingreso mensual del hogar";
const SAVINGS = "Ahorro para la cuota inicial";
const HERE = { incomeCop: 8_000_000, savingsCop: 90_000_000 };
const THERE: SavedSimulation = {
  income_cop: 7_200_000,
  savings_cop: 75_000_000,
  vis: false,
  months_to_delivery: null,
  rate_ea_pct: null,
  years: 20,
  down_payment_pct: "30",
  saved_at: "2026-12-10T15:00:00Z",
};
const PROFILE: SavedProfile = { income_bracket: "over_4", caja: "comfama", saved_at: NOW };
const NOTES: Note[] = [
  {
    id: "44444444-2222-4333-8444-555555555555",
    text: "Hay **dos proyectos**:\n\n| Proyecto | Desde |\n| --- | --- |\n| Mirador | $ 244,3 M |",
    answered_on: "2026-12-24",
    projects: ["mirador-de-los-guaduales", "bosque-de-ditaires"],
    saved_at: NOW,
  },
  {
    id: "55555555-2222-4333-8444-555555555555",
    text: "El tope VIS es de 150 salarios mínimos.",
    answered_on: "2026-12-22",
    projects: [],
    saved_at: "2026-12-22T15:00:00Z",
  },
];
const ASK_SIMULATION = "¿Guardamos tu simulación en tu cuenta?";
const TWO = "Tienes dos simulaciones distintas";
const CONFIRM = "¿El asesor puede usar tu perfil en todos tus dispositivos?";
const THREAD = "6f1c2b9e-1d1e-4c55-9c1b-0b8a4f1d2e3f";
const REPLY = "En Itagüí hay un proyecto: Mirador de los Guaduales.";

const line = (page: Page) => page.getByRole("button", { name: "Olvidar mis datos" }).locator("xpath=../..");
const save = (page: Page) => page.getByRole("button", { name: "Guardar en mi cuenta" });
const stored = (page: Page, key: string) =>
  page.evaluate((name) => JSON.parse(localStorage.getItem(name) ?? "null"), key);
const finances = (page: Page) => stored(page, "sobreplano.finanzas.v1");

async function openPage(page: Page, path: string) {
  await page.goto(path);
  await hydrated(page);
}

/** This browser has a profile and said yes to its notice, without an account. */
async function profileHere(page: Page) {
  await page.addInitScript(() => {
    if (sessionStorage.getItem("profile-seeded")) return;
    sessionStorage.setItem("profile-seeded", "1");
    localStorage.setItem(
      "sobreplano.privacidad.v1",
      JSON.stringify({
        subjectRef: "0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d",
        records: [{ id: "e1", at: "2026-12-24T15:00:00Z", version: 2, granted: true }],
        promptDismissed: false,
      }),
    );
    localStorage.setItem("sobreplano.perfil.v1", JSON.stringify({ incomeBracket: "up_to_2", caja: "comfama" }));
  });
}

/** The advisor's stream, answering the same to every question, and what it was sent. */
async function advisor(page: Page) {
  const messages: Record<string, unknown>[] = [];
  await page.route("**/minimum-wages", (route) =>
    route.fulfill({ json: [], headers: { "access-control-allow-origin": "*" } }),
  );
  await page.route("**/advisor/chat/stream", (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    const body = route.request().postDataJSON();
    messages.push(body);
    const data = {
      thread_id: THREAD,
      reply: REPLY,
      tools_used: ["search_projects"],
      projects: ["mirador-de-los-guaduales"],
      remaining_today: 27,
      profile_status: body.profile ? "used" : "not_sent",
    };
    return route.fulfill({
      headers: { "content-type": "text/event-stream", "access-control-allow-origin": "*" },
      body: `event: answer\ndata: ${JSON.stringify(data)}\n\n`,
    });
  });
  return messages;
}

async function askAdvisor(page: Page, question: string) {
  await page.getByLabel("Tu pregunta para el asesor").fill(question);
  await page.getByLabel("Tu pregunta para el asesor").press("Enter");
  await expect(page.locator(".break-words p", { hasText: REPLY }).last()).toBeVisible();
}

test.describe("the simulation", () => {
  test("signing up uploads nothing; the permission is asked on the tap, and “Ahora no” sends nothing", async ({
    page,
  }) => {
    const api = await simulate(page);
    await saveFinances(page, HERE);
    await openPage(page, PAGES.calculator);
    await expect(line(page)).toContainText("Tu simulación está solo en este navegador.");
    await save(page).click();
    await expect(dialog(page, "Ingresa o crea tu cuenta")).toContainText("tienes tus datos en todos tus dispositivos");
    await (await toCode(page)).getByLabel("Código").fill(CODE);
    const third = dialog(page, "Termina de crear tu cuenta");
    await third.getByLabel("¿Cómo te llamamos?").fill("Ana");
    await expect(third.getByRole("checkbox")).toHaveCount(2); // once the notice has loaded
    for (const box of await third.getByRole("checkbox").all()) await box.check();
    await third.getByRole("button", { name: "Crear mi cuenta" }).click();

    const question = dialog(page, ASK_SIMULATION);
    await expect(question).toBeVisible();
    await expect(question.getByRole("checkbox")).toHaveCount(1);
    await expect(question.getByRole("checkbox")).not.toBeChecked();
    await expect(question.getByRole("button", { name: "Sí, guardar" })).toBeDisabled();
    await question.getByRole("button", { name: "Ahora no" }).click();
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expect(save(page)).toBeFocused();
    // Signing up, and the no, left the account empty.
    expect(api.requests.filter(({ method, path }) => method === "PUT" || (method === "POST" && path === "/me/notes"))).toEqual([]);
    const sent = JSON.stringify(api.requests);
    expect(sent).not.toContain("8000000");
    expect(sent).not.toContain("90000000");
  });

  test("saves with the permission, says when it changed and goes up only with another tap", async ({ page }) => {
    const api = await simulate(page, { account: true });
    await signedIn(page);
    await saveFinances(page, HERE);
    await openPage(page, PAGES.calculator);
    await save(page).click();
    const question = dialog(page, ASK_SIMULATION);
    await question.getByRole("checkbox").check();
    await question.getByRole("button", { name: "Sí, guardar" }).click();
    await expect(page.getByText("Guardada en tu cuenta el 24 dic 2026")).toBeFocused();
    expect(api.to("PUT", "/me/permissions/account_sync")[0]?.body).toMatchObject({
      purpose_version: 1,
      notice_hash: expect.stringMatching(SYNC_HASH),
      granted: true,
      locale: "es",
    });
    expect(api.to("PUT", "/me/finances").map(({ body }) => body)).toEqual([
      {
        income_cop: 8_000_000,
        savings_cop: 90_000_000,
        vis: false,
        months_to_delivery: null,
        rate_ea_pct: null,
        years: 20,
        down_payment_pct: 30,
      },
    ]);

    await page.getByLabel(INCOME).fill("9000000");
    await expect(line(page)).toContainText(
      "Cambiaste tu simulación después de guardarla. Tu cuenta todavía tiene la del 24 dic 2026.",
    );
    await page.reload();
    await hydrated(page);
    const update = page.getByRole("button", { name: "Actualizar en mi cuenta" });
    await expect(update).toBeVisible();
    await expect(page.getByRole("dialog")).toHaveCount(0); // its own version: nothing to choose
    expect(api.to("PUT", "/me/finances")).toHaveLength(1);
    await update.click();
    await expect(page.getByText("Guardada en tu cuenta el 24 dic 2026")).toBeVisible();
    expect(api.to("PUT", "/me/finances")[1]?.body).toMatchObject({ income_cop: 9_000_000 });
    expect(api.to("PUT", "/me/permissions/account_sync")).toHaveLength(1);
  });

  test("“Olvidar mis datos” clears the browser and leaves the account; “Borrar”, the other way round", async ({
    page,
  }) => {
    const api = await simulate(page, {
      account: true,
      simulation: { ...THERE, income_cop: 8_000_000, savings_cop: 90_000_000 },
      permissions: [permission("account_sync", 1)],
    });
    await signedIn(page);
    await saveFinances(page, HERE);
    await openPage(page, PAGES.calculator);
    await expect(line(page)).toContainText("“Olvidar mis datos” borra solo la copia de este navegador.");
    await page.goto("/cuenta/#guardado");
    const main = page.getByRole("main");
    await main.getByRole("button", { name: "Borrar tu simulación" }).click();
    await expect(main.getByText(/^Borramos tu simulación de tu cuenta/)).toBeFocused();
    await expect(main).toContainText("Todavía no la guardas en tu cuenta.");
    expect(api.to("DELETE", "/me/finances")).toHaveLength(1);
    expect(await finances(page)).toMatchObject(HERE);

    await openPage(page, PAGES.calculator);
    await expect(line(page)).toContainText("Tu simulación está solo en este navegador.");
    await save(page).click();
    await expect(page.getByText("Guardada en tu cuenta el 24 dic 2026")).toBeVisible();
    await page.getByRole("button", { name: "Olvidar mis datos" }).click();
    await expect(page.getByLabel(INCOME)).toHaveValue("");
    expect(await finances(page)).toBeNull();
    expect(api.to("DELETE", "/me/finances")).toHaveLength(1);
  });

  test("with two versions none comes chosen, and “Decidir después” changes neither", async ({ page }) => {
    const api = await simulate(page, {
      account: true,
      simulation: THERE,
      permissions: [permission("account_sync", 1)],
    });
    await signedIn(page);
    await saveFinances(page, HERE);
    await openPage(page, PAGES.calculator);
    const two = dialog(page, TWO);
    await expect(two).toContainText("Elige con cuál te quedas. La otra se reemplaza.");
    const radios = two.getByRole("radio");
    await expect(radios).toHaveCount(2);
    for (const radio of await radios.all()) await expect(radio).not.toBeChecked();
    await expect(two).toContainText("10 dic 2026");
    await expect(two).toContainText(/Lo demás es igual: No VIS, 20 años y 30\s% de cuota inicial\./);
    await expect(two.getByRole("button", { name: "Usar esta simulación" })).toBeDisabled();
    await two.getByRole("button", { name: "Decidir después" }).click();
    await expect(page.getByLabel(INCOME)).toHaveValue("8.000.000");
    expect(await finances(page)).toMatchObject(HERE);
    expect(api.requests.filter(({ method }) => method !== "GET")).toEqual([]);

    // The button opens the same window: neither replaces the other by itself.
    await save(page).click();
    await dialog(page, TWO).getByRole("radio", { name: "En tu cuenta" }).check();
    await dialog(page, TWO).getByRole("button", { name: "Usar esta simulación" }).click();
    await expect(page.getByLabel(INCOME)).toHaveValue("7.200.000");
    await expect(page.getByLabel(SAVINGS)).toHaveValue("75.000.000");
    await expect(line(page)).toContainText("Guardada en tu cuenta el 10 dic 2026");
    expect(await finances(page)).toMatchObject({ incomeCop: 7_200_000 });
    expect(api.to("PUT", "/me/finances")).toHaveLength(0);
    await page.reload();
    await hydrated(page);
    await expect(line(page)).toContainText("Guardada en tu cuenta el 10 dic 2026");
    await expect(page.getByRole("dialog")).toHaveCount(0);
  });

  test("choosing the browser's replaces the account's", async ({ page }) => {
    const api = await simulate(page, {
      account: true,
      simulation: THERE,
      permissions: [permission("account_sync", 1)],
    });
    await signedIn(page);
    await saveFinances(page, HERE);
    await openPage(page, PAGES.calculator);
    await dialog(page, TWO).getByRole("radio", { name: "En este navegador" }).check();
    await dialog(page, TWO).getByRole("button", { name: "Usar esta simulación" }).click();
    await expect(line(page)).toContainText("Guardada en tu cuenta el 24 dic 2026");
    expect(api.to("PUT", "/me/finances")[0]?.body).toMatchObject({ income_cop: 8_000_000 });
  });

  test("shows on another device after signing in, and leaves nothing there on signing out", async ({ page }) => {
    await simulate(page, { account: true, simulation: THERE, permissions: [permission("account_sync", 1)] });
    await signedIn(page);
    await openPage(page, PAGES.calculator);
    await expect(page.getByLabel(INCOME)).toHaveValue("7.200.000");
    await expect(line(page)).toContainText("Guardada en tu cuenta el 10 dic 2026");
    expect(await finances(page)).toBeNull();
    await accountMenu(page).locator("summary").click();
    await accountMenu(page).getByRole("button", { name: "Cerrar sesión" }).click();
    await expect(page.getByLabel(INCOME)).toHaveValue("");
    await expect(line(page)).toContainText("Tu simulación está solo en este navegador.");
  });
});

test.describe("the profile", () => {
  test("a yes given in this browser is confirmed once for the account, with both boxes", async ({ page }) => {
    const api = await simulate(page, { account: true });
    const messages = await advisor(page);
    await signedIn(page);
    await profileHere(page);
    await openPage(page, PAGES.advisor);
    const confirm = dialog(page, CONFIRM);
    await expect(confirm).toContainText("Ya lo autorizaste en este navegador. Confírmalo una vez y valdrá en todos.");
    const yes = confirm.getByRole("button", { name: "Sí, úsalo" });
    await expect(confirm.getByRole("checkbox")).toHaveCount(2);
    await confirm.getByRole("checkbox").first().check();
    await expect(yes).toBeDisabled();
    await confirm.getByRole("checkbox").last().check();
    await yes.click();
    await expect(page.getByRole("dialog")).toHaveCount(0);
    expect(api.to("PUT", "/me/permissions/advisor_profile")[0]?.body).toMatchObject({
      purpose_version: 2,
      notice_hash: PROFILE_HASH,
      granted: true,
    });
    await askAdvisor(page, "¿Cuánto subsidio?");
    expect(messages[0]).toMatchObject({ profile: { income_bracket: "up_to_2", caja: "comfama" } });
    expect(messages[0]).not.toHaveProperty("consent_subject"); // the session says who it is
  });

  test("“Ahora no” keeps this browser's permission and is not asked again", async ({ page }) => {
    const api = await simulate(page, { account: true });
    const messages = await advisor(page);
    await signedIn(page);
    await profileHere(page);
    await openPage(page, PAGES.advisor);
    await dialog(page, CONFIRM).getByRole("button", { name: "Ahora no" }).click();
    await askAdvisor(page, "¿Cuánto subsidio?");
    expect(messages[0]).toMatchObject({ consent_subject: "0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d" });
    await page.reload();
    await hydrated(page);
    await expect.poll(() => api.to("GET", "/me").length).toBe(2);
    await expect(page.getByRole("dialog")).toHaveCount(0);
    expect(api.to("PUT", "/me/permissions/advisor_profile")).toHaveLength(0);
  });

  test("saved with an account works in another browser, and changing it there goes up with a tap", async ({ page }) => {
    const api = await simulate(page, {
      account: true,
      profile: PROFILE,
      permissions: [permission("account_sync", 1), permission("advisor_profile", 2)],
    });
    const messages = await advisor(page);
    await signedIn(page);
    await openPage(page, `${PAGES.advisor}#mi-perfil`);
    const mine = dialog(page, "Mi perfil");
    await expect(mine).toContainText("Guardado en tu cuenta el 24 dic 2026");
    await expect(mine.getByText(/^Autorizaste el uso de tu perfil el .+ · aviso v2$/)).toBeVisible();
    await expect(mine.getByLabel("Ingresos mensuales de tu hogar")).toHaveValue("over_4");
    expect(await stored(page, "sobreplano.perfil.v1")).toBeNull();
    await mine.getByLabel("Caja de compensación", { exact: true }).selectOption("none");
    await mine.getByRole("button", { name: "Guardar cambios" }).click();
    await expect(mine).toContainText("Cambiaste tu perfil después de guardarlo.");
    expect(api.to("PUT", "/me/profile")).toHaveLength(0);
    await mine.getByRole("button", { name: "Actualizar en mi cuenta" }).click();
    await expect(mine.getByText("Guardado en tu cuenta el 24 dic 2026")).toBeFocused();
    expect(api.to("PUT", "/me/profile")[0]?.body).toEqual({ income_bracket: "over_4", caja: "none" });
    await mine.getByRole("button", { name: "Cerrar" }).click();
    await askAdvisor(page, "¿Cuánto subsidio?");
    expect(messages[0]).toMatchObject({ profile: { income_bracket: "over_4", caja: "none" } });

    // Withdrawing is for the account; its copy is deleted in "Guardado".
    await page.getByRole("button", { name: "Mi perfil" }).click();
    await mine.getByRole("button", { name: "Retirar autorización" }).click();
    await expect(mine).toContainText("El de tu cuenta se borra en Guardado.");
    expect(api.to("DELETE", "/me/permissions/advisor_profile")).toHaveLength(1);
    expect(api.to("DELETE", "/me/profile")).toHaveLength(0);
  });

  test("two profiles use the same window, when “Mi perfil” opens", async ({ page }) => {
    await simulate(page, {
      account: true,
      profile: PROFILE,
      permissions: [permission("account_sync", 1), permission("advisor_profile", 2)],
    });
    await advisor(page);
    await signedIn(page);
    await profileHere(page);
    await openPage(page, PAGES.advisor);
    await page.getByRole("button", { name: "Mi perfil" }).click();
    const two = dialog(page, "Tienes dos perfiles distintos");
    await expect(two.getByRole("radio", { checked: true })).toHaveCount(0);
    await two.getByRole("radio", { name: "En tu cuenta" }).check();
    await two.getByRole("button", { name: "Usar este perfil" }).click();
    const mine = dialog(page, "Mi perfil");
    await expect(mine.getByLabel("Ingresos mensuales de tu hogar")).toHaveValue("over_4");
    expect(await stored(page, "sobreplano.perfil.v1")).toMatchObject({ incomeBracket: "over_4" });
  });

  test("with a session the permission is the account's from the start", async ({ page }) => {
    const api = await simulate(page, { account: true });
    await advisor(page);
    await signedIn(page);
    await openPage(page, PAGES.advisor);
    await page.getByRole("button", { name: "Personalizar con mi perfil de subsidio" }).click();
    const sheet = dialog(page, "Personalizar con mi perfil de subsidio");
    await expect(sheet.getByRole("checkbox")).toHaveCount(2); // the notice comes from the network
    for (const box of await sheet.getByRole("checkbox").all()) await box.check();
    await sheet.getByLabel("Ingresos mensuales de tu hogar").selectOption("up_to_2");
    await sheet.getByLabel("Caja de compensación", { exact: true }).selectOption("comfama");
    await sheet.getByRole("button", { name: "Guardar perfil" }).click();
    await expect(dialog(page, "Mi perfil")).toContainText("Tu perfil está solo en este navegador.");
    expect(api.to("PUT", "/me/permissions/advisor_profile")).toHaveLength(1);
    expect(api.to("PUT", "/me/profile")).toHaveLength(0); // using it is not keeping it
  });
});

test.describe("an answer", () => {
  test("is saved without its question, signing in on the way, and is found in “Guardado”", async ({ page }) => {
    const api = await simulate(page, { account: true });
    await advisor(page);
    await openPage(page, PAGES.advisor);
    const question = "Gano ocho millones, ¿qué hay en Itagüí?";
    await askAdvisor(page, question);
    await page.getByRole("button", { name: "Guardar esta respuesta" }).click();
    await expect(dialog(page, "Ingresa o crea tu cuenta")).toContainText("Guarda esta respuesta y encuéntrala");
    await (await toCode(page)).getByLabel("Código").fill(CODE);
    await expect(page.locator("p", { hasText: /^Respuesta guardada\./ })).toBeFocused();
    const [note] = api.to("POST", "/me/notes");
    expect(Object.keys(note?.body ?? {}).sort()).toEqual(["answered_on", "projects", "text"]);
    expect(note?.body).toMatchObject({ text: REPLY, projects: ["mirador-de-los-guaduales"] });
    expect(JSON.stringify(api.requests)).not.toContain(question);
    // It is still marked after a reload.
    await page.reload();
    await hydrated(page);
    await page.getByRole("link", { name: /^Ver lo guardado/ }).click();
    await expect(page.getByRole("main")).toContainText(REPLY);
  });

  test("says when there is no room for another", async ({ page }) => {
    await simulate(page, { account: true, replies: { "POST /me/notes": [{ status: 409, json: {} }] } });
    await advisor(page);
    await signedIn(page);
    await openPage(page, PAGES.advisor);
    await askAdvisor(page, "¿Qué hay?");
    await page.getByRole("button", { name: "Guardar esta respuesta" }).click();
    await expect(page.getByRole("alert")).toContainText("Ya guardas 50 respuestas, el máximo.");
    await expect(page.getByRole("button", { name: "Guardar esta respuesta" })).toBeVisible();
  });
});

test.describe("/cuenta/", () => {
  const FULL = {
    account: true,
    simulation: THERE,
    profile: PROFILE,
    notes: NOTES,
    permissions: [permission("account_sync", 1), permission("advisor_profile", 2)],
  };

  test("Guardado shows the three, each with its day, and deletes one answer", async ({ page }) => {
    const api = await simulate(page, FULL);
    await signedIn(page);
    await page.goto(PAGES.terms);
    await accountMenu(page).locator("summary").click();
    await accountMenu(page).getByRole("link", { name: "Guardado" }).click();
    const main = page.getByRole("main");
    await expect(main.getByRole("heading", { level: 1, name: "Guardado" })).toBeVisible();
    await expect(main).toContainText("Guardada el 10 dic 2026");
    await expect(main).toContainText(/Puedes comprar hasta\s*\$\s*250\.000\.000/);
    await expect(main).toContainText("Más de 4 salarios mínimos");
    await expect(main).toContainText("2 de 50");
    await expect(main).toContainText("Respuesta del 24 dic 2026. Los precios pueden haber cambiado.");
    await expect(main.getByRole("link", { name: "Bosque de Ditaires" })).toHaveAttribute(
      "href",
      "/proyectos/bosque-de-ditaires/",
    );
    await main.getByRole("button", { name: "Borrar la respuesta del 22 dic 2026" }).click();
    await expect(main).toContainText("1 de 50");
    await expect(main.getByText("Borramos la respuesta.")).toBeFocused();
    expect(api.to("DELETE", `/me/notes/${NOTES[1]?.id}`)).toHaveLength(1);
  });

  test("Permisos y datos withdraws each permission and says what it did", async ({ page }) => {
    const api = await simulate(page, FULL);
    await signedIn(page);
    await saveFinances(page, HERE);
    await page.goto("/cuenta/#permisos");
    const main = page.getByRole("main");
    await expect(main).toContainText("Lo autorizaste el 24 dic 2026 · aviso v1. Si lo retiras, borramos de tu cuenta");
    await expect(main).toContainText("aviso v2. Vale en todos tus dispositivos.");
    await main.getByRole("button", { name: "Retirar: Guardar tus datos en tu cuenta" }).click();
    await expect(main.getByText("Retiraste el permiso y borramos de tu cuenta")).toBeFocused();
    await main.getByRole("button", { name: "Retirar: Usar tu perfil con el asesor" }).click();
    await expect(main).toContainText("Míralo o retíralo en Mi perfil.");
    expect(api.to("DELETE", "/me/permissions/account_sync")).toHaveLength(1);
    expect(api.to("DELETE", "/me/permissions/advisor_profile")).toHaveLength(1);
    expect(await finances(page)).toMatchObject(HERE);
    await page.goto("/cuenta/#guardado");
    await expect(main).toContainText("Todavía no la guardas en tu cuenta.");
    await expect(main).toContainText("2 de 50"); // the answers stay
  });

  for (const [name, viewport] of Object.entries(VIEWPORTS)) {
    test(`the new screens have no axe violations at ${name}, nor scroll the page sideways`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await simulate(page, FULL);
      await advisor(page);
      await signedIn(page);
      await saveFinances(page, HERE);
      const looks = async () => {
        await expectNoViolations(page);
        const over = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        expect(over).toBeLessThanOrEqual(0);
      };
      await page.goto("/cuenta/#guardado");
      await expect(page.getByText("2 de 50")).toBeVisible();
      await looks();
      await page.goto("/cuenta/#permisos");
      await expect(page.getByText("Vale en todos tus dispositivos.")).toBeVisible();
      await looks();
      await openPage(page, PAGES.calculator);
      await expect(dialog(page, TWO)).toBeVisible();
      await looks();
      await dialog(page, TWO).getByRole("button", { name: "Decidir después" }).click();
      await looks();
      await openPage(page, PAGES.advisor);
      await askAdvisor(page, "¿Qué hay?");
      await looks();
    });
  }
});
