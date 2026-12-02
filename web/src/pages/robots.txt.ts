// The site's robots.txt: every page may be indexed, and the sitemap says what there is. The API
// under /api/ may not (SPEC 12); its own robots.txt disallows everything, and the terms of use
// forbid bulk copying.
import type { APIRoute } from "astro";

export const GET: APIRoute = ({ site }) => {
  const sitemap = new URL("sitemap-index.xml", site);
  return new Response(`User-agent: *\nAllow: /\nDisallow: /api/\n\nSitemap: ${sitemap.href}\n`, {
    headers: { "Content-Type": "text/plain; charset=utf-8" },
  });
};
