// Shared test setup: every page must load without a CSP violation in the console, and neither
// the map nor Turnstile reaches the network: OpenFreeMap's style is answered with a local one
// (SPEC 11b), and Cloudflare's Turnstile script with a fake that hands out numbered tokens
// (SPEC 12). `test.use({ realTurnstile: true })` loads Cloudflare's real script instead.
import { readdirSync, readFileSync } from "node:fs";
import { test as base, expect, type Page, type Route } from "@playwright/test";

import { bogotaDay, parsePolicy, policyInForce } from "../../src/lib/legal";

/** A style with land only: no tiles, fonts or sprites, so the map draws without the network. */
export const MAP_STYLE = readFileSync(new URL("../fixtures/map-style.json", import.meta.url), "utf8");
export const MAP_HOST = "https://tiles.openfreemap.org/**";

/** Where the advisor loads Turnstile from (src/lib/advisor/turnstile.ts). */
export const TURNSTILE_HOST = "https://challenges.cloudflare.com/turnstile/**";
/** The fake's tokens: e2e-turnstile-token-1, -2… one per message. */
export const FAKE_TOKEN = "e2e-turnstile-token";
// Cloudflare's test site key 1x00000000000000000000BB always passes with this token.
export const TEST_KEY_TOKEN = "XXXX.DUMMY.TOKEN.XXXX";

/** The part of window.turnstile the page uses, answering every execute with a new token. */
const FAKE_TURNSTILE = `
window.turnstile = (() => {
  // One entry per widget: the advisor and the sign-in window each have theirs.
  const widgets = [];
  let runs = 0;
  return {
    render(container, options) { return "e2e-widget-" + (widgets.push(options) - 1); },
    execute(id) { runs += 1; const options = widgets[Number(id.split("-").pop())]; const token = "${FAKE_TOKEN}-" + runs; setTimeout(() => options.callback(token), 0); },
    reset() {},
  };
})();
`;

export const test = base.extend<{
  cspErrors: string[];
  offlineMap: void;
  realTurnstile: boolean;
  offlineTurnstile: void;
}>({
  realTurnstile: [false, { option: true }],
  offlineTurnstile: [
    async ({ page, realTurnstile }, use) => {
      if (!realTurnstile) {
        await page.route(TURNSTILE_HOST, (route) =>
          route.fulfill({ contentType: "text/javascript", body: FAKE_TURNSTILE }),
        );
      }
      await use();
    },
    { auto: true },
  ],
  offlineMap: [
    async ({ page }, use) => {
      await page.route(MAP_HOST, (route) =>
        route.request().url().includes("/styles/")
          ? route.fulfill({ contentType: "application/json", body: MAP_STYLE })
          : route.abort(),
      );
      await use();
    },
    { auto: true },
  ],
  cspErrors: [
    async ({ page }, use) => {
      const errors: string[] = [];
      page.on("console", (message) => {
        if (message.text().includes("Content Security Policy")) errors.push(message.text());
      });
      await use(errors);
      expect(errors, "CSP violations in the console").toEqual([]);
    },
    { auto: true },
  ],
});

export { expect };
export type { Page, Route };

/** The pages of the site, with one project with coordinates and one without. */
export const PAGES = {
  home: "/",
  listing: "/proyectos/",
  listingFiltered: "/proyectos/?municipio=itagui&alcobas=3",
  projectWithMap: "/proyectos/mirador-de-los-guaduales/",
  projectWithoutMap: "/proyectos/bosque-de-ditaires/",
  terms: "/terminos/",
  privacy: "/privacidad/",
  developers: "/constructoras/",
  advisor: "/asesor/",
  calculator: "/calculadora/",
  // Three projects: one without private area, one without built area, one with both.
  compare: "/comparar/?p=altos-de-niquia,torres-del-ancon,mirador-de-los-guaduales",
  notFound: "/esta-pagina-no-existe/",
} as const;

export const VIEWPORTS = {
  mobile: { width: 390, height: 844 },
  desktop: { width: 1440, height: 900 },
} as const;

/** Whether a path is a project page, whose history island loads on view. */
export const isProjectPage = (path: string) => /^\/proyectos\/[a-z0-9-]+\/$/.test(path);

/**
 * Waits until every island on screen has hydrated. A button of the server render clicked before
 * that does nothing, and typed text would be lost. Islands that load on view (client:visible)
 * count until they are scrolled to.
 */
export async function hydrated(page: Page) {
  await expect(page.locator("astro-island[ssr]")).toHaveCount(0);
}

/**
 * Leaves finances saved before the first page loads, once: a reload keeps what the test or the
 * page did with them.
 */
export async function saveFinances(
  page: Page,
  finances: { incomeCop: number; savingsCop: number; monthsToDelivery?: number },
) {
  await page.addInitScript((value) => {
    if (sessionStorage.getItem("finances-seeded")) return;
    localStorage.setItem("sobreplano.finanzas.v1", value);
    sessionStorage.setItem("finances-seeded", "1");
  }, JSON.stringify(finances));
}

/** Waits for what a page draws only in the browser, before looking at it. */
export async function settle(page: Page, path: string) {
  if (isProjectPage(path)) await loadHistory(page);
  if (path.startsWith("/comparar/")) await expect(page.getByRole("table")).toBeVisible();
  await mediaSettled(page);
}

/**
 * Waits until every developer image on the page has loaded or failed (SPEC 14), so a capture
 * never depends on the moment of the pulse. Scrolls down the page first, so the lazy ones start.
 * Images outside the phone's strip (to the right), in a closed dialog or still deferred (the
 * strip's next images, which wait for a swipe) never start: skipped.
 */
export async function mediaSettled(page: Page) {
  // One screen at a time: a jump to the bottom would skip the lazy images in the middle.
  await page.evaluate(async () => {
    for (let y = 0; y < document.body.scrollHeight; y += window.innerHeight) {
      window.scrollTo(0, y);
      await new Promise((resolve) => setTimeout(resolve, 50));
    }
    window.scrollTo(0, 0);
  });
  await expect
    .poll(() =>
      page.evaluate(() =>
        [...document.querySelectorAll<HTMLImageElement>("img[data-media]:not([data-defer-src])")]
          .filter((image) => {
            const box = image.getBoundingClientRect();
            const shown = image.offsetParent !== null && !image.closest("dialog:not([open])");
            return shown && box.left < window.innerWidth && box.right > 0;
          })
          .every((image) => image.dataset.state === "loaded" || image.dataset.state === "failed"),
      ),
    )
    .toBe(true);
}

/** Brings the history into view, which loads the island, and waits until it settles. */
export async function loadHistory(page: Page) {
  const section = page.locator("section[aria-labelledby=historico]");
  await section.scrollIntoViewIfNeeded();
  await expect(section.locator("[aria-busy=true]")).toHaveCount(0, { timeout: 10_000 });
}

const POLICIES = new URL("../../../legal/policy/", import.meta.url);
/** The policy that rules today, as the build chooses it: a new version changes it on its day. */
export const POLICY_IN_FORCE = policyInForce(
  readdirSync(POLICIES)
    .filter((file) => file.endsWith(".es.md"))
    .map((file) => parsePolicy(readFileSync(new URL(file, POLICIES), "utf8"))),
  bogotaDay(),
);
