/**
 * The Cloudflare Worker of viviendasobreplano.com (SPEC 12).
 *
 * Static files are served by Cloudflare without running this code. Only /api/* reaches it
 * (`run_worker_first` in wrangler.jsonc), and it bridges those requests to the API's
 * Lambda function URL:
 * 1. it drops /api from the path;
 * 2. it lets through GET and HEAD, POST to the advisor, the consents and the events, and what
 *    changes the account at /me, never without a session;
 * 3. it checks Turnstile before an advisor message can wake the Lambda;
 * 4. it adds the origin secret and the client's IP, and forwards nothing else of the client's
 *    but the session, only to /me and the advisor;
 * 5. it streams the answer back as it is, with its own Cache-Control.
 */

import { API_PREFIX, type Env, handleApi } from "./bridge";

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    if (new URL(request.url).pathname.startsWith(`${API_PREFIX}/`)) {
      return handleApi(request, env, fetch);
    }
    // Only reached if run_worker_first ever sends more than /api/*.
    return env.ASSETS.fetch(request);
  },
};
