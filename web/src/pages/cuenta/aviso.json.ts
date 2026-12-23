// The account's notice as the sign-in window shows it (SPEC 17a), read only when it opens: no
// page carries it. Its hash is what POST /me records.
import type { APIRoute } from "astro";

import { loadAccountNotice } from "@/lib/privacy-texts";

export const GET: APIRoute = async () =>
  new Response(JSON.stringify(await loadAccountNotice()), {
    headers: { "content-type": "application/json; charset=utf-8" },
  });
