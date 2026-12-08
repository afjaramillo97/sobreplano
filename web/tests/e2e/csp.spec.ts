// No page breaks its own CSP (SPEC 14): each one lists the image hosts its developers' covers and
// photos come from, and the project page allows youtube-nocookie only as a frame. The console
// check in fixtures.ts sees the messages; this one listens for the event itself, after scrolling
// to the bottom so the lazy images load too.
import { expect, PAGES, test } from "./fixtures";

declare global {
  interface Window {
    cspViolations: string[];
  }
}

for (const [name, path] of Object.entries(PAGES)) {
  test(`${name}: no securitypolicyviolation`, async ({ page }) => {
    await page.addInitScript(() => {
      window.cspViolations = [];
      document.addEventListener("securitypolicyviolation", (event) => {
        window.cspViolations.push(`${event.violatedDirective} ${event.blockedURI}`);
      });
    });
    await page.goto(path);
    await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
    await page.waitForLoadState("networkidle");

    expect(await page.evaluate(() => window.cspViolations)).toEqual([]);
  });
}
