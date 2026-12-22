// The developers' images, tours and videos (SPEC 14), on the fictitious catalog: our own
// gradients served at http://127.0.0.1:4410 (tests/fixtures/media) stand in for a developer's
// server. Mirador de los Guaduales has 8 images, a tour, a video and a plan on Tipo A only;
// Parque Central, Torres del Ancón and Altos de Niquía have 1, 2 and 4; Distrito Laureles has
// one the server does not have.
import AxeBuilder from "@axe-core/playwright";
import { expect, hydrated, mediaSettled, type Page, test, VIEWPORTS } from "./fixtures";

const EIGHT = "/proyectos/mirador-de-los-guaduales/";
const ONE = "/proyectos/parque-central-sabaneta/";
const TWO = "/proyectos/torres-del-ancon/";
const FOUR = "/proyectos/altos-de-niquia/";
const BROKEN = "/proyectos/distrito-laureles/";
const GOOGLE = /youtube|ytimg|googlevideo|doubleclick/;

/** The boxes of the collage's visible cells, in order. */
async function cells(page: Page) {
  const items = page.locator("[data-gallery-strip] > li");
  const boxes = [];
  for (let i = 0; i < (await items.count()); i += 1) {
    const box = await items.nth(i).boundingBox();
    if (box && box.width > 0) boxes.push(box);
  }
  return boxes;
}

