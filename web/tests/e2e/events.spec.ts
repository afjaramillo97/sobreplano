// Views and clicks per project (SPEC 16): what the browser sends, once per session, with a
// sendBeacon that only records. Nothing reaches the API.
import { expect, hydrated, type Page, test } from "./fixtures";

type Sent = { url: string; body: unknown };
const SLUG = "jardines-de-san-cristobal";
const WITH_MEDIA = "mirador-de-los-guaduales";

/** The beacons of this page, in order. */
const sent = (page: Page) =>
  page.evaluate(async () => {
    const beacons = (window as unknown as { beacons: { url: string; body: Blob }[] }).beacons;
    return Promise.all(beacons.map(async ({ url, body }) => ({ url, body: JSON.parse(await body.text()) })));
  }) as Promise<Sent[]>;
const kinds = async (page: Page) => (await sent(page)).map(({ body }) => (body as { kind: string }).kind);

/** Clicks without leaving the page: the count must not depend on where the link goes. */
async function clickInPlace(page: Page, selector: string) {
  await page.locator(selector).first().evaluate((element) => {
    element.addEventListener("click", (event) => event.preventDefault(), { once: true });
    (element as HTMLElement).click();
  });
}

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    const beacons: { url: string; body: unknown }[] = [];
    Object.assign(window, { beacons });
    navigator.sendBeacon = (url, body) => beacons.push({ url: String(url), body }) > 0;
  });
});

test("a project page counts its view once per session, without cookies", async ({ page, context }) => {
  await page.goto(`/proyectos/${SLUG}/`);
  const [view, ...rest] = await sent(page);
  expect(view?.url).toMatch(/\/events$/);
  expect(view?.body).toEqual({ project: SLUG, kind: "view" });
  expect(rest).toEqual([]);
  await page.reload();
  expect(await sent(page)).toEqual([]);
  expect(await context.cookies()).toEqual([]);
});

test("the WhatsApp button says where the person saw the project, and counts one click", async ({ page }) => {
  await page.goto(`/proyectos/${SLUG}/`);
  const button = page.getByRole("link", { name: /Escribir por WhatsApp/ });
  const url = new URL((await button.getAttribute("href")) ?? "");
  expect(`${url.origin}${url.pathname}`).toBe("https://wa.me/573000000000");
  expect(url.searchParams.get("text")).toBe(
    "Hola, vi el proyecto Jardines de San Cristóbal en Sobreplano (viviendasobreplano.com) y quiero más información.",
  );
  await clickInPlace(page, '[data-event="whatsapp"]');
  await clickInPlace(page, '[data-event="whatsapp"]');
  expect(await kinds(page)).toEqual(["view", "whatsapp"]);
});

test("a project without a published number, or sold, has no WhatsApp button", async ({ page }) => {
  for (const slug of [WITH_MEDIA, "colinas-de-barbosa"]) {
    await page.goto(`/proyectos/${slug}/`);
    await expect(page.getByRole("link", { name: /WhatsApp/ })).toHaveCount(0);
  }
});

test("site, tour, plan and video count, and every link to the developer is tagged", async ({ page }) => {
  await page.goto(`/proyectos/${WITH_MEDIA}/`);
  for (const link of await page.locator("a[data-event]").all()) {
    const url = new URL((await link.getAttribute("href")) ?? "");
    expect(url.searchParams.get("utm_campaign")).toBe(WITH_MEDIA);
    expect(url.searchParams.get("utm_content")).toBe(await link.getAttribute("data-event"));
  }
  for (const kind of ["site", "tour", "plan"]) await clickInPlace(page, `a[data-event="${kind}"]`);
  await page.keyboard.press("Escape");
  await page.locator('[data-event="video"]').first().scrollIntoViewIfNeeded();
  await page.route("https://www.youtube-nocookie.com/**", (route) => route.fulfill({ body: "" }));
  await expect(page.locator("astro-island[ssr]:has([data-event=video])")).toHaveCount(0);
  await page.locator('[data-event="video"]').first().click();
  await expect(page.locator("iframe").first()).toBeVisible();
  expect(await kinds(page)).toEqual(["view", "site", "tour", "plan", "video"]);
});

test("a project card of the advisor counts as a link from it", async ({ page }) => {
  await page.goto(`/asesor/?proyecto=${WITH_MEDIA}`);
  await hydrated(page);
  await clickInPlace(page, '[data-event="advisor_link"]');
  expect((await sent(page)).map(({ body }) => body)).toEqual([{ project: WITH_MEDIA, kind: "advisor_link" }]);
});
