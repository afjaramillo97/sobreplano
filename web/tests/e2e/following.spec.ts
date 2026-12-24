// Following, saved searches and the emails (SPEC 17b) in the browser, with the account simulated.
// The site must be built with accounts and alerts on (docs/frontend.md).
import type { Follow, SavedSearch } from "../../src/lib/account/api";
import {
  accountMenu,
  CODE,
  CORS,
  dialog,
  EMAIL,
  expectNoViolations,
  signedIn,
  simulate,
  toCode,
} from "./account-fakes";
import { expect, hydrated, PAGES, type Page, test, VIEWPORTS } from "./fixtures";

const SLUG = "mirador-de-los-guaduales";
const NAME = "Mirador de los Guaduales";
// The API's hash of legal/notices/alerts/v1.es.md (migration 0019).
const NOTICE_HASH = "4e3a2061f5c850d821be6cca51a55d0f0e195645685682f71ad78443ad690d74";
const QUESTION = `¿Te avisamos por correo si ${NAME} cambia de precio o se vende?`;
const PERMISSION = /^Autorizo que Sobreplano me envíe por correo los avisos/;

const heart = (page: Page, name = NAME) => page.getByRole("button", { name: `Seguir ${name}`, exact: true });

/**
 * Looks at the heart and waits for it: like the project page's other islands, it loads when it comes
 * into view, so `hydrated` would never end there.
 */
const heartReady = async (page: Page) => {
  await page.getByRole("button", { name: /^Seguir / }).first().scrollIntoViewIfNeeded();
  await expect(page.locator('astro-island[ssr]:has(button[aria-label^="Seguir "])')).toHaveCount(0);
};

const followed = (slug: string, last_change: Follow["last_change"] = null): Follow => ({
  slug,
  followed_at: "2026-12-20T15:00:00Z",
  last_change,
});
const FOLLOWS: Follow[] = [
  followed(SLUG, {
    day: "2026-12-18",
    kind: "price_up",
    unit: "Tipo A",
    area_m2: "56.16",
    old_price_cop: 581_800_000,
    new_price_cop: 612_600_000,
  }),
  followed("jardines-de-san-cristobal"),
  followed("colinas-de-barbosa", {
    day: "2026-12-10",
    kind: "sold_out",
    unit: null,
    area_m2: null,
    old_price_cop: null,
    new_price_cop: null,
  }),
];
const SEARCH: SavedSearch = {
  id: "11111111-2222-4333-8444-555555555555",
  name: "Itagüí, 3+ alcobas",
  filters: { q: "", municipalities: ["itagui"], bedrooms_min: 3, launch: false, vis: false },
  matching: 2,
  latest_match: { slug: "bosque-de-ditaires", found_at: "2026-12-16T13:00:00Z" },
  created_at: "2026-12-10T15:00:00Z",
};

