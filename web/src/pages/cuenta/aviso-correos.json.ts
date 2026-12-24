// The notice of the alert emails as the site shows it (SPEC 17b), read only when it is asked. Its
// hash is what PUT /me/alerts records.
import type { APIRoute } from "astro";

import { loadAlertNotice } from "@/lib/privacy-texts";

export const GET: APIRoute = async () =>
  new Response(JSON.stringify(await loadAlertNotice()), {
    headers: { "content-type": "application/json; charset=utf-8" },
  });
