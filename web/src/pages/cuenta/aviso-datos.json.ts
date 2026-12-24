// The notice of what the account keeps as the site shows it (SPEC 17b), read only when it is asked.
// Its hash is what PUT /me/permissions/account_sync records.
import type { APIRoute } from "astro";

import { loadSyncNotice } from "@/lib/privacy-texts";

export const GET: APIRoute = async () =>
  new Response(JSON.stringify(await loadSyncNotice()), {
    headers: { "content-type": "application/json; charset=utf-8" },
  });