test.describe("gallery", () => {
  test.use({ viewport: VIEWPORTS.desktop });

  test("shows the credit, the tagged link and the reference notice", async ({ page }) => {
    await page.goto(EIGHT);
    const gallery = page.getByRole("region", { name: "Imágenes de Mirador de los Guaduales" });
    await expect(gallery).toBeVisible();
    await expect(gallery.getByText("Imágenes: Altamira Constructores")).toBeVisible();
    const link = gallery.getByRole("link", { name: "Ver el proyecto en su sitio ↗" });
    await expect(link).toHaveAttribute(
      "href",
      "https://example.com/altamira/mirador-de-los-guaduales?utm_source=sobreplano&utm_medium=referral&utm_campaign=mirador-de-los-guaduales&utm_content=site",
    );
    await expect(gallery.getByText("Imágenes y renders de referencia publicados por la constructora.")).toBeVisible();
    await expect(gallery.getByRole("img", { name: "Imagen 1 de Mirador de los Guaduales, publicada por Altamira Constructores" })).toBeVisible();
  });

  test("with 8 images: five cells, 'Mostrar más' opens all of them, Esc gives the focus back", async ({ page }) => {
    await page.goto(EIGHT);
    await expect(page.getByRole("button", { name: /^Ver imagen \d de 8$/ })).toHaveCount(5);
    const [first, ...rest] = await cells(page);
    expect(rest).toHaveLength(4);
    // The large image takes the left half, two rows high: 440 tall.
    expect(first?.height).toBeCloseTo(440, 0);
    for (const cell of rest) expect(cell.height).toBeLessThan(220);

    const showAll = page.getByRole("button", { name: "Mostrar más: las 8 fotos" });
    await expect(showAll).toBeVisible();
    await expect(showAll).toHaveText("Mostrar más");
    await showAll.click();
    const dialog = page.getByRole("dialog", { name: "Fotos de Mirador de los Guaduales" });
    await expect(dialog).toBeVisible();
    await expect(dialog.getByRole("img")).toHaveCount(8);
    await expect(dialog.getByText("8 de 8")).toBeAttached();

    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
    await expect(showAll).toBeFocused();
  });

  test("a cell opens the dialog at its image, and the button closes it", async ({ page }) => {
    await page.goto(EIGHT);
    const cell = page.getByRole("button", { name: "Ver imagen 3 de 8" });
    await cell.click();
    const dialog = page.getByRole("dialog");
    await expect(dialog.locator('[data-gallery-item="2"]')).toBeInViewport();
    await dialog.getByRole("button", { name: "Cerrar" }).click();
    await expect(dialog).toBeHidden();
    await expect(cell).toBeFocused();
  });

  test("with 1, 2 and 4 images: whole width, two halves, the large one at the left", async ({ page }) => {
    await page.goto(ONE);
    const [only] = await cells(page);
    expect(only?.width).toBeCloseTo(1120, 0);

    await page.goto(TWO);
    const halves = await cells(page);
    expect(halves).toHaveLength(2);
    expect(halves[0]?.width).toBeCloseTo(halves[1]?.width ?? 0, 0);
    expect(halves[0]?.y).toBe(halves[1]?.y);

    await page.goto(FOUR);
    const [large, ...stacked] = await cells(page);
    expect(stacked).toHaveLength(3);
    expect(large?.height).toBeCloseTo(440, 0);
    for (const cell of stacked) expect(cell.x).toBeGreaterThan((large?.x ?? 0) + (large?.width ?? 0));
  });

  test("on a phone: one image at a time and '1 / 8'", async ({ page }) => {
    await page.setViewportSize(VIEWPORTS.mobile);
    await page.goto(EIGHT);
    const strip = page.locator("[data-gallery-strip]");
    const [first] = await cells(page);
    const stripBox = await strip.boundingBox();
    expect(first?.width).toBeCloseTo(stripBox?.width ?? 0, 0);
    await expect(page.getByText("1 / 8")).toBeVisible();
    await strip.evaluate((element) => element.scrollTo({ left: element.clientWidth }));
    await expect(page.getByText("2 / 8")).toBeVisible();
    await expect(page.getByRole("button", { name: "Mostrar más: las 8 fotos" })).toBeVisible();
  });

  test("on a phone the strip asks only for the first image until it moves", async ({ page }) => {
    await page.setViewportSize(VIEWPORTS.mobile);
    const asked = new Set<string>();
    page.on("request", (request) => {
      const n = new URL(request.url()).searchParams.get("mirador");
      if (n) asked.add(n);
    });
    await page.goto(EIGHT);
    await expect(page.getByRole("img", { name: /^Imagen 1 de Mirador/ }).first()).toHaveAttribute("data-state", "loaded");
    await page.waitForLoadState("networkidle");
    expect([...asked]).toEqual(["1"]);

    const strip = page.locator("[data-gallery-strip]");
    await strip.evaluate((element) => element.scrollTo({ left: element.clientWidth }));
    await expect(strip.getByRole("img", { name: /^Imagen 2 de Mirador/ })).toHaveAttribute("data-state", "loaded");
  });

  test("the collage asks for its five images at once", async ({ page }) => {
    await page.goto(EIGHT);
    const strip = page.locator("[data-gallery-strip]");
    for (const n of [1, 2, 3, 4, 5]) {
      await expect(strip.getByRole("img", { name: new RegExp(`^Imagen ${n} de Mirador`) })).toHaveAttribute("data-state", "loaded");
    }
  });
});

