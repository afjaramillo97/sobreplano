// The project page: honest prices, the history island's states, and the keyboard.
import { expect, loadHistory, PAGES, test } from "./fixtures";

const DETAIL = /\/projects\/mirador-de-los-guaduales$/;
const CORS = {
  "access-control-allow-origin": `http://localhost:${process.env.E2E_PORT ?? 4321}`,
  "access-control-expose-headers": "Retry-After",
};

test("a project without a current price says so, on the card and on its page", async ({ page }) => {
  await page.goto(PAGES.listing);
  const card = page.getByRole("link", { name: /Reserva de San Antonio/ });
  await expect(card).toContainText("Sin precio publicado");
  await page.goto("/proyectos/reserva-de-san-antonio/");
  await expect(page.getByRole("heading", { level: 2, name: "Sin precio publicado" })).toBeVisible();
});

test("a unit type that stopped being published shows since when and is not the desde", async ({
  page,
}) => {
  await page.goto("/proyectos/distrito-laureles/");
  const priceCard = page.locator("section[aria-labelledby=precio-titulo]");
  // Estudio (341 millones) stopped being published; Tipo 2 (536 millones) is the desde.
  await expect(priceCard).toContainText("536");
  await expect(priceCard).toContainText("Tipo 2");
  await expect(priceCard).not.toContainText("Estudio");
  await page.getByText("Tipologías que ya no se publican (1)").click();
  const row = page.getByRole("row", { name: /Estudio/ });
  await expect(row).toContainText("No publicada desde el 3 oct 2026");
});

test("a project the developer no longer publishes keeps its page, with a notice and its last price", async ({
  page,
}) => {
  // Portal de los Sauces: Altamira last showed it on 3 Oct, before its cutoff (SPEC 13).
  const response = await page.goto("/proyectos/portal-de-los-sauces/");
  expect(response?.status()).toBe(200);
  await expect(page.getByTestId("retired-notice")).toHaveText(
    "Altamira Constructores ya no publica precios de este proyecto. Último precio visto el 3 oct 2026.",
  );
  const priceCard = page.locator("section[aria-labelledby=precio-titulo]");
  await expect(priceCard.getByRole("heading", { level: 2 })).toContainText("Último precio visto");
  await expect(priceCard).toContainText("409");
  await expect(priceCard).toContainText("Tipo A, observado el 3 oct 2026");
  await expect(priceCard).not.toContainText("Desde");
  // No "¿Me alcanza?" on a price that is not current.
  await expect(page.getByRole("heading", { name: "¿Me alcanza?" })).toHaveCount(0);
  for (const name of ["Tipo A", "Tipo B"]) {
    await expect(page.getByRole("row", { name: new RegExp(name) })).toContainText(
      "No publicada desde el 3 oct 2026",
    );
  }
  // The history stays: it is the value of the page.
  await loadHistory(page);
  await expect(page.locator("section[aria-labelledby=historico]").getByRole("tab", { name: "Tipo A" })).toBeVisible();
});

test("a launch priced as a whole says the price is the project's, with its VIS rate", async ({ page }) => {
  await page.goto("/proyectos/jardines-de-san-cristobal/");
  await expect(page.getByTestId("sale-label")).toHaveText("Lanzamiento");
  const priceCard = page.locator("section[aria-labelledby=precio-titulo]");
  await expect(priceCard.getByRole("heading", { level: 2 })).toContainText("Desde");
  await expect(priceCard).toContainText("268");
  await expect(priceCard).toContainText(
    "Precio del proyecto, observado el 2 nov 2026; las tipologías no publican precio.",
  );
  // The unit type without a current price goes folded, under the others.
  const folded = page.locator("details", { hasText: "Tipologías que ya no se publican (1)" });
  await expect(folded.getByRole("table")).toBeHidden();
  await folded.locator("summary").click();
  await expect(folded.getByRole("row", { name: /Tipo 1/ })).toContainText("Sin precio desde el 1 ago 2026");

  const block = page.getByRole("region", { name: "¿Me alcanza?" });
  await block.scrollIntoViewIfNeeded();
  await expect(block).toContainText("La constructora lo anuncia como VIS.");
  await block.getByRole("button", { name: "Usar la tasa no VIS" }).click();
  await expect(block.getByRole("button", { name: "Usar la tasa VIS" })).toBeVisible();
  await block.getByRole("link", { name: /en la calculadora/ }).click();
  await expect(page.getByRole("radio", { name: "VIS", exact: true })).toBeChecked();
});

