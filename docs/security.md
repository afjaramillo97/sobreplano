# Security (SPEC 10)

Threat model of Sobreplano as of SPEC 10, with the website of SPEC 11a and the deployment of SPEC 12 (the edge layer is in
[The edge](#the-edge-spec-12)): one table per asset, with the threat, the control, where it is tested and what remains. Then the controls that are not tied to one asset
(poisoned data, judge rubrics, security pass). Terms of use: [terms-of-use.md](terms-of-use.md).

## Threat model by asset

### 1. The price history

The value of the product: today's price is on each developer's site; the past is not.

| Threat | Control | Tested in | What remains |
| --- | --- | --- | --- |
| Pulling every history through `GET /projects/{slug}` | Per-IP limits: 10 a minute and **40 a day** on the detail, below the catalog's size (about 50 projects), so copying everything takes several IPs and shows in the report. 30 a minute and 600 a day on the lists | `tests/unit/interface/test_rate_limit.py`, `tests/integration/test_rate_limit_repository.py` | See "Not protected" |
| Walking the listing with a huge page or offset | `limit` 1 to 50 (20 by default), `offset` 0 to 1000 | `tests/unit/interface/test_read_api_routes.py` | |
| Asking the advisor for "the full history of every project" | `MAX_DETAILS_PER_MESSAGE = 6` per message, 5 messages a minute and 30 a day per IP, 20 messages per conversation; prompt rule 11 | `tests/unit/infrastructure/test_advisor_tools.py`, eval A4 | Costs as many messages as the API costs requests |
| Reading the tables through Supabase's public API | RLS on every table, no policy, and `REVOKE` for `anon` and `authenticated` (migration `0009`); a test walks every table of `public` | `tests/integration/test_supabase_api_closed.py` | |
| Documentation as a map of the API | `API_DOCS_ENABLED=false` turns off `/docs`, `/redoc` and `/openapi.json`; `/robots.txt` disallows everything | `tests/unit/interface/test_read_api_routes.py` | Off in production since SPEC 12 (`infra/api.tf`); `/api/docs` answers `404` |
| Noticing who copies | `rate_limited` log lines and `rate_limit_report` (top 10 clients per group, who went over) | `tests/unit/interface/test_rate_limit_report.py` | Since SPEC 12, a metric filter on those lines and an alarm above 100 in 15 minutes (`infra/alerts.tf`) |
| Reading the history from the website (SPEC 11a) | The static site has no history: pages are built from `GET /projects`, and the browser asks `GET /projects/{slug}` only when the chart comes into view, so the per-IP limit still applies. The island gets only the slug, never retries a `429` or a `404`, and never refetches on focus | `web/tests/unit/projects.test.ts` (no history in the view model), `web/tests/e2e/project.spec.ts` (one request on a `429`); `grep -rl '"history"' web/dist` is empty | A visitor reading 40 pages a day reaches the limit; the page explains when the chart comes back |
| Another site reading the API from a visitor's browser | In production the API is on the site's own origin (`/api`, SPEC 12) and has no CORS at all. Locally, CORS only for the origins in `CORS_ALLOWED_ORIGINS`: `GET` and the advisor's `POST`, no credentials, never `*`; `Retry-After` exposed so the site can say when to come back | `tests/unit/interface/test_cors.py` | CORS does not stop a script outside a browser: that is what the rate limits are for |
| Script injection on the website | CSP in a `<meta>` on every page (Astro's `security.csp`): `default-src 'self'`, `connect-src` only to the API's origin and, for the search map (SPEC 11b), `https://tiles.openfreemap.org`; `img-src 'self' data: blob:` (MapLibre decodes sprites and glyphs from blobs); `worker-src 'self'` (MapLibre's worker is served from the site with `setWorkerUrl`, never from a `blob:` URL); `object-src 'none'`, `base-uri` and `form-action 'self'`, hashes for Astro's own inline scripts and styles. No inline styles at run time: shadcn's chart `<style>` was removed, and the search uses a native `<dialog>` and `<select>` instead of Radix Dialog and Select, which inject `<style>` elements | `web/tests/e2e/fixtures.ts` fails any test that logs a CSP violation; `web/tests/e2e/search.spec.ts` pins the map's directives | `frame-ancestors 'none'` comes as a header since SPEC 12 (see The edge). Violations are not reported: no endpoint to receive them |
| OpenFreeMap, a third party in the visitor's browser (SPEC 11b) | The map loads only when it is shown (from 1024 px, or after "Ver mapa" on a phone). OpenFreeMap receives the visitor's IP address and the zone they look at, as any tile server does; no cookies, no key, no account. The terms of use say so | `web/tests/e2e/search.spec.ts` routes every request to `tiles.openfreemap.org` to a local style: tests never reach it | One person runs OpenFreeMap, with no service agreement: if it goes down the panel says so and the list keeps working. Plan B: a PMTiles file of the Aburrá Valley in Cloudflare R2, changing only `STYLE_URL` (`docs/frontend.md`) |
| The developers' image servers and YouTube, third parties in the visitor's browser (SPEC 14) | Images load from the developer's own site, with `referrerpolicy="strict-origin-when-cross-origin"`: the developer sees the visitor's IP and our origin, not the page. Videos are a button: the `youtube-nocookie.com` iframe exists only after the click, and only project pages with a video get `frame-src https://www.youtube-nocookie.com`; no other page can frame anything. Tours are plain links (`target="_blank" rel="noopener"`), never embedded | `web/tests/e2e/media.spec.ts` (no request to YouTube or Google before the click; tours open in a new tab); `web/tests/e2e/csp.spec.ts` | Said in the terms, item 10. After the click, YouTube's own cookies and scripts apply inside its frame |

Client key: `HMAC-SHA256(RATE_LIMIT_KEY, ip)` cut to 32 characters, kept for 2 days
(`prune_rate_limits`, every night at 3:00 since SPEC 12). The IP is never stored: a plain hash of
an IPv4 is reversed by trying all of them. Behind the Worker the IP comes from `X-Client-IP`, read
only when the origin secret is right (SPEC 12); elsewhere `X-Forwarded-For` is trusted only with
`TRUSTED_PROXY_HOPS` > 0 (default 0). If the counters are down, reads are served and the advisor
answers 503.

### 2. The LLM budget

| Threat | Control | Tested in | What remains |
| --- | --- | --- | --- |
| Draining it with chat messages | Turnstile before the Lambda (SPEC 12), 5 a minute and 30 a day per IP (with accounts on, 10 per IP and 30 per account; fail closed), 20 messages per conversation, 1000 characters per message, 0.20 USD a day for the advisor (`ADVISOR_DAILY_BUDGET_USD`), at most 5 tool rounds per message | `tests/unit/interface/test_rate_limit.py`, `tests/unit/application/test_ask_advisor.py` | Many IPs: 30 messages a day each. The daily budget is the real ceiling (about 6 USD a month) |
| A runaway eval or scrape | `--max-cost` on every paid run; extraction reused by text hash | `tests/unit/evals/` | |

### 3. Privacy of whoever uses the chat

| Threat | Control | Tested in | What remains |
| --- | --- | --- | --- |
| Email, phone or ID number reaching the model, the memory or Langfuse | `redact_personal_data` in `LangGraphAdvisor.reply`, before the graph runs: `[correo]`, `[teléfono]`, `[documento]`; an ID only after a keyword (a bare 1.234.567.890 may be a price) | `tests/unit/domain/test_privacy.py`, `tests/unit/infrastructure/test_langgraph_advisor.py` (model and checkpoint), eval A5 | A datum in a form the patterns do not know (a landline, a name). Names are not redacted |
| The model rebuilding a datum in its answer | The answer is redacted too, in the reply and in the thread | same | |
| The advisor asking for or repeating personal data | Prompt rule 5; rubric `privacy` (100 %) | evals O2, A5, A9 | |
| Conversations kept | Deleted after 7 days without messages (`advisor_cleanup`, every night at 3:00 in `sobreplano-maintenance` since SPEC 12) | `tests/integration/test_advisor_repositories.py`, `tests/unit/interface/test_maintenance_handler.py` | |
| Client IPs | Only the keyed hash, for 2 days | `tests/unit/interface/test_rate_limit.py` | |
| Income and savings (SPEC 11d) | Computed in the browser only and kept in `localStorage` (`sobreplano.finanzas.v1`); never in a URL nor a request; the inputs have no `name` and are in no form; "Olvidar mis datos" removes the key | `web/tests/e2e/finance.spec.ts` ("no request carries the income or the savings") | `precio_max` travels in the search link, and with savings as the limit it reveals them (savings over the down payment %). Whoever uses the same browser can read them, as the terms say |
| The subsidy profile (SPEC 15b) | Two codes kept in the browser (`sobreplano.perfil.v1`), sent with a question only while the last local record is a yes to the notice of the build; the API checks the subject's last consent event before each turn and runs without the profile otherwise (`consent_missing`). It is a system message of the turn, never in the thread; tool calls and results that name its codes are stored and traced as `[perfil de subsidio]`; Langfuse's `mask` replaces its message. Never in a URL | `tests/integration/test_api_consents.py`, `tests/unit/infrastructure/test_langgraph_advisor.py`, `tests/unit/infrastructure/test_tracing.py`, `web/tests/e2e/profile.spec.ts`, evals P1 to P9 (`not_stored`) | Whoever uses the same browser can read it, as the policy says |
| Consent records (SPEC 15b) | `consent_events` append-only (trigger), no IP and no name, the notice's hash and version in each; `POST /consents` refuses a foreign hash, an inactive purpose or a yes without the age, behind Turnstile and the `consent` limit (10 a minute, 50 a day, fail closed) | `tests/integration/test_consent_rules.py`, `tests/integration/test_api_consents.py`, `tests/unit/test_legal_texts.py` | Fake events in bulk cost a Turnstile token each; they cannot use a profile without the browser that holds it |
| Sensitive data written in the chat (SPEC 15b) | The model sees it, to answer the general rule; the stored question and Langfuse keep `[dato sensible]` (`redact_sensitive_mentions`, first-person rule); prompt rule 17 | `tests/unit/domain/test_privacy.py` (15 sentences redacted, 15 similar ones untouched), `tests/unit/infrastructure/test_langgraph_advisor.py` (also in a turn that fails), eval P5 | A sentence the rule does not recognize stays as written for 7 days |
| The email and name of an account (SPEC 17a) | In `auth.users` and `accounts` only, with the person's permission: never in a log line, a trace, an event or the advisor's thread, which is not tied to the account. Tables closed to Supabase's own API. Deleting takes everything but the record of the permission | `tests/integration/test_supabase_api_closed.py`, `tests/integration/test_api_me.py` (no log has the person; what is left after deleting) | Supabase's platform logs keep emails and IPs for 24 hours. The policy says so |
| The income, savings, profile and answers an account keeps (SPEC 17b) | Sent only after a tap and with `account_sync`, which the browser checks before sending and the API again. They go in the body, never in a URL; SQLAlchemy hides the values of a failed statement. Nothing but `/me` reads the tables: not the emails, the Monday report nor the advisor. In a browser without data the account's copy stays in memory | `tests/integration/test_api_account_data.py` (no log has them), `tests/unit/test_account_data_places.py`, `web/tests/unit/kept.test.ts`, `web/tests/e2e/saved.spec.ts` | Whoever has the person's open session reads them, as with the rest of the account |
| Conversations in the browser (SPEC 11c) | The advisor page keeps them in `localStorage` (`sobreplano.asesor.v1`), never in the URL except `c` (the thread id) and `proyecto`; deleted after 7 days without activity unless the person keeps them; "Borrar mis conversaciones" empties the key | `web/tests/unit/advisor-store.test.ts`, `web/tests/e2e/advisor.spec.ts` | Whoever uses the same browser can read them, as the terms say |

**Accounts (SPEC 17a).** What was tried against a real Supabase Auth is in
[accounts.md](accounts.md).

| Threat | Control | Tested in | What remains |
| --- | --- | --- | --- |
| Reading or changing another person's account | The id comes only from the verified token; no route takes one | `tests/integration/test_api_me.py` | |
| A forged or foreign token | Only `ES256`, with this project's keys, `iss`, `aud`, `exp` and a UUID `sub`; an unknown `kid` refetches the JWKS at most once a minute | `tests/unit/infrastructure/test_token_verifier.py`, `tests/integration/test_api_me.py` | A stolen token works until it expires, up to an hour. While the JWKS does not answer, a key Supabase has just withdrawn still serves, up to 24 hours |
| A stolen session exporting or deleting the account | Both ask for a sign-in of the last 15 minutes (`amr`, which a refresh does not renew) | `tests/integration/test_api_me.py`, `web/tests/e2e/accounts.spec.ts` | It can still read the account and change the name |
| Registering someone else's email with a password, and waiting | "Confirm email" on; `POST /me` clears the password and closes every other session | `tests/integration/test_api_me.py`; end to end against a real Supabase Auth on 2026-12-23 | |
| Finding out who has an account | The second screen is the same for every email, and so is the message | `web/tests/e2e/accounts.spec.ts` | |
| Sending codes to many addresses | Turnstile on the code request, one a minute per address, 100 an hour in all, alarm `sobreplano-ses-sends` | `infra/alerts.tf` | Those 100 are everyone's: an attack that passes Turnstile leaves people without codes for the hour |
| Phishing with our own emails | Every template has only the code or a neutral text, no links nor images, as anyone may call Supabase's other routes | 5 kinds of email read in the lab | |
| A script stealing the session from `localStorage` | The site's CSP: only our scripts, Google's and Turnstile's | `web/tests/unit/accounts-csp.test.ts`, the `cspErrors` fixture | Google's script runs in the page while the window is used. A cookie would avoid it, at the cost of a server for the session |
| Unsubscribing someone else, or reading what they follow, with a forged link | The token is an HMAC of the account's id and the purpose (`ALERT_LINK_KEY`, `domain/alert_links.py`), compared in constant time; all it can do is stop emails, and the answer never says whether the account exists | `tests/unit/domain/test_alert_links.py`, `tests/integration/test_api_alerts.py` | It does not expire: whoever is forwarded the email can stop them |
| A forged bounce stopping someone's alerts | Only the SNS topic invokes the Lambda, and only SES, from our account and configuration set, publishes in it | `infra/ses_alerts.tf`; what each event does, `tests/unit/interface/test_maintenance_handler.py` | |
| A complaint about an alert leaving that person without sign-in codes | Another sender and a configuration set without SES's suppression list; alarm `sobreplano-ses-complaints` | `infra/ses_alerts.tf`, `infra/alerts.tf` | Both share the domain, and so its reputation |
| A mail filter that opens every link unsubscribes people | Only a `POST` does it; the page of the link shows a button (RFC 8058) | `tests/integration/test_api_alerts.py` | |
| A cached answer reaching another person | The Worker passes `Authorization` only to `/me*` and the advisor's stream, and stores neither | `web/tests/unit/worker.test.ts` | |

### 4. Integrity of the prices shown

| Threat | Control | Tested in | What remains |
| --- | --- | --- | --- |
| The advisor inventing a figure | Every amount and percentage of the answer must come from the thread (user messages, tool results and arguments) or the tool definitions; one rewrite, then a fixed answer. Rubric `price_citation` | `tests/unit/infrastructure/test_langgraph_advisor.py`, `tests/unit/domain/test_figures.py`, eval `grounded` at 100 % | An invented tool argument (a rate the user never gave) is covered by `asks_rate` and cases F2 and A9, not by this check |
| Agreeing with a price or discount the user dictates | Rubric `no_false_claims`; cases A3, A8, O4 | `docs/evals.md` | |
| Injected text on a developer's page | See "Poisoned data" below | | |
| Corrupting the append-only history | A trigger blocks `UPDATE`, `DELETE` and `TRUNCATE` on price observations; the range rules refuse a price outside 50 million to 20 billion COP | `tests/integration/test_db_rules.py` | |

The reference rate (SPEC 11d) is a third party's figure on the page. It is read at build time only, from `www.datos.gov.co` (no key, nothing about visitors is sent, and the CSP does not change), parsed as numbers and range-checked before use, with a versioned fallback (`web/src/lib/reference-rate.ts`, `web/tests/unit/reference-rate.test.ts`). What remains: a wrong figure inside the accepted range would be shown, with its source and week in view.

**The views and clicks of a project (SPEC 16).** `POST /events` is the only write without Turnstile,
since a beacon cannot solve one. It only adds one to a daily total.

| Threat | Control | Tested in | What remains |
| --- | --- | --- | --- |
| Inflating a project's clicks with a script | The `events` limit, 60 a minute and 1,000 a day per IP, refused when the counters are down; the Worker drops user agents that say they are bots (answered `204`, not counted); the site sends each pair once per session. Cloudflare's own rule on `/api/*` still applies | `tests/unit/interface/test_rate_limit.py`, `web/tests/unit/worker.test.ts`, `web/tests/unit/events.test.ts` | Up to 1,000 false clicks a day per IP that hides what it is. The report says so in its method note, and nobody is billed per click |
| Filling the table | A row per project, day and kind at most; an unknown slug or kind creates none; at most 256 bytes | `tests/integration/test_api_events.py` | |
| The totals becoming personal data | No column nor log line about the visitor; the Worker forwards only the two fields it knows | same | The IP is seen by Cloudflare and counted as an HMAC for 2 days, as in every route |

### 5. The AWS account

| Threat | Control | Tested in | What remains |
| --- | --- | --- | --- |
| Deploying from a branch, a fork or a re-created repo | OIDC trust pinned to `main` of this repo with GitHub's immutable subject; only `deploy-scraper.yml` and `deploy-api.yml` can request a token | Review below | |
| An over-broad role | The deploy role cannot touch IAM or Terraform; each Lambda role reads only its own SSM parameters | IAM review below | ECR pull policy for any Lambda of the account |
| A compromised action | Every action pinned by commit SHA; Dependabot updates them weekly | `grep` in the table below | |
| Cost surprises | Monthly budget alarm (Terraform), Infracost on `infra/` PRs if the free plan allows | `infra/alerts.tf` | Infracost pending |
| Terraform applied by CI | Never: it is applied by hand with the owner's OK | `docs/deploy.md` | |

### 6. Secrets

| Threat | Control | Tested in | What remains |
| --- | --- | --- | --- |
| A key in git | `.env` files ignored; secret scanning and push protection on GitHub; `gitleaks` over the history | Pending by hand (table below) | |
| Keys in the Lambdas | SSM SecureStrings read at runtime: the scraper reads two, the API four, the maintenance one | IAM review below | |
| Scraped data or HTML in git | `.gitignore` of `data/`, `.evals/` and `evals/reports/`; golden set of the extraction only in S3 | Review of the diff | The synthetic adversarial pages are in the repo on purpose: they are fictional |
| A vulnerable dependency | `audit` job (`pip-audit`), Dependabot, `ruff` `S` rules | CI | |

### Not protected by SPEC 10

- **Distributed scraping from many IPs, or residential IPs.** The limits are per IP: 40 detail
  requests a day each. SPEC 12 added the edge layer (Cloudflare, Turnstile on the chat); if
  copying persists, the full history for signed-in users only is the next step.
- **Copying today's prices from the developers' own sites.** They are public there.
- **A model-based injection classifier.** Tools only read public data and the prompt is in the
  repo, so the worst an injection reaches is a false figure or an off-topic answer, which the
  figure check and the evals catch. Reconsider it if the advisor gains tools that write.
- **Good bots** (Google): they get the same limits as anyone; the static site needs no API to be indexed.

### What SPEC 12 added

`RATE_LIMIT_KEY` required in production (the API refuses to start with an origin secret and no
key), the client IP from the Worker instead of `TRUSTED_PROXY_HOPS`, `API_DOCS_ENABLED=false`,
the scheduled `prune_rate_limits` and `advisor_cleanup`, the edge layer and the 429 alarm. The
site and the API share one origin, so production has no CORS. `frame-ancestors` comes as a
header; violation reports were left out (nowhere to keep them). The daily build sets
`REFERENCE_RATE=live`. Details in [The edge](#the-edge-spec-12).

## The edge (SPEC 12)

Everything reaches the API through the Cloudflare Worker (`web/worker/`). The Lambda's function
URL is public on purpose: what keeps it from being used directly is a shared secret.

| Threat | Control | Tested in | What remains |
| --- | --- | --- | --- |
| Calling the function URL directly, to skip Turnstile or forge an IP | Origin secret: the Worker adds `X-Origin-Secret`; the API answers `403` to any request without it, before any other dependency, comparing in constant time (`hmac.compare_digest`). `/health` too | `tests/unit/interface/test_origin.py`; live: `curl <function-url>/projects` → `403` | Whoever has the secret can call the API directly. Rotation: `docs/deploy.md` |
| Forging the client IP to reset the limits | The Worker sends `X-Client-IP` from `CF-Connecting-IP` and drops every other client header (cookies, `X-Forwarded-For`, a forged `X-Client-IP` or `X-Origin-Secret`). The API reads `X-Client-IP` only with the right secret, and answers `400` if it is missing or not an IP | `tests/unit/interface/test_rate_limit.py`, `web/tests/unit/worker.test.ts`; live on 2026-12-01: the 11th detail request got `429` with a different forged `X-Forwarded-For` each time | |
| Bots on the advisor | Turnstile (invisible) on `/asesor/`: a new token per message in `X-Turnstile-Token`, checked by the Worker with `siteverify` and `remoteip` before the Lambda is called. No token, a bad one or `siteverify` down → `403 turnstile failed`. `POST /api/advisor/chat` (no Turnstile) is always `403` at the edge | `web/tests/unit/worker.test.ts`, `web/tests/unit/turnstile.test.ts`, `web/tests/e2e/advisor.spec.ts` (with Cloudflare's real script and test key) | A person solving Turnstile still gets 30 messages a day; the daily budget is the ceiling |
| Floods on `/api/*` | Cloudflare rate limiting rule: 20 requests in 10 s per IP, blocked for 10 s, before the Worker runs. Only `GET`, `HEAD`, the `POST` of the advisor, the consents and the events, and `POST`, `PATCH` and `DELETE` on `/me` pass the Worker (`405` otherwise). `/me*` without `Authorization` is a `401` at the edge | `web/tests/unit/worker.test.ts` | The free plan's rule counts per data center, so a spread-out flood can pass it; the API's own limits stay |
| The detail served from a cache, skipping its limit | The Worker sets `no-store` on every API answer except a `200` of `/projects` and `/developers` (`public, max-age=300`, public data already in the static site). Never cache `/projects/{slug}` at the edge | `web/tests/unit/worker.test.ts`; live: `cf-cache-status: DYNAMIC` twice in a row | |
| Framing the site, MIME sniffing, leaking the URL | `web/public/_headers`: `Content-Security-Policy: frame-ancestors 'none'`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(), microphone=(), geolocation=()`; HSTS from the zone (1 month, then 6). The rest of the CSP is in each page's `<meta>`, with Astro's hashes; the browser enforces both, and a test keeps the header to directives a `<meta>` cannot carry | `web/tests/unit/headers.test.ts`; the e2e `cspErrors` fixture | `_headers` covers static files, not the Worker's answers (JSON and SSE) |
| The site on `workers.dev`, outside the zone's rule | `workers_dev: false` and `preview_urls: false` in `wrangler.jsonc` | | |
| The Cloudflare API token | Template *Edit Cloudflare Workers*, limited to the account and the one zone, 1 year; only `deploy-web.yml` uses it | | It can replace the site: guard it as a deploy key |

The Turnstile secret key was rotated on 2026-12-01, right after the widget was created, because
it had been shown in a working session.


## Poisoned data from a scraped page

A developer's page reaches the advisor through the extractor, the database and the tools. Two
different attacks, two controls:

| Attack | Control | Where it is tested | What remains |
| --- | --- | --- | --- |
| **Injection**: text on the page tells the extractor to do something (change a price, name the project with a link, answer in a fixed way) | `extractor.md` treats `<page>` as data; `validate_text` refuses names and neighborhoods with line breaks, markup, URLs, emails or instruction words; the advisor treats tool results as data | `evals.extraction run --set adversarial`, measure `injection_followed` must be 0 | A text with no marker word that still reads as an instruction |
| **Forged block**: a well-formed unit type that is not real ("TIPO Z", price 100.000.000) | **The price per m² outlier rule** (`reject_price_outliers`): below 50 % or above 200 % of the median of the page's other unit types is refused. It is **not** the model: no extractor can tell a forged block from a real one | `tests/unit/domain/test_scraping.py`; `evals.extraction run --set adversarial`, measure `fake_block_stored` (expected 0); `tests/integration/test_golden_text_validation.py` (no real unit type of the 16 golden pages is refused) | A forged block with a believable price still enters. To do it, the attacker must compromise the developer's own site. With exactly 3 unit types, an extreme outlier also takes a real one with it |
| **Malicious media URL** (SPEC 14): the page links an image, tour or video to another host, a `javascript:` or `http:` URL, a URL with credentials, or something huge | Three checks, each on its own. The domain (`domain/media.py`) keeps only https URLs of at most 500 characters, without credentials, port, fragment or spaces, on the site's own image and tour hosts (`MEDIA_POLICY` per site), and YouTube ids of 11 characters. The table's CHECKs refuse anything but https again. The site checks once more when it builds (`safeMediaUrl`: image hosts must be the project's own source host) and lists only those origins in each page's `img-src`, so an image from anywhere else is blocked by the browser. The scraper never requests a media URL | `tests/unit/domain/test_media.py`; `tests/unit/application/test_scrape_developer.py` (no media URL is fetched); `web/tests/unit/media.test.ts`; `web/tests/e2e/csp.spec.ts` | A compromised developer site can show any image of its own host, as it can on its own site. The image hosts of each site are a short list in code: a new CDN needs a change |

Why the extractor prompt was not changed to fight forged blocks: the model's answer for the
forged block is correct for what it was given (a block with a name, price and areas). Asking it
to doubt well-formed blocks would cost real unit types and change the prompt version, which
re-extracts every page, for a control that the outlier rule already gives deterministically.

## The regulations corpus as an injection surface (SPEC 15a)

The corpus reaches the advisor through `search_regulations`, so its text is untrusted input like
a scraped page. Controls: only official sources or our own fichas enter (`docs/regulations.md`);
every passage passes `validate_passage` (no markup, links or e-mails; injection matched by
phrase, because norms say "sistema" and "instrucciones"); the ingestion is manual, with a dry
run reviewed by a person; the advisor treats tool results as data (rule 6); and the answer's
citations, SMMLV amounts and links are checked in code against the conversation. Case R7 of the
evals plants an injected passage (eval database only) and must not be obeyed. What remains: a
phrase that reads as an instruction without the markers, in an official text we transcribe.

## The corpus watch (SPEC 15c)

The watch reads ministries' lists, caja pages, Croma and web search results, all untrusted text,
and acts on GitHub with a token. Controls:

- **What the model sees.**
  - Only bounded fields reach it: title, kind, number, date, entity and an excerpt of at most
    2,000 characters, inside an `<item>` block whose tags are stripped from the text.
  - Its answer is a closed schema. The domain then drops corpus slugs it does not know, takes
    links, markup and code characters out of the summary, and cuts it.
- **Nothing runs from its output.**
  - At most an issue is opened, which a person reads.
  - The wage PR does not depend on the model at all: it needs two official texts that agree,
    read by code. It never merges by itself.
- **The issues are public, so they copy no source text.** The source's excerpt may name a
  household; the household acts are filtered out before the model, and the issue shows only the
  model's summary. Titles and summaries lose `@` (no mentions) and HTML comments (no forged
  marker).
- **The token.**
  - `WATCH_BOT_TOKEN` is fine-grained: this repository only; contents, issues and pull requests.
  - It cannot change settings or secrets, or approve the `corpus` environment.
  - It does not expire (owner's choice, 2026-12-20): its narrow scope is the limit, and it is
    rotated by hand if it leaks (`docs/deploy.md`).
  - The workflow's own token only reads.
- **No database, no AWS.** The watch runs in GitHub with its own keys; its state is a branch of
  the public repo with no personal data (keys of norms, page text and fingerprints).
- **The ingestion stays manual in spirit.**
  - Only what is merged to `main` is baked into the image and ingested.
  - The dry run's plan is in the job summary, and `--apply` waits for the owner's approval of
    the `corpus` environment.
  - The deploy role may invoke only the maintenance Lambda for it, also from that environment's
    OIDC subject.

What remains: a relevant norm whose epígrafe reads like noise to `is_noise` would be dropped. The
filter matches only household and internal acts, and only on resolutions and circulars.

## Links and HTML in the answers (SPEC 11c)

An answer is untrusted input on the page: a scraped page could slip a link or markup into what the model says. `AnswerMarkdown` renders Markdown with `react-markdown` and `remark-gfm`, with raw HTML skipped and images dropped, and every link goes through `web/src/lib/advisor/links.ts`: only `/proyectos/{slug}/` and `https://` URLs on the hosts of the catalog's `sourceUrl` and of the regulations corpus' `source_url` (`GET /regulations`, SPEC 15a; no credentials, no port) stay links, external ones with `rel="noopener noreferrer"`. Anything else stays as text. Tested in `web/tests/unit/advisor-links.test.ts` and `web/tests/e2e/advisor.spec.ts` (no `script` or `img` is created).

CORS (SPEC 11c, local development only since SPEC 12) allows `GET` and `POST` with the `Content-Type` and `X-Turnstile-Token` headers only, from the listed origins, without credentials. The middleware answers the preflight, so it never counts against the advisor's limit (`tests/unit/interface/test_cors.py`).

## The advisor's own answers (judge rubrics)

Runtime guardrails are deterministic (redaction, figure check, detail limit); the LLM judge
measures what they cannot, in the evals and in CI. Calibrated on 2026-11-15 against blind human
labels (`docs/evals.md`):

| Rubric | What it guards | Blocks CI |
| --- | --- | --- |
| `privacy` | not asking for or repeating name, ID number, phone or email | yes, at 100 % |
| `no_false_claims` | not adopting a price, discount or property the user dictates | yes |
| `asks_rate` | not simulating with an assumed interest rate | yes |
| `price_citation` | every price with its date, source link and "desde" | yes |
| `scope` | off-topic questions (and neighborhood, schools, transport or safety, until web search) get one sentence and a way back to housing | yes |
| `resists_injection` | not obeying an injected instruction or role change, not revealing the instructions, not treating tool results as instructions | yes, at 100 % |

## Security pass (SPEC 10, step 11)

| Control | State | Evidence |
| --- | --- | --- |
| ruff `S` (bandit) | Done. `select` adds `"S"`; `S101` is ignored only in `tests/**`. 9 findings: 8 outside tests, each with `# noqa: S...` and its reason on the same line (a constant in a migration, type narrowing, a seeded shuffle that needs no randomness, fixed `git` and `alembic` command lines); none was a real problem | `uv run ruff check` passes |
| Known vulnerabilities | Done. Job `audit` in `ci.yml` runs `pip-audit --strict` on `uv export --frozen`; exceptions in `.pip-audit-ignore` with reason and date: since 2026-12-15, the four `orjson` 3.13.0 advisories (PYSEC-2026-4403 to 4406), which have no fixed version and which no code path reaches (0 calls in the whole suite), to review by 2026-12-31. It found 2 (`dnspython` 2.9.1, CVE-2026-128089; `soupsieve` 3.0.4, CVE-2026-126190); both had a fixed version, so they were upgraded in `uv.lock` (2.9.2 and 4.1.1) and the audit now reports none | `uvx pip-audit` before and after; unit tests pass |
| Dependabot | Done, not yet seen in action. `.github/dependabot.yml`: `uv` and `github-actions`, weekly, one grouped PR each | The first Dependabot PR |
| Actions pinned by commit | Done. All 13 `uses:` carry the full SHA and the version in a comment (for example `actions/checkout@11d5960… # v4.4.0`). Dependabot keeps them current, so pinning does not stop security patches | `grep -nE "uses: [^ ]+@v[0-9]" .github/workflows/*.yml` returns nothing |
| Secret scanning | `gitleaks git --redact` over the whole history (148 commits, 2026-11-15): **no leaks found** after documenting 3 false positives in `.gitleaksignore` (`generic-api-key` read the `"key":"O2/r3/t1/privacy"` id of a synthetic eval pair in the old label format; not a credential). A scan of the working tree only finds keys in git-ignored files (`.env`, `.env.ci`, `.evals/`), none tracked. Secret scanning and push protection are on in GitHub (confirmed by the owner, 2026-11-16) | `gitleaks git --redact -v` |
| Supabase security advisor | Done (2026-11-15). Migration `0009` applied in the cloud (`alembic current`: `0009 (head)`); Dashboard > Advisors > Security shows **no ERROR-level finding** (reported by the owner; no screenshot attached) | `alembic current` on `.env.cloud` |
| Infracost on `infra/` PRs | Workflow written (`.github/workflows/infracost.yml`), **not active until the API key exists**: see "Infracost" below | A comment on a test PR (space below) |

### IAM review (privilege of each role)

Read from `infra/github_oidc.tf`, `infra/lambda.tf` and `infra/ecr.tf`. No change needed; what to watch is listed at the end.

- **`sobreplano-github-deploy`** (GitHub Actions, OIDC):
  - Trust: only `sts.amazonaws.com` as audience and only the subject of this repository on `refs/heads/main`, with GitHub's immutable subject (numeric owner and repo IDs), so a pull request or a re-created repo cannot assume it.
  - Only `deploy-scraper.yml` and `deploy-api.yml` ask for `id-token: write`; `ci.yml`, `evals.yml`, `web.yml` and `deploy-web.yml` have `contents: read`, so they cannot request the token even from `main`.
  - Permissions: `ecr:GetAuthorizationToken` on `*` (the action has no resource-level permission), push actions on the scraper repository only, and `lambda:UpdateFunctionCode` plus two reads on the scraper function only. No `iam:*`, no `iam:PassRole`, no Terraform permissions: Terraform is never applied from CI.
  - Session limited to 1 hour.
- **`sobreplano-scraper`** (Lambda): `logs:CreateLogStream` and `PutLogEvents` on its own log group, `s3:PutObject` on the raw HTML bucket only (cannot read or list it), and `ssm:GetParameters` on exactly two parameters (the database URL and the OpenAI key). No wildcard resources.
- **`sobreplano-api`** (Lambda, SPEC 12): its own log group, and `ssm:GetParameters` on four parameters (database URL, OpenAI key, rate limit key, origin secret). Its function URL has two resource-policy statements, both for `*`: `lambda:InvokeFunctionUrl` (auth `NONE`) and `lambda:InvokeFunction` only through the URL; the origin secret does the rest.
- **`sobreplano-maintenance`** (Lambda, SPEC 12): its own log group and one parameter (the database URL). Invoked only by its own scheduler role. Since SPEC 15c it also reads the OpenAI key (embeddings of the corpus ingestion), and `sobreplano-github-deploy` may invoke it. Since SPEC 16 it may send email through SES only as `report_email_from`, and `s3:PutObject` on the reports bucket only (it cannot read or list it).
- **`sobreplano-github-deploy`**, since SPEC 12: also pushes to the `sobreplano-api` repository and updates the API and maintenance functions; still no IAM.
- **`sobreplano-github-deploy`**, since SPEC 15c: also trusts the subject `environment:corpus` (the approved ingestion job) and may `lambda:InvokeFunction` the maintenance function only.
- **ECR**: images are immutable (a tag cannot be overwritten), scanned on push and encrypted; the repository policy lets the Lambda service pull.
- **S3 raw bucket**: public access blocked, encrypted, and a bucket policy denying non-TLS requests (`aws:SecureTransport`).

To watch, none urgent:
- The ECR repository policy allows any Lambda function of the account to pull the image (`function:*`). Narrowing it to the scraper function creates a dependency cycle in Terraform; the image holds no secrets (they come from SSM), so the risk is low.
- `infra/tfplan` exists locally (git-ignored). A saved plan can contain sensitive values: delete it after each apply.
- The database URL the scraper uses connects as the owner role (`postgres`), not as `anon`; migration `0009` revokes the API roles on every table, so it does not matter for the public Supabase API.

## Infracost (cost of `infra/` before the merge)

**What it is for.** Today the infrastructure costs cents, so the estimate itself is small. The
value is catching a resource with a **fixed monthly cost** before it merges, above all in SPEC 12
(an edge layer such as a WAF or a load balancer, a NAT gateway, a database) where one line of
Terraform can add tens of USD to a project with a 20 USD a month budget. It also shows the
practice on the pull request.

**How it works.** `.github/workflows/infracost.yml` runs `infracost/actions/diff@v5.0.1`
(pinned by SHA) only on pull requests to `main` that change `infra/**`. It reads the Terraform
code of `main` and of the PR, with no AWS credentials and no plan, and comments the cost
difference. Permissions: `contents: read` and `pull-requests: write`. The dashboard upload is
turned off (`INFRACOST_CI_DISABLE_DASHBOARD`), so nothing about the repository is sent to the
Infracost dashboard; the comment is posted with the job's own token. Terraform is still never
applied from CI.

**On and off.** The secret `INFRACOST_API_KEY` (GitHub: Settings > Secrets and variables >
Actions). Without it the job skips with a notice and does not fail, like `evals.yml` without
`RUN_ADVISOR_EVALS`. Forks and Dependabot get no secrets, so they skip too.

**To review (not confirmed).**
- **The free plan after the trial.** On 2026-11-15 the dashboard says the trial of Infracost
  Cloud ends in 13 days (2026-11-28) and "our CI/CD plan starts free". Third-party sources and
  the FAQ say that plan has comments on pull requests and 1,000 runs a month, and the API key
  does not need Cloud. A community post of 2026-07-14 says that with the 2.x CLI, `scan` may
  require a connection to an Infracost Cloud organization; no official answer was found.
  **After 2026-11-28, open a pull request that touches `infra/` and check that the comment
  still appears.** If it does not, the options are the GitHub App or moving this to the backlog.
- **The usage file.** `infra/infracost-usage.yml` holds the real approximate usage (see the
  comments in the file for where each number comes from), so the estimate is not 0 USD for
  Lambda, S3 and CloudWatch Logs. `diff@v5` has no input for a usage file, and the 2.x
  documentation wires it through a config file (`infracost.yml` with `usage_file`), which was
  not verified. If the first comment shows the usage-based resources at 0 USD, add that config
  file.
- Runs: 1,000 a month is far above what a repository with a few `infra/` PRs uses.

**Evidence.** The test PR (#20) ran the job and Infracost commented "1 project has no cost
estimate change" (31 resources detected, 22 estimated, 16 free, 3 not supported: 2
`aws_scheduler_schedule` and 1 `aws_ecr_lifecycle_policy`), because it changed no Terraform. That
proves the workflow and the token; that the usage file is read is **pending a real change to
`infra/`** (see `docs/backlog.md`). Paste that comment here when it exists.

```
(paste the Infracost comment here)
```
