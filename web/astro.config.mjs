// @ts-check
import react from "@astrojs/react";
import sitemap from "@astrojs/sitemap";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "astro/config";

// The site's public address, for canonical URLs, og:image and the sitemap. The domain comes
// with the deployment (SPEC 12); until then the local preview.
const site = process.env.PUBLIC_SITE_URL ?? "http://localhost:4321";

// The browser asks the API for the price history and the advisor; the CSP lets it reach that
// origin and, for the search map (SPEC 11b), OpenFreeMap's style, tiles, fonts and sprites.
// In production the API is a path on the site (/api, SPEC 12), already covered by 'self'.
const apiUrl = process.env.PUBLIC_API_URL;
const apiOrigin = apiUrl && !apiUrl.startsWith("/") ? new URL(apiUrl).origin : null;
const mapOrigin = "https://tiles.openfreemap.org";

// Accounts (SPEC 17a): the sign-in dialog opens on any page, so every page's policy lets in what
// it loads then, and nothing else: Google's button, Turnstile and this project's Supabase Auth.
// Off (the default), the policies stay as they were.
const accounts = process.env.PUBLIC_ACCOUNTS_ENABLED === "true";
for (const name of ["PUBLIC_ALERTS_ENABLED", "PUBLIC_ACCOUNT_DATA_ENABLED"]) {
  if (process.env[name] === "true" && !accounts) throw new Error(`${name} needs PUBLIC_ACCOUNTS_ENABLED`);
}
const supabaseUrl = process.env.PUBLIC_SUPABASE_URL;
if (accounts && !(supabaseUrl && process.env.PUBLIC_SUPABASE_PUBLISHABLE_KEY)) {
  throw new Error("PUBLIC_ACCOUNTS_ENABLED needs PUBLIC_SUPABASE_URL and PUBLIC_SUPABASE_PUBLISHABLE_KEY");
}
const google = "https://accounts.google.com/gsi/";
const turnstile = "https://challenges.cloudflare.com";
const accountConnect = accounts && supabaseUrl ? ` ${google} ${new URL(supabaseUrl).origin}` : "";

// Static output only: the site is HTML built from the API, plus one island (SPEC 11a).
export default defineConfig({
  site,
  output: "static",
  trailingSlash: "always",
  integrations: [react(), sitemap({ filter: (page) => !page.includes("/404") && !/\/(cuenta|alertas)\//.test(page) })],
  vite: {
    plugins: [tailwindcss()],
    // resvg is a native binary that only the og:image endpoint uses, at build time. Pre-bundling
    // it for the browser fails, and the dev server then hangs every module waiting on it.
    optimizeDeps: { exclude: ["@resvg/resvg-js"] },
  },
  // Astro hashes its own scripts and styles and writes the policy in a <meta> on every page;
  // /asesor/ adds Turnstile to it. A <meta> policy cannot carry frame-ancestors: that one comes
  // as a header, from public/_headers (SPEC 12). The browser enforces both policies.
  security: {
    csp: {
      directives: [
        "default-src 'self'",
        // blob: for the map's sprites and glyphs, which MapLibre decodes from blobs.
        "img-src 'self' data: blob:",
        "font-src 'self'",
        `connect-src 'self'${apiOrigin ? ` ${apiOrigin}` : ""} ${mapOrigin}${accountConnect}`,
        // MapLibre's worker, served from the site (setWorkerUrl), never from a blob: URL.
        "worker-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        ...(accounts ? [/** @type {const} */ (`frame-src ${google} ${turnstile}`)] : []),
      ],
      // A resource replaces Astro's default 'self', so it goes back in by hand.
      ...(accounts && {
        scriptDirective: { resources: ["'self'", `${google}client`, turnstile] },
        styleDirective: { resources: ["'self'", `${google}style`] },
      }),
    },
  },
});
