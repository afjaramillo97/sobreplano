// The subsidy profile (SPEC 15b) with the API simulated: page.route answers GET /minimum-wages,
// POST /consents and the stream, and records every request, so no test reaches the API.
import AxeBuilder from "@axe-core/playwright";
import { readFileSync } from "node:fs";
import { expect, type Page, POLICY_IN_FORCE, test } from "./fixtures";

const ADVISOR = "/asesor/";
const THREAD = "6f1c2b9e-1d1e-4c55-9c1b-0b8a4f1d2e3f";
// The API's hash of legal/notices/advisor_profile/v2.es.md (migration 0020).
const NOTICE_HASH = "a2f4e56ea248488fdcff14bf281dad6a217c8af8362be717210f2c2f54284cd9";
// The profile's codes: none of them may ever be in a URL.
const PROFILE_CODES = ["over_2_up_to_4", "comfenalco", "up_to_2", "comfama", "income_bracket"];

type Recorded = { url: string; body: Record<string, unknown> | null };

function sse(event: string, data: unknown): string {
  return `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;
}

/** Simulates the three endpoints; profileStatus says what the stream answers each time. */
async function routeApi(page: Page, profileStatus: () => string = () => "used") {
  const consents: Recorded[] = [];
  const messages: Recorded[] = [];
  const urls: string[] = [];
  page.on("request", (request) => urls.push(request.url()));
  await page.route("**/minimum-wages", (route) =>
    route.fulfill({
      json: [{ year: new Date().getFullYear(), amount_cop: 1_750_905, decree: "Decreto 1469 de 2025", source_url: "https://example.gov.co/d" }],
      headers: { "access-control-allow-origin": "*" },
    }),
  );
  await page.route("**/consents", async (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    consents.push({ url: route.request().url(), body: route.request().postDataJSON() });
    await route.fulfill({
      status: 201,
      json: { id: `evento-${consents.length}`, created_at: "2026-12-20T15:00:00Z" },
      headers: { "access-control-allow-origin": "*" },
    });
  });
  await page.route("**/advisor/chat/stream", async (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    const body = route.request().postDataJSON() as Record<string, unknown>;
    messages.push({ url: route.request().url(), body });
    await route.fulfill({
      headers: { "content-type": "text/event-stream", "access-control-allow-origin": "*" },
      body: sse("answer", {
        thread_id: THREAD,
        reply: "El subsidio de la caja tiene un tope.",
        tools_used: ["caja_subsidy_bracket"],
        projects: [],
        remaining_today: 27,
        profile_status: body.profile ? profileStatus() : "not_sent",
      }),
    });
  });
  return { consents, messages, urls };
}

async function open(page: Page, path = ADVISOR) {
  await page.goto(path);
  await expect(page.locator("astro-island[ssr]")).toHaveCount(0);
}

async function ask(page: Page, question: string) {
  // One more answer than before: the last one's text is already on the page.
  const answers = page.locator(".break-words p", { hasText: "El subsidio de la caja tiene un tope." });
  const before = await answers.count();
  await page.getByLabel("Tu pregunta para el asesor").fill(question);
  await page.getByLabel("Tu pregunta para el asesor").press("Enter");
  await expect(answers).toHaveCount(before + 1);
}

const sheet = (page: Page, name: string) => page.getByRole("dialog", { name });

async function authorize(page: Page) {
  await page.getByRole("button", { name: "Personalizar con mi perfil de subsidio" }).click();
  const dialog = sheet(page, "Personalizar con mi perfil de subsidio");
  await expect(dialog.getByText("Tu perfil de subsidio (opcional)")).toBeVisible();
  const income = dialog.getByLabel("Ingresos mensuales de tu hogar");
  await expect(income).toBeDisabled();
  await dialog.getByLabel(/^Autorizo que el asesor IA/).check();
  await expect(income).toBeDisabled(); // both boxes, not one
  await dialog.getByLabel("Confirmo que soy mayor de 18 años.").check();
  await expect(income).toBeEnabled();
  await expect(income.locator("option", { hasText: "hasta $ 7.003.620 al mes" })).toHaveCount(1);
  await income.selectOption("over_2_up_to_4");
  await dialog.getByLabel("Caja de compensación", { exact: true }).selectOption("comfenalco_antioquia");
  await dialog.getByRole("button", { name: "Guardar perfil" }).click();
  const mine = sheet(page, "Mi perfil");
  await expect(mine.getByText(/^Autorizaste el uso de tu perfil el .+ · aviso v2$/)).toBeVisible();
  return mine;
}

test.describe("the subsidy profile", () => {
  test("give, use, turn off for a conversation, withdraw and ask again", async ({ page }) => {
    const api = await routeApi(page);
    await open(page);

    const mine = await authorize(page);
    expect(api.consents.map((c) => c.body)).toEqual([
      expect.objectContaining({
        purpose_code: "advisor_profile",
        purpose_version: 2,
        notice_version: 2,
        notice_hash: NOTICE_HASH,
        policy_version: POLICY_IN_FORCE.version,
        granted: true,
        age_confirmed: true,
        channel: "web",
        locale: "es",
      }),
    ]);
    const subject = api.consents[0]?.body?.subject_ref as string;
    await expect(mine.getByText(subject)).toBeVisible();
    await mine.getByRole("button", { name: "Cerrar" }).click();

    // Pantalla 3: the profile goes with the question and the answer says it used it.
    await ask(page, "¿Cuánto subsidio me pueden dar?");
    expect(api.messages[0]?.body).toMatchObject({
      profile: { income_bracket: "over_2_up_to_4", caja: "comfenalco_antioquia" },
      consent_subject: subject,
    });
    await expect(page.getByText("Usé tu perfil: Más de 2 y hasta 4 salarios mínimos · Comfenalco Antioquia")).toBeVisible();

    // "Responder sin mi perfil" holds for this conversation.
    await page.getByRole("switch", { name: "Responder sin mi perfil" }).click();
    await ask(page, "¿Y sin el perfil?");
    expect(api.messages[1]?.body).not.toHaveProperty("profile");

    // Pantalla 4: withdraw. The profile goes, the event is recorded, and nothing goes after.
    await page.getByRole("button", { name: "Mi perfil" }).click();
    await sheet(page, "Mi perfil").getByRole("button", { name: "Retirar autorización" }).click();
    await expect(page.getByText("Retiraste tu autorización y borramos tu perfil.")).toBeVisible();
    expect(api.consents[1]?.body).toMatchObject({ subject_ref: subject, granted: false, age_confirmed: false });
    expect(await page.evaluate(() => localStorage.getItem("sobreplano.perfil.v1"))).toBeNull();
    await sheet(page, "Mi perfil").getByRole("button", { name: "Cerrar" }).click();
    await page.getByRole("button", { name: "Nueva consulta" }).first().click();
    await ask(page, "¿Cuánto subsidio hay?");
    expect(api.messages[2]?.body).not.toHaveProperty("profile");

    // Asked again, the same browser keeps its id.
    await authorize(page);
    expect(api.consents[2]?.body).toMatchObject({ subject_ref: subject, granted: true });

    // The profile never travels in a URL: not the page's, not a request's.
    const everyUrl = [...api.urls, page.url()].join(" ");
    for (const code of PROFILE_CODES) expect(everyUrl).not.toContain(code);
  });

  test("a consent_missing answer brings the notice back", async ({ page }) => {
    const api = await routeApi(page, () => "consent_missing");
    await open(page);
    await (await authorize(page)).getByRole("button", { name: "Cerrar" }).click();
    await ask(page, "¿Cuánto subsidio?");
    await expect(sheet(page, "Personalizar con mi perfil de subsidio")).toBeVisible();
    await expect(page.getByText(/^Usé tu perfil/)).toHaveCount(0);
    // Closed without the boxes, it stops sending the profile and does not open by itself again.
    await sheet(page, "Personalizar con mi perfil de subsidio").getByRole("button", { name: "Cerrar" }).click();
    await ask(page, "¿Otra vez?");
    expect(api.messages[1]?.body).not.toHaveProperty("profile");
    await expect(sheet(page, "Personalizar con mi perfil de subsidio")).toBeHidden();
  });

  test("a yes to another notice version stops the profile until a new permission (pantalla 5)", async ({ page }) => {
    await page.addInitScript(() => {
      localStorage.setItem(
        "sobreplano.privacidad.v1",
        JSON.stringify({
          subjectRef: "0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d",
          records: [{ id: "e1", at: "2026-12-20T15:00:00Z", version: 1, granted: true }],
          promptDismissed: false,
        }),
      );
      localStorage.setItem("sobreplano.perfil.v1", JSON.stringify({ incomeBracket: "up_to_2", caja: "comfama" }));
    });
    const api = await routeApi(page);
    await open(page);
    await expect(page.getByText(/Actualizamos el aviso de tu perfil de subsidio/)).toBeVisible();
    await ask(page, "¿Cuánto subsidio?");
    expect(api.messages[0]?.body).not.toHaveProperty("profile");
    await page.getByRole("button", { name: "Revisar el aviso" }).click();
    await expect(sheet(page, "Personalizar con mi perfil de subsidio")).toBeVisible();
  });

  test("Mi perfil opens from the footer, downloads the data and has no axe violations", async ({ page }) => {
    await routeApi(page);
    await open(page);
    await (await authorize(page)).getByRole("button", { name: "Cerrar" }).click();

    await page.getByRole("contentinfo").getByRole("link", { name: "Mi perfil" }).click();
    await expect(page).toHaveURL(/\/asesor\//);
    const mine = sheet(page, "Mi perfil");
    await expect(mine).toBeVisible();
    const results = await new AxeBuilder({ page }).include("dialog[open]").analyze();
    expect(results.violations.map((v) => v.id)).toEqual([]);

    const download = page.waitForEvent("download");
    await mine.getByRole("button", { name: "Descargar mis datos" }).click();
    const file = await download;
    expect(file.suggestedFilename()).toBe("sobreplano-mis-datos.json");
    const data = JSON.parse(readFileSync(await file.path(), "utf8"));
    expect(data.profile).toEqual({ incomeBracket: "over_2_up_to_4", caja: "comfenalco_antioquia" });
    expect(data.consentRecords).toHaveLength(1);
  });

  test("the chat's notice says who processes the messages and links the policy", async ({ page }) => {
    await routeApi(page);
    await open(page);
    const notice = page.locator("#pregunta-aviso");
    await expect(notice).toContainText("un proveedor de inteligencia artificial en Estados Unidos");
    await expect(notice.getByRole("link", { name: "Política de datos" })).toHaveAttribute("href", "/privacidad/");
  });
});

test.describe("the data protection policy", () => {
  test("/privacidad/ shows the latest policy, linked from the footer, and v1 stays published", async ({ page }) => {
    await page.goto("/");
    await page.getByRole("contentinfo").getByRole("link", { name: "Política de tratamiento de datos" }).click();
    await expect(page).toHaveURL(/\/privacidad\/$/);
    await expect(page.getByRole("heading", { level: 1, name: "Política de tratamiento de datos" })).toBeVisible();
    await expect(page.getByText("datos@viviendasobreplano.com").first()).toBeVisible();
    for (const marker of ["[dirección de correspondencia]", "[teléfono]", "[fecha de publicación]"]) {
      await expect(page.getByText(marker, { exact: false })).toHaveCount(0);
    }
    await expect(page.getByText(new RegExp(`^Versión ${POLICY_IN_FORCE.version}\\.`))).toBeVisible();
    await expect(page.getByText(/Contamos cuántas veces se ve cada proyecto/)).toBeVisible();
    // A version is published before it rules, so that it can be read when the footer announces it.
    await page.goto("/privacidad/v4/");
    await expect(page.getByText(/^Versión 4\. Vigente desde 8 de enero de 2027\./)).toBeVisible();
    await expect(page.getByText(/los avisos tienen su propio permiso/)).toBeVisible();
    await page.goto("/privacidad/v1/");
    await expect(page.getByText("Esta es la versión 1.")).toBeVisible();
    await expect(page.getByText(/Contamos cuántas veces se ve cada proyecto/)).toHaveCount(0);
    await expect(page.getByRole("heading", { name: "1. Responsable" })).toBeVisible();
  });
});
