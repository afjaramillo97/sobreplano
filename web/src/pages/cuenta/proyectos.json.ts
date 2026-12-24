// The catalog as cards for the tabs of /cuenta/ (SPEC 17b): what the listing already shows, retired
// projects included, since one can still be followed. Never the price history (SPEC 11a).
import type { APIRoute } from "astro";

import { ACCOUNT_DATA_ENABLED, ALERTS_ENABLED } from "@/lib/account/config";
import { loadCatalog } from "@/lib/catalog";
import { toSearchItem } from "@/lib/search";

export const GET: APIRoute = async () =>
  new Response(JSON.stringify(ALERTS_ENABLED || ACCOUNT_DATA_ENABLED ? (await loadCatalog()).map(toSearchItem) : []), {
    headers: { "content-type": "application/json; charset=utf-8" },
  });