test.describe("the heart", () => {
  test("without a session signs in, follows without another click and asks about the emails", async ({ page }) => {
    const api = await simulate(page, { account: true });
    await page.goto(PAGES.projectWithMap);
    await heartReady(page);
    await expect(heart(page)).toHaveAttribute("aria-pressed", "false");
    await heart(page).click();
    await expect(dialog(page, "Ingresa o crea tu cuenta")).toContainText(
      `Guarda ${NAME} y te avisamos si cambia su precio.`,
    );
    await (await toCode(page)).getByLabel("Código").fill(CODE);

    const question = dialog(page, QUESTION);
    await expect(question).toBeVisible();
    expect(api.to("PUT", `/me/follows/${SLUG}`)).toHaveLength(1);
    await expect(accountMenu(page)).toContainText("Ana");
    const yes = question.getByRole("button", { name: "Sí, avísame" });
    await expect(question.getByRole("checkbox")).not.toBeChecked();
    await expect(yes).toBeDisabled();
    await question.getByLabel(PERMISSION).check();
    await yes.click();
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expect(heart(page)).toHaveAttribute("aria-pressed", "true");
    expect(api.to("PUT", "/me/alerts")[0]?.body).toMatchObject({
      projects: true,
      frequency: "weekly",
      answer: { granted: true, notice_version: 1, notice_hash: NOTICE_HASH, locale: "es" },
    });
    // It is still followed on the next page, and once more stops following without a question.
    await page.reload();
    await heartReady(page);
    await expect(heart(page)).toHaveAttribute("aria-pressed", "true");
    await heart(page).click();
    await expect(heart(page)).toHaveAttribute("aria-pressed", "false");
    // The heart changes before the request leaves.
    await expect.poll(() => api.to("DELETE", `/me/follows/${SLUG}`)).toHaveLength(1);
    await expect(page.getByRole("dialog")).toHaveCount(0);
  });

  test("closing the sign-in follows nothing", async ({ page }) => {
    const api = await simulate(page);
    await page.goto(PAGES.projectWithMap);
    await heartReady(page);
    await heart(page).click();
    await expect(dialog(page, "Ingresa o crea tu cuenta")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expect(heart(page)).toHaveAttribute("aria-pressed", "false");
    await expect(heart(page)).toBeFocused();
    expect(api.requests).toHaveLength(0);
  });

  test("“Solo guardarlo” is an answer: it is recorded, and no other heart asks", async ({ page }) => {
    const api = await simulate(page, { account: true });
    await signedIn(page);
    await page.goto(PAGES.listing);
    await hydrated(page);
    await heart(page).click();
    await dialog(page, QUESTION).getByRole("button", { name: "Solo guardarlo" }).click();
    await expect(page.getByRole("dialog")).toHaveCount(0);
    expect(api.to("PUT", "/me/alerts")[0]?.body).toMatchObject({ answer: { granted: false, notice_hash: NOTICE_HASH } });
    await page.goto(PAGES.projectWithoutMap);
    await heartReady(page);
    await heart(page, "Bosque de Ditaires").click();
    await expect.poll(() => api.to("GET", "/me/alerts").length).toBe(2);
    await expect(heart(page, "Bosque de Ditaires")).toHaveAttribute("aria-pressed", "true");
    await expect(page.getByRole("dialog")).toHaveCount(0);
  });

  test("goes back and says why when the account is full", async ({ page }) => {
    await simulate(page, {
      account: true,
      replies: { [`PUT /me/follows/${SLUG}`]: [{ status: 409, json: { detail: "full" } }] },
    });
    await signedIn(page);
    await page.goto(PAGES.projectWithMap);
    await heartReady(page);
    await heart(page).click();
    await expect(page.getByRole("alert")).toContainText("Ya sigues 50 proyectos, el máximo.");
    await expect(heart(page)).toHaveAttribute("aria-pressed", "false");
    await page.getByRole("button", { name: "Cerrar el mensaje" }).click();
    await expect(page.getByRole("alert")).toHaveCount(0);
  });

  test("does not open the card, nor cover its price", async ({ page }) => {
    await simulate(page, { account: true, alerts: { permission: "refused" } });
    await signedIn(page);
    for (const viewport of [VIEWPORTS.desktop, VIEWPORTS.mobile, { width: 320, height: 700 }]) {
      await page.setViewportSize(viewport);
      await page.goto(PAGES.listing);
      await hydrated(page);
      const overlaps = await page.evaluate(() =>
        [...document.querySelectorAll('button[aria-label^="Seguir "]')].flatMap((button) => {
          const box = button.getBoundingClientRect();
          const price = button.closest("li")?.querySelector(".text-price-lg");
          if (!price) return [];
          const range = document.createRange();
          range.selectNodeContents(price);
          const text = range.getBoundingClientRect();
          const oneLine = range.getClientRects().length === 1;
          return text.right > box.left || !oneLine ? [button.getAttribute("aria-label")] : [];
        }),
      );
      expect(overlaps).toEqual([]);
    }
    await heart(page).click();
    await expect(heart(page)).toHaveAttribute("aria-pressed", "true");
    await expect(page).toHaveURL(/\/proyectos\/$/);
  });

  test("on the home page loads when its cards are looked at", async ({ page }) => {
    await page.goto(PAGES.home);
    const first = page.getByRole("button", { name: /^Seguir / }).first();
    await first.scrollIntoViewIfNeeded();
    await hydrated(page);
    await first.click();
    await expect(dialog(page, "Ingresa o crea tu cuenta")).toBeVisible();
  });
});

test.describe("a saved search", () => {
  test("proposes a name, says what it leaves out and is found in the account", async ({ page }) => {
    const api = await simulate(page, { account: true });
    await signedIn(page);
    await page.goto(PAGES.listing);
    await hydrated(page);
    const save = page.getByRole("button", { name: "Guardar esta búsqueda" });
    await expect(save).toHaveCount(0); // without filters there is nothing to save
    await page.goto(`${PAGES.listingFiltered}&orden=nombre`);
    await hydrated(page);
    await save.click();
    const window = dialog(page, "Guardar esta búsqueda");
    await expect(window.getByLabel("Nombre")).toHaveValue("Proyectos en Itagüí, 3+ alcobas");
    await expect(window.getByLabel("Nombre")).toBeFocused();
    await expect(window).toContainText("El orden y la zona del mapa no se guardan.");
    await expect(window.getByRole("listitem")).toHaveText(["Itagüí", "3+ alcobas"]);
    await window.getByLabel("Nombre").fill("Para mi mamá");
    await window.getByRole("button", { name: "Guardar búsqueda" }).click();
    expect(api.to("POST", "/me/searches")[0]?.body).toEqual({
      name: "Para mi mamá",
      filters: {
        q: "",
        municipalities: ["itagui"],
        developer: null,
        price_min: null,
        price_max: null,
        bedrooms_min: 3,
        bathrooms_min: null,
        area_min: null,
        area_max: null,
        launch: false,
        vis: false,
      },
    });
    const question = dialog(page, "¿Te avisamos por correo cuando un proyecto nuevo cumpla “Para mi mamá”?");
    await question.getByRole("button", { name: "Solo guardarla" }).click();
    await expect(page.getByText("Guardamos tu búsqueda.")).toBeFocused();
    await page.getByRole("link", { name: "Ver mis búsquedas" }).click();
    await expect(page.getByRole("heading", { name: "Para mi mamá" })).toBeVisible();
  });

  test("says when there is no room for another", async ({ page }) => {
    await simulate(page, { account: true, replies: { "POST /me/searches": [{ status: 409, json: {} }] } });
    await signedIn(page);
    await page.goto(PAGES.listingFiltered);
    await hydrated(page);
    await page.getByRole("button", { name: "Guardar esta búsqueda" }).click();
    const window = dialog(page, "Guardar esta búsqueda");
    await window.getByRole("button", { name: "Guardar búsqueda" }).click();
    await expect(window.getByRole("alert")).toContainText("Ya tienes 10 búsquedas guardadas, el máximo.");
  });
});

test.describe("/cuenta/", () => {
  test("Siguiendo shows each project with its last change, filtered and in order", async ({ page }) => {
    const api = await simulate(page, { account: true, follows: FOLLOWS });
    await signedIn(page);
    await page.goto(PAGES.terms);
    await accountMenu(page).locator("summary").click();
    await accountMenu(page).getByRole("link", { name: "Siguiendo" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Siguiendo" })).toBeVisible();
    await expect(page.getByText("Sigues 3 proyectos.")).toBeVisible();
    const names = page.getByRole("main").getByRole("heading", { level: 2 });
    await expect(names).toHaveText([NAME, "Colinas de Barbosa", "Jardines de San Cristóbal"]);
    const main = page.getByRole("main");
    await expect(main).toContainText(/Subió 5,3\s% el 18 dic 2026/);
    await expect(main).toContainText("Ya no recibirás avisos, salvo que vuelva al catálogo.");
    await page.getByLabel("Mostrar").selectOption({ label: "Vendidos o retirados (1)" });
    await expect(names).toHaveText(["Colinas de Barbosa"]);
    await page.getByLabel("Mostrar").selectOption("todos");
    await page.getByLabel("Ordenar").selectOption("nombre");
    await expect(names).toHaveText(["Colinas de Barbosa", "Jardines de San Cristóbal", NAME]);
    // A slip is undone with another click: the card stays.
    await heart(page).click();
    await expect(page.getByText("Sigues 2 proyectos.")).toBeVisible();
    await heart(page).click();
    await expect(page.getByText("Sigues 3 proyectos.")).toBeVisible();
    // The heart changes before the request leaves.
    await expect.poll(() => api.to("DELETE", `/me/follows/${SLUG}`)).toHaveLength(1);
  });

  test("Búsquedas says what each one finds, opens it and deletes it", async ({ page }) => {
    const api = await simulate(page, { account: true, searches: [SEARCH] });
    await signedIn(page);
    await page.goto("/cuenta/#busquedas");
    const main = page.getByRole("main");
    await expect(main).toContainText("2 proyectos la cumplen hoy");
    await expect(main).toContainText("Guardada el 10 dic 2026");
    await expect(main).toContainText(/Nuevo el 16 dic: Bosque de Ditaires, desde \$/);
    await expect(main.getByRole("link", { name: /^Ver proyectos/ })).toHaveAttribute(
      "href",
      "/proyectos/?municipio=itagui&alcobas=3",
    );
    await main.getByRole("button", { name: `Borrar la búsqueda ${SEARCH.name}` }).click();
    await expect(main).toContainText("Todavía no guardas búsquedas.");
    expect(api.to("DELETE", `/me/searches/${SEARCH.id}`)).toHaveLength(1);
  });

  test("Avisos turns on with the notice, saves what is chosen and turns off keeping what is followed", async ({
    page,
  }) => {
    const api = await simulate(page, { account: true });
    await signedIn(page);
    await page.goto("/cuenta/#avisos");
    const main = page.getByRole("main");
    const all = main.getByRole("switch", { name: "Avisos por correo" });
    await expect(all).toHaveAttribute("aria-checked", "false");
    await expect(main.getByLabel("Semanal")).toBeDisabled();
    await all.click();
    expect(api.to("PUT", "/me/alerts")).toHaveLength(0); // nothing without the checkbox
    await main.getByLabel(PERMISSION).check();
    await main.getByRole("button", { name: "Encender los avisos" }).click();
    await expect(main).toContainText(`Llegan a ${EMAIL}.`);
    await expect(main.getByLabel("Semanal")).toBeChecked();
    await main.getByLabel("Diario").check();
    await main.getByLabel("Subsidios de vivienda").check();
    await main.getByRole("button", { name: "Guardar cambios" }).click();
    await expect(main.getByText("Guardamos tus avisos.")).toBeVisible();
    const choices = api.to("PUT", "/me/alerts")[1]?.body;
    expect(choices).toMatchObject({ projects: true, subsidy: true, wage: false, frequency: "daily" });
    expect(choices).not.toHaveProperty("answer");
    await all.click();
    await expect(main).toContainText("Apagados. Lo que sigues se conserva.");
    expect(api.to("PUT", "/me/alerts")[2]?.body).toMatchObject({ answer: { granted: false } });
  });

  test("Avisos says why they stopped, and starts them again", async ({ page }) => {
    const api = await simulate(page, {
      account: true,
      alerts: { permission: "granted", paused_reason: "bounce" },
    });
    await signedIn(page);
    await page.goto("/cuenta/#avisos");
    await expect(page.getByText("Los pausamos porque tu correo rechazó el último mensaje.")).toBeVisible();
    await page.getByRole("button", { name: "Reactivar" }).click();
    await expect(page.getByText("Reactivamos tus avisos.")).toBeVisible();
    expect(api.to("PUT", "/me/alerts")[0]?.body).toMatchObject({ resume: true });
  });

  for (const [name, viewport] of Object.entries(VIEWPORTS)) {
    test(`the new tabs have no axe violations at ${name}, nor scroll the page sideways`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await simulate(page, { account: true, follows: FOLLOWS, searches: [SEARCH] });
      await signedIn(page);
      for (const [hash, title] of [
        ["#siguiendo", "Siguiendo"],
        ["#busquedas", "Búsquedas guardadas"],
        ["#avisos", "Avisos por correo"],
      ] as const) {
        await page.goto(`/cuenta/${hash}`);
        await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
        // On a phone the strip of tabs scrolls to the one shown.
        await expect(page.locator("nav a[aria-current=page]")).toBeInViewport({ ratio: 1 });
        await expectNoViolations(page);
        expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
      }
      await page.getByRole("switch").click();
      await expectNoViolations(page);
    });

    test(`the question and the search's window have no axe violations at ${name}`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await simulate(page, { account: true });
      await signedIn(page);
      await page.goto(PAGES.listingFiltered);
      await hydrated(page);
      await page.getByRole("button", { name: "Guardar esta búsqueda" }).click();
      await expect(dialog(page, "Guardar esta búsqueda")).toBeVisible();
      await expectNoViolations(page);
      await dialog(page, "Guardar esta búsqueda").getByRole("button", { name: "Guardar búsqueda" }).click();
      await expect(page.getByRole("dialog").getByRole("checkbox")).toBeVisible();
      await expectNoViolations(page);
    });
  }
});

test.describe("under an answer of the advisor", () => {
  /** One answer about subsidies that names two projects. */
  async function answered(page: Page) {
    const answer = {
      thread_id: "6f1c2b9e-1d1e-4c55-9c1b-0b8a4f1d2e3f",
      reply: "Con el subsidio de tu caja te alcanzan dos.",
      tools_used: ["caja_subsidy_bracket", "search_projects"],
      projects: [SLUG, "bosque-de-ditaires"],
      remaining_today: 29,
    };
    await page.route("**/advisor/chat/stream", (route) =>
      route.request().method() === "OPTIONS"
        ? route.fulfill({ status: 204, headers: CORS })
        : route.fulfill({
            headers: { ...CORS, "content-type": "text/event-stream" },
            body: `event: answer\ndata: ${JSON.stringify(answer)}\n\n`,
          }),
    );
    await page.goto(PAGES.advisor);
    await hydrated(page);
    await page.getByLabel("Tu pregunta para el asesor").fill("¿Qué me alcanza?");
    await page.getByLabel("Tu pregunta para el asesor").press("Enter");
  }

  test("follows the projects it names with one click, and offers the news it talks about", async ({ page }) => {
    const api = await simulate(page, { account: true, follows: [followed(SLUG)] });
    await signedIn(page);
    await answered(page);
    await expect(page.getByRole("button", { name: "Avísame: Subsidios de vivienda" })).toBeVisible();
    await expectNoViolations(page);
    // One was already followed: the button follows the other.
    await page.getByRole("button", { name: "Seguir a Bosque de Ditaires" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Solo guardarlo" }).click();
    await expect(page.getByText("Sigues estos 2 proyectos")).toBeFocused();
    expect(api.requests.filter(({ method }) => method === "PUT").map(({ path }) => path)).toEqual([
      "/me/follows/bosque-de-ditaires",
      "/me/alerts",
    ]);
  });

  test("without a session signs in and follows them all", async ({ page }) => {
    const api = await simulate(page, { account: true });
    await answered(page);
    await page.getByRole("button", { name: "Seguir estos 2 proyectos" }).click();
    await expect(dialog(page, "Ingresa o crea tu cuenta")).toContainText("Guarda estos 2 proyectos");
    await (await toCode(page)).getByLabel("Código").fill(CODE);
    await expect(
      dialog(page, "¿Te avisamos por correo si estos proyectos cambian de precio o se venden?"),
    ).toBeVisible();
    expect(api.requests.filter(({ path, method }) => method === "PUT" && path.startsWith("/me/follows/"))).toHaveLength(2);
  });
});

test.describe("the link of an email", () => {
  test("only unsubscribes with the button, without a session", async ({ page }) => {
    const asked: string[] = [];
    await page.route("**/alerts/unsubscribe*", (route) => {
      asked.push(`${route.request().method()} ${new URL(route.request().url()).search}`);
      return route.fulfill({ json: { unsubscribed: true }, headers: { "access-control-allow-origin": "*" } });
    });
    await page.goto("/alertas/baja/#un-token_1");
    await expect(page.locator("meta[name=robots]")).toHaveAttribute("content", "noindex");
    await expectNoViolations(page);
    expect(asked).toEqual([]);
    await page.getByRole("button", { name: "Dejar de recibir avisos" }).click();
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Listo, no recibirás más avisos");
    await expect(page.getByRole("heading", { level: 1 })).toBeFocused();
    expect(asked).toEqual(["POST ?token=un-token_1"]);
  });

  test("says when it is not valid, and when it could not", async ({ page }) => {
    const replies = [422, 503];
    await page.route("**/alerts/unsubscribe*", (route) =>
      route.fulfill({ status: replies.shift() ?? 500, json: {}, headers: { "access-control-allow-origin": "*" } }),
    );
    await page.goto("/alertas/baja/");
    const button = page.getByRole("button", { name: "Dejar de recibir avisos" });
    await button.click();
    await expect(page.getByRole("alert")).toContainText("no es válido o está incompleto");
    await page.goto("/alertas/baja/#falso");
    await page.reload();
    await button.click();
    await expect(page.getByRole("alert")).toContainText("no es válido o está incompleto");
    await button.click();
    await expect(page.getByRole("alert")).toContainText("Revisa tu conexión");
    await expect(button).toBeEnabled();
  });
});

test.describe("“Avísame”", () => {
  test("on /normas/ signs in for its own reason and turns on that topic", async ({ page }) => {
    const api = await simulate(page, { account: true });
    await page.goto("/normas/");
    await hydrated(page);
    await page.getByRole("button", { name: "Avísame: Subsidios de vivienda" }).click();
    await expect(dialog(page, "Ingresa o crea tu cuenta")).toContainText("cuando abra o cambie un subsidio");
    await (await toCode(page)).getByLabel("Código").fill(CODE);
    const question = page.getByRole("dialog", { name: /^¿Te avisamos por correo cuando abra/ });
    await question.getByLabel(PERMISSION).check();
    await question.getByRole("button", { name: "Sí, avísame" }).click();
    await expect(page.getByText("Listo: te avisaremos cuando abra o cambie un subsidio.")).toBeFocused();
    expect(api.to("PUT", "/me/alerts")[0]?.body).toMatchObject({ subsidy: true, wage: false, answer: { granted: true } });
  });

  test("with the permission already given turns on in one click", async ({ page }) => {
    const api = await simulate(page, { account: true, alerts: { permission: "granted" } });
    await signedIn(page);
    await page.goto("/normas/");
    await hydrated(page);
    await page.getByRole("button", { name: "Avísame: Subsidios de vivienda" }).click();
    await expect(page.getByText("Listo: te avisaremos cuando abra o cambie un subsidio.")).toBeFocused();
    expect(api.to("PUT", "/me/alerts")[0]?.body).not.toHaveProperty("answer");
  });
});