test.describe("listing card photos", () => {
  const NEXT = "Foto siguiente de Mirador de los Guaduales";

  /** The numbers of the Mirador photos the page asked for. */
  function watchMirador(page: Page) {
    const asked = new Set<string>();
    page.on("request", (request) => {
      const n = new URL(request.url()).searchParams.get("mirador");
      if (n) asked.add(n);
    });
    return asked;
  }

  test("on hover the arrows show, and only then are the next photos fetched", async ({ page }) => {
    await page.setViewportSize(VIEWPORTS.desktop);
    const asked = watchMirador(page);
    await page.goto("/proyectos/");
    await hydrated(page);
    const next = page.getByRole("button", { name: NEXT });
    const card = page.locator("li").filter({ has: next });
    await card.scrollIntoViewIfNeeded();
    await page.waitForLoadState("networkidle");
    await expect(next).toHaveCSS("opacity", "0");
    expect([...asked].filter((n) => n !== "1")).toEqual([]);

    await card.locator("[data-card-photos]").hover();
    await expect(next).toHaveCSS("opacity", "1");
    await next.click();
    await expect(page).toHaveURL(/\/proyectos\/$/);
    const second = card.locator('[data-card-photos] img[data-media][src*="mirador=2"]');
    await expect(second).toHaveAttribute("data-state", "loaded");
    await expect(second.locator("xpath=ancestor::*[@data-media-frame][1]")).toHaveCSS("opacity", "1");
  });

  test("the arrow works from the keyboard", async ({ page }) => {
    await page.setViewportSize(VIEWPORTS.desktop);
    await page.goto("/proyectos/");
    await hydrated(page);
    const next = page.getByRole("button", { name: NEXT });
    await next.focus();
    await page.keyboard.press("Enter");
    const card = page.locator("li").filter({ has: next });
    const second = card.locator('[data-card-photos] img[data-media][src*="mirador=2"]');
    await expect(second.locator("xpath=ancestor::*[@data-media-frame][1]")).toHaveCSS("opacity", "1");
  });

  test.describe("on a touch screen", () => {
    test.use({ viewport: VIEWPORTS.mobile, hasTouch: true, isMobile: true });

    test("a swipe shows the next photo, with no arrows and without opening the project", async ({ page }) => {
      const asked = watchMirador(page);
      await page.goto("/proyectos/");
      await hydrated(page);
      const next = page.getByRole("button", { name: NEXT, includeHidden: true });
      await expect(next).toBeHidden();
      const card = page.locator("li").filter({ has: next });
      const photos = card.locator("[data-card-photos]");
      await photos.scrollIntoViewIfNeeded();
      await page.waitForLoadState("networkidle");
      expect([...asked].filter((n) => n !== "1")).toEqual([]);

      const at = { pointerType: "touch", isPrimary: true, pointerId: 7 };
      await photos.dispatchEvent("pointerdown", { ...at, clientX: 300, clientY: 200 });
      await photos.dispatchEvent("pointerup", { ...at, clientX: 180, clientY: 210 });
      const second = photos.locator('img[data-media][src*="mirador=2"]');
      await expect(second).toHaveAttribute("data-state", "loaded");
      await expect(second.locator("xpath=ancestor::*[@data-media-frame][1]")).toHaveCSS("opacity", "1");
      await expect(page).toHaveURL(/\/proyectos\/$/);
    });
  });
});

test("the unit types table has the plan and the tour in their row, and fits in 1280 px", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto(EIGHT);
  const table = page.getByRole("table", { name: "Tipologías de Mirador de los Guaduales" });
  await expect(table.getByRole("columnheader", { name: "Planta y recorrido" })).toBeVisible();
  const tipoA = table.getByRole("row", { name: /^Tipo A/ });
  const plan = tipoA.getByRole("link", { name: "Ver planta de Tipo A" });
  await expect(plan).toHaveAttribute("target", "_blank");
  await expect(plan).toHaveAttribute("href", /^http:\/\/127\.0\.0\.1:4410\/planta\.png\?tipo=a&utm_source=sobreplano/);
  await expect(tipoA.getByRole("link", { name: "Recorrido de Tipo A en el sitio de Altamira Constructores" })).toHaveAttribute(
    "target",
    "_blank",
  );
  // Tipo B has neither.
  const tipoB = table.getByRole("row", { name: /^Tipo B/ });
  await expect(tipoB.getByRole("cell").first()).toHaveText("—");
  const wrapper = table.locator("..");
  const fits = await wrapper.evaluate((element) => element.scrollWidth <= element.clientWidth);
  expect(fits).toBe(true);
});