test("a sold project says so, keeps its history, and is not in the listing", async ({ page }) => {
  await page.goto("/proyectos/colinas-de-barbosa/");
  await expect(page.getByTestId("sale-label")).toHaveText("Vendido");
  await expect(page.getByTestId("retired-notice")).toHaveText(
    "Ceiba Urbana marca este proyecto como vendido. Último precio visto el 1 ago 2026.",
  );
  await expect(page.getByRole("row", { name: /Tipo 1/ })).toContainText("Vendida");
  await expect(page.getByRole("heading", { name: "¿Me alcanza?" })).toHaveCount(0);
  await page.goto(PAGES.listing);
  await expect(page.getByRole("link", { name: /Jardines de San Cristóbal/ })).toContainText(
    "precio del proyecto, del 2 nov 2026; las tipologías no publican precio",
  );
  await expect(page.getByRole("link", { name: /Colinas de Barbosa/ })).toHaveCount(0);
});

test("a 429 shows when the chart comes back, keeps the price, and is not retried", async ({ page }) => {
  const requests: string[] = [];
  page.on("request", (request) => {
    if (DETAIL.test(request.url()) && request.method() === "GET") requests.push(request.url());
  });
  await page.route(DETAIL, (route) =>
    route.fulfill({
      status: 429,
      headers: { ...CORS, "Retry-After": "120", "content-type": "application/json" },
      body: JSON.stringify({ detail: "too many requests" }),
    }),
  );
  await page.goto(PAGES.projectWithMap);
  await loadHistory(page);
  // The page has other live regions ("¿Me alcanza?", the comparison button).
  await expect(page.locator("section[aria-labelledby=historico]").getByRole("status")).toContainText(
    /Consultaste muchas fichas en poco tiempo\. Podrás ver la gráfica a las \d{1,2}:\d{2}/,
  );
  await expect(page.locator("section[aria-labelledby=precio-titulo]")).toBeVisible();
  await expect(page.getByRole("region", { name: /Tipologías de/ })).toBeVisible();
  await page.waitForTimeout(2_500); // longer than TanStack Query's first retry delay
  expect(requests).toHaveLength(1);
});

test("a server error offers to retry, and retrying asks again", async ({ page }) => {
  let calls = 0;
  await page.route(DETAIL, (route) => {
    calls += 1;
    return route.fulfill({ status: 500, headers: CORS, body: "{}" });
  });
  await page.goto(PAGES.projectWithMap);
  await loadHistory(page);
  const retry = page.getByRole("button", { name: "Reintentar" });
  await expect(retry).toBeVisible({ timeout: 10_000 });
  const before = calls; // the first request and its single automatic retry
  expect(before).toBe(2);
  await retry.click();
  await expect.poll(() => calls).toBeGreaterThan(before);
});

test("the unit type tabs work with the keyboard alone, with a visible focus", async ({ page }) => {
  await page.goto(PAGES.projectWithMap);
  await loadHistory(page);
  const selected = page.getByRole("tab", { selected: true });
  await expect(selected).toHaveText("Tipo A");

  // Tab from the top of the page until the selected tab has the focus.
  await page.locator("body").focus();
  for (let i = 0; i < 60; i += 1) {
    await page.keyboard.press("Tab");
    if (await selected.evaluate((el) => el === document.activeElement)) break;
    const focused = await page.evaluate(() => {
      const el = document.activeElement as HTMLElement | null;
      if (!el || el === document.body) return { outline: "none", what: "body" };
      return { outline: getComputedStyle(el).outlineStyle, what: el.outerHTML.slice(0, 120) };
    });
    expect(focused.outline, `focus is visible on ${focused.what}`).not.toBe("none");
  }
  await expect(selected).toBeFocused();

  await page.keyboard.press("ArrowRight");
  const next = page.getByRole("tab", { name: "Tipo B" });
  await expect(next).toBeFocused();
  await expect(next).toHaveAttribute("aria-selected", "true");
  const outline = await next.evaluate((el) => getComputedStyle(el).outlineStyle);
  expect(outline).not.toBe("none");
});

test("a project page describes itself to search engines, without an offer", async ({ page }) => {
  await page.goto("/proyectos/mirador-de-los-guaduales/");
  const data = JSON.parse((await page.locator('script[type="application/ld+json"]').textContent()) ?? "");
  expect(data).toMatchObject({
    "@type": "ApartmentComplex",
    name: "Mirador de los Guaduales",
    address: { addressRegion: "Antioquia", addressCountry: "CO" },
    subjectOf: { publisher: { "@type": "Organization", name: "Altamira Constructores" } },
  });
  expect(JSON.stringify(data)).not.toMatch(/offer|price/i);
});