test.describe("floor plan viewer", () => {
  test.use({ viewport: VIEWPORTS.desktop });

  async function openPlan(page: Page) {
    await page.goto(EIGHT);
    const link = page.getByRole("link", { name: "Ver planta de Tipo A" });
    await link.click();
    return link;
  }

  test("opens the plan in a dialog on the page, over a dark backdrop, with the credit", async ({ page, context }) => {
    await openPlan(page);
    const dialog = page.getByRole("dialog", { name: "Planta Tipo A" });
    await expect(dialog).toBeVisible();
    expect(context.pages()).toHaveLength(1);
    const plan = dialog.getByRole("img", { name: /^Planta de Tipo A en Mirador/ });
    await expect(plan).toHaveAttribute("src", "http://127.0.0.1:4410/planta.png?tipo=a");
    await expect(plan).toHaveAttribute("data-state", "loaded");
    await expect(dialog.getByRole("link", { name: "Ver en su sitio ↗" })).toHaveAttribute("href", /utm_source=sobreplano/);
    await expect(dialog.getByText(/renders de referencia publicados por la constructora/)).toBeVisible();
    const backdrop = await dialog.evaluate((element) => getComputedStyle(element, "::backdrop").backgroundColor);
    expect(backdrop).not.toBe("rgba(0, 0, 0, 0)");
  });

  test("Esc closes it and gives the focus back to the link", async ({ page }) => {
    const link = await openPlan(page);
    await expect(page.getByRole("dialog", { name: "Planta Tipo A" })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expect(link).toBeFocused();
  });

  test("the close button and a click on the backdrop close it", async ({ page }) => {
    await openPlan(page);
    const dialog = page.getByRole("dialog", { name: "Planta Tipo A" });
    await dialog.getByRole("button", { name: "Cerrar" }).click();
    await expect(dialog).toBeHidden();
    await page.getByRole("link", { name: "Ver planta de Tipo A" }).click();
    await expect(dialog).toBeVisible();
    await page.mouse.click(5, 5);
    await expect(dialog).toBeHidden();
  });

  test("with Ctrl or Cmd it opens in another tab, as a link", async ({ page, context }) => {
    await page.goto(EIGHT);
    // rel="noopener": the new tab has no opener, so it is a page of the context, not a popup.
    const tab = context.waitForEvent("page");
    await page.getByRole("link", { name: "Ver planta de Tipo A" }).click({ modifiers: ["ControlOrMeta"] });
    const opened = await tab;
    await opened.waitForLoadState();
    expect(opened.url()).toMatch(/^http:\/\/127\.0\.0\.1:4410\/planta\.png\?tipo=a&utm_source=sobreplano/);
    await expect(page.getByRole("dialog")).toHaveCount(0);
  });

  test("axe finds nothing with the dialog open", async ({ page }) => {
    await openPlan(page);
    await expect(page.getByRole("dialog", { name: "Planta Tipo A" })).toBeVisible();
    const results = await new AxeBuilder({ page }).analyze();
    expect(results.violations.map((v) => v.id)).toEqual([]);
  });
});

test("tours open the developer's page in a new tab", async ({ page }) => {
  await page.goto(EIGHT);
  const tour = page.getByRole("link", { name: /^Recorrido virtual/ });
  await expect(tour).toHaveAttribute("target", "_blank");
  await expect(tour).toHaveAttribute("rel", "noopener");
  await expect(page.getByText("Los recorridos de cada apartamento están en la tabla de tipologías.")).toBeVisible();
});

test("an image that fails shows our drawing, without retrying", async ({ page }) => {
  const requests: string[] = [];
  page.on("request", (request) => {
    if (request.url().includes("no-existe.png")) requests.push(request.url());
  });
  await page.goto(BROKEN);
  const photo = page.locator("img[data-media]").first();
  await expect(photo).toHaveAttribute("data-state", "failed");
  await expect(photo).toBeHidden();
  const frame = page.locator("[data-media-frame]").first();
  await expect(frame).not.toHaveAttribute("aria-busy");
  await expect(frame.locator(".media-fallback")).toHaveCSS("opacity", "1");
  await mediaSettled(page);
  expect(requests).toHaveLength(1);
});

test("YouTube gets no request before the click", async ({ page }) => {
  const google: string[] = [];
  await page.route(GOOGLE, (route) => {
    google.push(route.request().url());
    return route.abort();
  });
  await page.goto(EIGHT);
  await mediaSettled(page);
  await page.waitForLoadState("networkidle");
  expect(google).toEqual([]);

  // The facade is a client:visible island: on screen first, then hydrated, then clicked.
  const play = page.getByRole("button", { name: "Ver video", exact: true });
  await play.scrollIntoViewIfNeeded();
  await expect(page.locator("astro-island[ssr]", { has: play })).toHaveCount(0);
  await play.click();
  const player = page.locator('iframe[title="Video de Mirador de los Guaduales"]');
  await expect(player).toHaveAttribute("src", "https://www.youtube-nocookie.com/embed/J1X3F0aH4yI?autoplay=1");
  await expect.poll(() => google.some((url) => url.startsWith("https://www.youtube-nocookie.com/embed/"))).toBe(true);
});

test.describe("loading", () => {
  test.use({ viewport: VIEWPORTS.desktop });

  /** Holds the gallery's first image until `release` is called. */
  async function holdFirstImage(page: Page) {
    let release = () => {};
    const released = new Promise<void>((resolve) => {
      release = resolve;
    });
    await page.route("http://127.0.0.1:4410/fachada.png?mirador=1", async (route) => {
      await released;
      await route.continue();
    });
    return release;
  }

  test("the frame pulses with no text while the image is held, then shows it", async ({ page }) => {
    const release = await holdFirstImage(page);
    await page.goto(EIGHT, { waitUntil: "domcontentloaded" });
    const photo = page.getByRole("img", { name: /^Imagen 1 de Mirador/ }).first();
    const frame = photo.locator("xpath=ancestor::*[@data-media-frame][1]");
    await expect(frame).toHaveAttribute("aria-busy", "true");
    await expect(frame).toHaveCSS("animation-name", "media-pulse");
    // No loading text in the gallery: the pulse alone says something is on its way.
    const gallery = page.getByRole("region", { name: "Imágenes de Mirador de los Guaduales" });
    await expect(gallery.getByText(/cargando/i)).toHaveCount(0);

    release();
    await expect(photo).toHaveAttribute("data-state", "loaded");
    await expect(frame).not.toHaveAttribute("aria-busy");
    await expect(frame).toHaveCSS("animation-name", "none");
  });

  test("with reduced motion the frame holds still", async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    const release = await holdFirstImage(page);
    await page.goto(EIGHT, { waitUntil: "domcontentloaded" });
    const photo = page.getByRole("img", { name: /^Imagen 1 de Mirador/ }).first();
    const frame = photo.locator("xpath=ancestor::*[@data-media-frame][1]");
    await expect(frame).toHaveAttribute("aria-busy", "true");
    await expect(frame).toHaveCSS("animation-name", "none");
    release();
    await expect(photo).toHaveAttribute("data-state", "loaded");
  });
});

test.describe("without JavaScript", () => {
  test.use({ javaScriptEnabled: false, viewport: VIEWPORTS.desktop });

  test("the images show as usual", async ({ page }) => {
    await page.goto(EIGHT);
    const photo = page.getByRole("img", { name: /^Imagen 1 de Mirador/ }).first();
    await expect(photo).toBeVisible();
    await expect(photo).toHaveCSS("opacity", "1");
    await expect.poll(() => photo.evaluate((image: HTMLImageElement) => image.complete && image.naturalWidth > 0)).toBe(true);
  });

  test("the gallery's other images stay deferred, behind our drawing", async ({ page }) => {
    await page.goto(EIGHT);
    const deferred = page.locator("[data-gallery-strip] img[data-media][data-defer-src]:not([src])");
    await expect(deferred).toHaveCount(7);
    await expect(deferred.first()).toBeHidden();
  });
});
