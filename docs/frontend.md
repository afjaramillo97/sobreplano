# Frontend (SPEC 11a, 11b, 11c, 11d, 12, 13, 14, 16)

The site in `web/`: a static Astro 7 site with React islands (the price history, the search, the advisor, the calculator, "¿Me alcanza?" and the comparison), built from the read API. Its design rules (tokens, contrast, what CI rejects) are in [`web/DESIGN.md`](../web/DESIGN.md).

## How it gets its data

```text
pnpm build
  -> GET /projects, 50 at a time until total      (SOBREPLANO_API_URL, at build time)
  -> one HTML page per project, og:image per project, sitemap
  -> datos.gov.co, only with REFERENCE_RATE=live           (the bank rate, SPEC 11d)
  -> GET /regulations and GET /minimum-wages               (/normas/ and the advisor's links, SPEC 15c)
  -> raw.githubusercontent.com, state.json of the branch regulation-watch (the watch's last run)
browser, on a project page
  -> GET /projects/{slug} when the chart comes into view   (PUBLIC_API_URL: /api in production, CORS locally)
browser, on any page with a project's image (SPEC 14)
  -> the developer's own site, for each image              (never through us: we store only URLs)
  -> www.youtube-nocookie.com, only after a click on a video
browser, on /proyectos/ (SPEC 11b)
  -> nothing from the API: the catalog comes inside the page and is filtered in memory
  -> tiles.openfreemap.org, only while the map is shown    (style, tiles, fonts, sprites)
```

The price history is never written into the HTML. Only the browser asks for it, so the API's per-client limit protects it (40 detail requests a day per IP, SPEC 10). The island gets only the slug. It never retries a `429` or a `404`, and never refetches when the tab regains focus.

| Variable | Used by | Example |
| --- | --- | --- |
| `SOBREPLANO_API_URL` | The build (server side only). Without it the build fails instead of publishing an empty catalog | `http://localhost:8000` |
| `PUBLIC_API_URL` | The browser (history chart and advisor), and the CSP's `connect-src`. Absolute, or a path on the site: with `/api` the CSP keeps `'self'` | `http://localhost:8000` |
| `PUBLIC_SITE_URL` | Canonical URLs, `og:image`, sitemap, `robots.txt`. Defaults to `http://localhost:4321` | `http://localhost:4321` |
| `PUBLIC_TURNSTILE_SITE_KEY` | The advisor (SPEC 12). Without it messages go without a Turnstile token, as against a local API | `1x00000000000000000000BB` (Cloudflare's invisible test key) |
| `PUBLIC_ACCOUNTS_ENABLED` | Accounts (SPEC 17a). `true` shows "Ingresar" and the invitations; then the next two are required | `true` |
| `PUBLIC_ALERTS_ENABLED` | Hearts, saved searches and alerts (SPEC 17b). `true` needs the accounts on, or the build fails | `true` |
| `PUBLIC_ACCOUNT_DATA_ENABLED` | Saving the simulation, the subsidy profile and answers in the account (SPEC 17b, part B). Same condition | `true` |
| `PUBLIC_SUPABASE_URL`, `PUBLIC_SUPABASE_PUBLISHABLE_KEY` | The sign-in and the CSP | `http://127.0.0.1:55321`, any text (the tests answer for Supabase) |
| `PUBLIC_GOOGLE_CLIENT_ID` | Google's button; without it only the code shows | `e2e.apps.googleusercontent.com` |
| `PUBLIC_AUTH_TURNSTILE_SITE_KEY` | The sign-in's own Turnstile widget | `1x00000000000000000000BB` |
| `REFERENCE_RATE` | The build. `live` reads the bank rate from datos.gov.co; unset (CI, tests) uses the versioned file | `live` |
| `PUBLIC_MEDIA_TEST_ORIGIN` | Test builds only (SPEC 14): the fictitious catalog's images come from this loopback origin over `http`. Production leaves it unset, so only `https` images on the project's own host pass | `http://127.0.0.1:4410` |
| `E2E_PORT` | Playwright's preview, when 4321 is taken | `4401` |
| `CORS_ALLOWED_ORIGINS` (API) | Lets the site's origin read the API. A JSON list, in single quotes in `.env`, because uv drops bare inner quotes | `'["http://localhost:4321"]'` |

In production (`deploy-web.yml`, SPEC 12) the build runs with `SOBREPLANO_API_URL=https://viviendasobreplano.com/api`, `PUBLIC_API_URL=/api`, `PUBLIC_SITE_URL=https://viviendasobreplano.com`, `REFERENCE_RATE=live` and the real Turnstile site key. The live rate query waits up to 30 s and is tried twice (datos.gov.co took over 15 s on uncached queries in the first daily builds); if both fail, the build logs it and uses the versioned file.

## In production (SPEC 12)

The site is the static `dist/` plus a Cloudflare Worker (`web/worker/`, `web/wrangler.jsonc`), published with `wrangler deploy`. Static files are served by Cloudflare without running the Worker; only `/api/*` runs it (`run_worker_first`), and the Worker bridges it to the API's Lambda. What it checks and why: `docs/security.md` (The edge). How it is deployed: `docs/deploy.md`.

- **`worker/bridge.ts`** holds the logic as pure functions, tested in `tests/unit/worker.test.ts`; `worker/index.ts` holds only the `export default` (workerd treats every named export of the main module as an entrypoint). A `HEAD` is asked to the API as a `GET`, since FastAPI answers `HEAD` with `405`.
- **Headers:** `public/_headers` adds `frame-ancestors 'none'` and the other security headers. The rest of the CSP stays in each page's `<meta>`, because its hashes change with every build; `/asesor/` adds Turnstile to its own `<meta>` with `Astro.csp` (adding a script source drops Astro's default `'self'`, so the page puts it back). `tests/unit/headers.test.ts` keeps the header to directives a `<meta>` cannot carry.
- **Turnstile:** `src/lib/advisor/turnstile.ts` loads Cloudflare's script on the first message, renders the invisible widget once (`execution: "execute"`) and asks a new token per message. A `403 turnstile failed` shows "No pudimos comprobar que eres una persona." with Reintentar.
- **robots.txt** disallows `/api/`.

Try the Worker locally against a local API started with an origin secret:

```bash
ORIGIN_SECRET=dev-origin-secret CLIENT_IP_HEADER=x-client-ip RATE_LIMIT_KEY=dev-hmac-key \
  uv run --env-file .env uvicorn sobreplano.interface.api.main:app --port 8001
printf 'API_ORIGIN=http://127.0.0.1:8001\nORIGIN_SECRET=dev-origin-secret\nTURNSTILE_SECRET_KEY=1x0000000000000000000000000000000AA\n' > web/.dev.vars
pnpm --dir web exec wrangler dev --port 8787     # needs a built web/dist
```

`web/.dev.vars` is git-ignored. `1x0000000000000000000000000000000AA` is Cloudflare's test secret that accepts any token.

## Projects no longer published (SPEC 13)

The site never decides whether a price is current: it maps the API's `status` (`docs/schema.md`,
publication rule) in `src/lib/projects.ts` (`current`, `not-published`, `no-price`). A missing or
unknown `status` stops the build: it means the API is older than the site (`docs/deploy.md`).

- **`listed()`** (`src/lib/catalog.ts`) leaves out the `not-published` projects. It feeds
  `/proyectos/` (list and map, which share the index written into the page), `/calculadora/` and the
  home page (`mostRisen` and `catalogStats`: the counter says "proyectos publicados").
- **The project page stays** (`/proyectos/[slug]`), with the history: a notice under the header,
  "{Constructora} ya no publica precios de este proyecto. Último precio visto el {fecha}.", and a
  price card that says "Último precio visto" (`ProjectView.lastSeen`: the cheapest unit type seen on
  the project's last day) instead of "Desde", without the change and without "¿Me alcanza?". Its
  unit types read "No publicada desde el …".
- **The comparison** gets every project, so a saved one that was retired keeps its column: "Desde"
  says "Ya no se publica", and "Última observación" says "Ya no se publica" with "Último precio visto
  el …" under it.
- **The advisor** gets every project too, so its cards (`ProjectCard`, `ProjectPanel`) can say
  "Ya no se publica" for a retired project it names.

**Sold, withdrawn and priced as a whole (SPEC 16).**

- `listed()` also leaves out `sold-out` and `withdrawn` projects. Their page stays: "Vendido" under
  the title, a notice, the last price and the history. A withdrawn project's page has no link to the
  developer's site, since it usually leads to a general listing.
- `ProjectView.projectFrom` is the project's own "desde", only when no unit type has a current price.
  Cards, page, comparison, panel and `og:image` say it is the project's. The search orders and filters
  by it, but it never passes a room or area filter.
- "Lanzamiento" shows on the card and the page.
- Unit types no longer published go folded under the others (`UnitTypesTable.astro`), unless there are
  no others.
- `housing_class` sets the VIS or not VIS rate of "¿Me alcanza?", with a button to change it, and the
  calculator's initial choice through `/calculadora/?vivienda=vis`. It is saved only if the person then
  changes something there.

The fictitious catalog has one project of each kind: Jardines de San Cristóbal (a VIS launch with only
its own "desde") and Colinas de Barbosa (sold). `withdrawn` needs scraper runs, so only Vitest covers it.

The fictitious catalog keeps one retired project, Portal de los Sauces (Altamira, last seen 3 Oct),
and one retired unit type inside a current project, the Estudio of Distrito Laureles;
`tests/unit/catalog.test.ts` and `tests/unit/evals/test_fictitious_catalogs.py` fail if another one
appears by accident.

## Views, clicks and links out (SPEC 16)

- **What counts** is in the markup: `data-event="site|whatsapp|tour|video|plan|advisor_link"` on the
  link or button, inside an element with `data-event-project={slug}`; `data-event-view` on that element
  counts the page. A page that uses them calls `initEvents()` (`web/src/lib/events.ts`), which listens
  on the document and works for islands too.
- **How it is sent:** `navigator.sendBeacon` to `POST /events` with the project and the kind, once per
  pair and browser session (`sessionStorage`, `sobreplano.eventos.v1`), only from a visible tab. A page
  opened in a background tab counts when it is first looked at. An error never stops the click.
- **Links to a developer** go through `referralUrl(url, slug, kind)`, which adds `utm_source=sobreplano`,
  `utm_medium=referral`, `utm_campaign={slug}` and `utm_content={kind}`. The advisor's answers get them
  too when the link is a project's own page. Images and the video player do not: nobody visits them.
- **"Escribir por WhatsApp"** (`whatsappUrl`) shows on a project on offer whose developer publishes a
  number. The attribution is in the message, which the person can edit.
- **Structured data:** `web/src/lib/structured-data.ts` writes a schema.org `ApartmentComplex` on each
  project page, without prices or offers.

Playwright records the beacons instead of sending them (`web/tests/e2e/events.spec.ts`). Against a
local API a beacon fails: it is a cross-origin request with credentials, which that API refuses.

## Developer media (SPEC 14)

Images, tours and videos come from the API (`cover_image_url`, `media`, and `floor_plan` and
`tour_url` per unit type) and are loaded by the browser from the developer's own site. Nothing is
downloaded, optimized or copied into the build (constitution 1.2.0, principle 3): no
`astro:assets`, and `og:image` keeps our drawing.

- **Checked again at build time** (`src/lib/projects.ts` with `src/lib/media.ts`): an image must be
  `https`, without credentials, port or fragment, on the project's own source host
  (`safeMediaUrl`); a tour, any `https` page (`safeLinkUrl`); a video, an 11-character YouTube id.
  Anything else is dropped, and the page shows our drawing.
- **Where they show.** The project page: a gallery (`ProjectGallery.astro`, laid out by
  `src/lib/media-gallery.ts` without hydrating anything): from 1024 px one large image and four
  small ones, with "Mostrar más" opening a native `<dialog>` with all of them in one column; below
  that, one image at a time with scroll-snap and a "1 / N" counter. Under it, the credit with a
  link tagged with UTM (`referralUrl`), the reference notice, the tours and the videos
  (`MediaLinks.astro`). The unit types table has a "Planta y recorrido" column. Covers on the
  listing and map cards, the home page, the advisor's cards and panel, and each column of the
  comparison use the developer's small variant (`cardUrl`); the gallery passes both with `srcset`.
- **The listing's card photos** (SPEC 14, step 14). On `/proyectos/` each card carries up to 5
  photos, cover first, small variants (`cardImages`, `SearchItem.images`, set by the page; the
  map's floating card, the home page, the advisor and the comparison keep the cover alone).
  `ProjectCard` stacks them and fades between them in 200 ms. With a mouse, two arrows show on
  hover or keyboard focus (`PhotoArrow`, buttons beside the link, never inside it, hidden on a
  touch screen with `pointer-coarse:`); on a touch screen a horizontal swipe of 40 px changes the
  photo instead of following the link, and `touch-action: pan-y` leaves vertical scrolling to the
  page. Dots under the photo mark which one shows. Photos 2 to 5 ship deferred and are fetched on
  the first hover, focus or swipe. Without JavaScript, the cover alone. About 0.8 KB gzip more
  on the listing's first load.
- **The floor plan viewer** (SPEC 14, step 16). "Ver planta" is a link to the plan on the
  developer's site. `src/lib/plan-viewer.ts`, without hydrating anything, turns a plain click
  into the page's one `<dialog>` (in `UnitTypesTable.astro`): the plan whole, `object-contain`,
  over an `action-dark` backdrop at 80 %, beating while it loads, with the credit and the
  reference notice. Cmd, Ctrl, Shift or the middle button, and no JavaScript, open it in another
  tab as before. Esc, "Cerrar" or a click on the backdrop close it; the focus goes back to the
  link. A plan that fails hides its frame and leaves the link to the developer's site.
- **Videos** show behind "Ver video" ("Ver video (1 de 2)" with two): a developer's video may be a
  render or construction progress, and nothing tells them apart.
- **Loading.** `ProjectImage.tsx` draws our drawing underneath and the image on top. While it
  loads, the frame beats (`media-pulse` in `global.css`, `aria-busy`, no text); every pulse on the
  page beats together (`src/lib/media-reveal.ts`, one capture-phase listener for `load` and
  `error`, which sets `data-state`). If it fails, the image hides and the drawing stays, with no
  retry. With reduced motion, no pulse; without JavaScript, images show as plain `<img>`, except
  the gallery's deferred ones, which show the drawing (below).
- **Priority.** One image per page gets `fetchpriority="high"` and `loading="eager"`: the gallery's
  large image (our drawing on a project without photos), or the listing's first card. The rest of
  the gallery ships deferred (`ProjectImage`'s `deferred`: the URL in `data-defer-src`, no `src`)
  and `lib/media-gallery.ts` sets it at once from 1024 px (the collage) and on the strip's first
  swipe or touch below. `loading="lazy"` was not enough: Chrome fetches lazy images up to about
  1250 px away, sideways in a scroller too, so a phone downloaded four developer originals of
  about 500 KB alongside the LCP (Atlántica, 2.6 MB, LCP 4.7 s on Lighthouse mobile in production,
  2026-12-09). Measured locally on the real catalog: Atlántica 2,920 → 1,069 KB, Villa Vento 915 →
  571 KB. The listing loads its first 4 cards eagerly (`EAGER_CARDS`) and the rest lazily. On the home page the hero
  drawing keeps the priority, and the covers load lazily with no preconnect. The photo sits inside a `<picture>`: React 19's server render would otherwise
  add a `<link rel="preload">` for it, a second high-priority request.
- **Preconnect.** The listing and the project page add `<link rel="preconnect">` to at most 4
  image hosts (`preconnectOrigins`, `BaseLayout`'s `mediaHosts`): each one opens a connection
  even when unused.
- **CSP per page.** The listing, the home page, `/asesor/`, `/comparar/` and each project page add
  to `img-src` only the origins of the images they can show (`imgSrcDirective`, through
  `Astro.csp.insertDirective`). A project page with a video adds `frame-src
  https://www.youtube-nocookie.com`; the iframe exists only after the click (`YouTubeFacade.tsx`).
  `tests/e2e/csp.spec.ts` scrolls each page to the bottom and fails on any violation.
- **Tours** are links that open the developer's page in a new tab (`TourLinks.astro`), never
  embedded.

### Testing with images

The fictitious catalog (`web/tests/fixtures/catalog.json`) points its media at three gradients of
our own in `web/tests/fixtures/media/` (`node web/scripts/make-test-media.mjs` writes them), never
real photos nor kit art. Playwright serves them with `python3 -m http.server 4410 --bind 127.0.0.1`
(`webServer` in `playwright.config.ts`; CI starts the same server for Lighthouse). The build must
have `PUBLIC_MEDIA_TEST_ORIGIN=http://127.0.0.1:4410`, or every test image is dropped.

The catalog covers each layout: Mirador de los Guaduales has 8 images, a tour, a video and a floor
plan with its own tour on Tipo A; Parque Central Sabaneta 1, Torres del Ancón 2 and Altos de
Niquía 4; Distrito Laureles links an image that answers `404`. `tests/e2e/media.spec.ts` checks
the gallery, the dialog, the table, the tours, the fallback, that YouTube gets no request before
the click, and the pulse (holding an image with `page.route`). Before a capture, `settle()` waits
for every image to load or fail (`mediaSettled`), so no screenshot depends on the moment of the
pulse.

## The search (SPEC 11b)

`/proyectos/` is one island (`web/src/components/search/SearchPage.tsx`, `client:load`). The build hands it every project as a `SearchItem` (`web/src/lib/search.ts`): only what the cards show, never the history. Its server render is the whole catalog without filters, so the page works and is indexed without JavaScript; the filter controls show only with JavaScript.

All the logic is pure and tested in `web/tests/unit/search.test.ts`: the URL, matching (every unit filter on the same unit type), the "desde" with filters (the cheapest unit type that passes), the four orders, the map bounds and the price histogram. It never calls `GET /projects`: the API allows 30 lists a minute per IP, which moving the map would use up. Reconsider it past about a thousand projects.

**The same rules in Python (SPEC 17b).** The alerts match saved searches in the server with
`domain/search.py`. Both sides pass `web/tests/fixtures/search-vectors.json`: a fictitious catalog, the
searches and what each must find, written by hand in `interface/cli/search_vectors.py`. To change a
rule: change it in both languages, add its case there and run
`uv run python -m sobreplano.interface.cli.search_vectors`; CI fails if the file is stale.

**A launch without a current price** is listed as "Lanzamiento · sin precio publicado", last in the
price orders and out of any price filter, had it a price before or not. If it had one, the card says it
with its day: "Último precio: $ 2.905,2 millones, el 3 dic 2026" (Reserva de los Bosques). The
status `price-pending` exists only in the site (`toProjectView`): the API still says `not_published`
or `no_price`.

### The URL

Every filter lives in the URL, in this order, with default values left out, so one search always gives one URL. `parseSearch` never throws: an invalid value is ignored and drops out on the next write.

| Parameter | Example | Rule |
| --- | --- | --- |
| `q` | `q=ditaires` | Free text, up to 80 characters; name, neighborhood, municipality or developer, without accents |
| `municipio` | `municipio=itagui,envigado` | `Municipality` slugs, comma separated |
| `constructora` | `constructora=ceiba-urbana` | A developer slug of the catalog |
| `precio_min`, `precio_max` | `precio_max=400000000` | Pesos, whole numbers |
| `alcobas`, `banos` | `alcobas=2` | Minimums, 1 to 5 |
| `area_min`, `area_max` | `area_min=50` | Whole m² |
| `lanzamiento` | `lanzamiento=1` | Only launches; any other value is ignored |
| `vis` | `vis=1` | Only what the developer announces as VIS, VIP or both; the unclassified are left out |
| `orden` | `orden=subida` | `precio` (default), `precio_desc`, `subida`, `nombre` |
| `mapa` | `mapa=6.1725,-75.6130,12.5` | Latitude and longitude with 4 decimals, zoom with 1 |
| `mover` | `mover=0` | Only while "Buscar al mover el mapa" is off |
| `vista` | `vista=mapa` | Only in the phone's map view (below 1024 px) |

Filters and order replace the history entry, so "Atrás" leaves the search in one step; typing, sliders and the map write after 250 ms (Safari throws after 100 history writes in 30 s). Only the phone's map view pushes an entry, so "Atrás" goes back to the list. The home page's search is a plain `GET` form to `/proyectos/` with `municipio` and `precio_max`.

### The map

`web/src/components/search/ResultsMap.tsx`, loaded with `import()` only when it is shown: from 1024 px beside the list, and below that after "Ver mapa". MapLibre GL JS 6 on OpenFreeMap's Positron (`STYLE_URL` in `web/src/lib/map-style.ts`), with land, parks and water repainted from the `map.*` tokens. Each project with coordinates is an HTML `<button>` pill; Supercluster groups pills closer than 72 px. MapLibre's worker is served from the site (`setWorkerUrl`), so the CSP needs `worker-src 'self'` and no `blob:` worker.

From 1024 px, with "Buscar al mover el mapa" on, the list shows the projects inside the map, and those without coordinates go last under "Sin ubicación publicada". If the style or the tiles fail, or there is no WebGL, the panel says "No pudimos cargar el mapa. La lista sigue funcionando." and the list stops filtering by zone.

JavaScript budget, gzip: the first load of `/proyectos/` is about 117 KB with the alerts on (120 at most, so there is hardly any room left: the next addition has to load later; the popovers and the "Más filtros" panel load on first use), the map chunk about 297 KB (320 at most) plus MapLibre's worker, about 157 KB, which runs off the main thread.

**Plan B for the tiles.** OpenFreeMap is run by one person, with no service agreement. If it goes away, cut a PMTiles file of the Aburrá Valley from the OpenMapTiles planet, put it in Cloudflare R2 (free egress), serve the same Positron style from the site pointing at it, and change only `STYLE_URL` and the CSP's map origin.

### Testing without the network

`web/tests/e2e/fixtures.ts` answers every request to `tiles.openfreemap.org` with `web/tests/fixtures/map-style.json` (land only, no tiles, fonts or sprites) and aborts the rest, so no test and no screenshot depends on the network. A test that wants the map down routes the same host to a `503`. The fictitious catalog has two projects about 240 m apart in Itagüí, to test the groups.

## The advisor (SPEC 11c)

`/asesor/` is one island (`web/src/components/advisor/AdvisorPage.tsx`, `client:load`), after the kit's *Message* screen. The build hands it the catalog as `SearchItem`s (for the small cards and the project in context) and the hosts of the developers' sites. The browser sends `POST /advisor/chat/stream` to `PUBLIC_API_URL` and reads the events with `fetch` and `eventsource-parser` (`web/src/lib/advisor/stream.ts`), one message at a time.

- **URL:** `c` (the `thread_id` of a stored conversation) and `proyecto` (a catalog slug, from the project page's "Pregúntale al asesor"); unknown values are ignored.
- **Storage:** `localStorage`, key `sobreplano.asesor.v1` (`web/src/lib/advisor/store.ts`): at most 30 conversations, deleted after 7 days without activity unless "Conservar mis conversaciones en este navegador" is on. Without storage (private mode, full quota) the page keeps the current conversation in memory and says so. A conversation the server no longer has (`404`) or that reached 20 messages (`409`) stays readable and is marked closed.
- **Links:** only project pages and the developers' hosts (`web/src/lib/advisor/links.ts`, see `docs/security.md`).
- **Errors:** the texts and actions of SPEC 11c §6 are in `web/src/lib/advisor/labels.ts`.
- **Weight:** the first load is about 110 KB gzip (150 at most); `react-markdown` and `remark-gfm` load with the first answer.

### Testing without the API

`web/tests/e2e/advisor.spec.ts` answers `POST /advisor/chat/stream` with fixed SSE bodies through `page.route`, so no test reaches the API or the model. The live steps need a body that arrives in parts, which `route.fulfill` cannot send, so that test swaps `fetch` with `addInitScript`. The tests wait for the island to hydrate before typing.

## Subsidy profile and data policy (SPEC 15b)

- **Legal texts from `legal/`.** `src/lib/privacy-texts.ts` reads them at build time with
  `import.meta.glob`: the newest `notices/advisor_profile/v*.es.md` (its two `- [ ] ` lines become
  the checkboxes, its hash is computed with `src/lib/legal.ts` exactly as the API does), the
  line of `notices/advisor_chat/`, and every `policy/v*.es.md`. `/privacidad/` shows the newest
  policy and `/privacidad/v{n}/` each one; **the build fails** while a policy keeps one of its
  three placeholders. A new version is a new file: nothing else changes.
- **Stores.** `src/lib/profile-store.ts` (`sobreplano.perfil.v1`: `incomeBracket`, `caja`) and
  `src/lib/privacy-store.ts` (`sobreplano.privacidad.v1`: the `subjectRef` created by
  `crypto.randomUUID()` only at the first permission, the local copy of each consent record, and
  whether the notice was closed without checking).
- **In `/asesor/`.** "Personalizar con mi perfil de subsidio" opens the notice with two unchecked
  boxes; the fields stay disabled until both are checked. "Guardar perfil" records the permission
  (`POST /consents`, with a Turnstile token) and only then keeps the profile. A message carries
  the profile while the last local record is a yes to the build's notice version, the switch
  "Responder sin mi perfil" is off for the conversation, and the server has not answered
  `consent_missing` since. "Mi perfil" (also `/asesor/#mi-perfil` from the footer) shows, edits,
  deletes, downloads (JSON) and withdraws, with the record's id. Brackets show in pesos with
  `GET /minimum-wages`, cached a day by the Worker; a calculator income becomes a suggestion,
  computed in the browser.
- **Tests.** `tests/unit/legal.test.ts` (the hash equals the API's), the stores' tests, and
  `tests/e2e/profile.spec.ts` with the three endpoints simulated: give, use, turn off, withdraw
  and ask again, `consent_missing`, a new notice version, the download, and that no URL ever
  holds the profile.

## Accounts (SPEC 17a)

How it works end to end is in [accounts.md](accounts.md); here, the site's side.

- **Loaded late.** `src/lib/account/open.ts` is what every page has: `openSignIn({ reason })` brings
  the window, React's root and `@supabase/auth-js` with `import()`. A page without an island gains
  under 1 KB gzip. `lib/account/session.ts` reads the stored session without that library, and
  `accessToken()` loads it only to renew.
- **The header is static HTML** with both states in it. A script before the first paint sets
  `data-cuenta` on `<html>` when both keys exist, and classes choose the state, so nothing flashes.
- **The notice** is read from `/cuenta/aviso.json`, written at build time from `legal/`, only on the
  last screen.
- **`/cuenta/`** is an island (`components/account/AccountPage.tsx`), `noindex` and out of the
  sitemap. Downloading or deleting with an old sign-in opens the same window to ask for a new code.
- **The advisor** sends the session with each question and, when a limit without an account is reached,
  shows the invitation (`invitationFor` in `lib/advisor/labels.ts`). The question stays in the box and
  the person sends it.
- **Tests.** `tests/unit/account.test.ts`, and `tests/e2e/accounts.spec.ts` with Supabase, Google's
  script and `/me` simulated. **The browser tests need a build with accounts on** (the variables
  above), as CI does; `tests/unit/accounts-csp.test.ts` covers the policies with them off.
- **Google's real button** cannot be seen without a real client: with an unknown one its iframe is a
  `403` and the box stays empty.

## Follow and alerts (SPEC 17b)

How it works end to end is in [alerts.md](alerts.md); here, the site's side. All of it is behind
`PUBLIC_ALERTS_ENABLED`; with it off the pages have no heart, tab nor "Avísame".

- **Loaded late.** A heart brings only `lib/account/follows.ts`, the page's one list of followed
  projects, shared by every island. The API's client loads with a session, and what a click does
  (`lib/account/following.ts`, with its windows) on the click.
- **One click.** Without a session the sign-in opens first and then the project is followed, the
  search saved or the topic turned on, without a second click. Closing the sign-in does nothing.
- **The question about the emails** comes once, after the first follow or saved search, and only if
  the account never answered. "Solo guardarlo" is a no, and is recorded. Closing the window is no
  answer: another page asks again.
- **`/cuenta/#siguiendo`, `#busquedas`, `#avisos`** are tabs of the account's island. The cards come
  from `/cuenta/proyectos.json`, written by the build.
- **`/alertas/baja/`** reads the token after `#` and only its button unsubscribes: mail scanners open links.
- **"Avísame"** is in `/calculadora/` (December and January, the wage), `/normas/` and under the
  advisor's answers about subsidies. The season is decided by the build, which runs every morning.
- **Tests.** `tests/unit/following.test.ts` and `tests/e2e/following.spec.ts`, with
  `account-fakes.ts` answering for Supabase and the API. That file **also runs in WebKit**, Safari's
  engine: `node_modules/.bin/playwright install webkit` once.

## Saving in the account (SPEC 17b, part B)

All of it is behind `PUBLIC_ACCOUNT_DATA_ENABLED`; with it off the calculator and "Mi perfil" are as
before and `/cuenta/` has no "Guardado".

- **Nothing goes up by itself.** `KeepLine` (`components/saved/`) shows where the data is: only here,
  saved, or changed since. Each change goes up with a tap.
- **The order of a save** is in `settle` (`lib/account/keeping.ts`): sign in, read the account's copy,
  let the person choose if there are two versions, ask for the permission, send. The permission is
  read from `GET /me` first, so no amount leaves the browser without it. "Ahora no" sends nothing.
- **Two versions.** `sobreplano.guardado.v1` remembers which version of the account this browser has
  seen. A change over a version it has seen is a change; a different one it has not seen opens the window, with
  neither marked. "Decidir después" changes neither, and the next visit asks again. The
  calculator asks on load; the profile, when "Mi perfil" opens, never over the conversation.
- **Another device.** A browser without data shows the account's, **in memory only**: on a shared
  computer nothing is left after signing out. It is written when the person edits or chooses it.
- **The advisor's permission** goes to the account when there is a session, and its last answer rules.
  A yes given before in this browser is confirmed once ("Ahora no" counts as asked).
- **Answers.** `lib/account/answers.ts` is the page's one list of saved answers, known by their text
  and day. The question is never sent.
- **`/cuenta/#guardado`** loads apart, because of its Markdown. Today's rate, the hosts an answer may
  link to and the project pages come from the build.
- **Tests.** `tests/unit/kept.test.ts` and `tests/e2e/saved.spec.ts` (Chromium and WebKit).

## The norms the advisor uses (SPEC 15c)

`/normas/` is a static page built from `GET /regulations` and `GET /minimum-wages`
(`src/lib/regulations.ts`); nothing in it runs in the browser. It lists, with the API's order:
- the norms, each with its kind, status, date, last review, official link and the versions of
  the articles the advisor quotes (in force or earlier, with their dates and the amending norm);
- the drafts and announcements, said to be no law;
- the fichas with their sources;
- the minimum wages with their decrees.

"Fuentes revisadas por última vez el …" comes from `last_run` of the watch's `state.json`. If
that cannot be read, the line is left out and the build goes on.

- **Links to it:** the footer ("Normas que usa el asesor"), and every advisor answer that used
  `search_regulations`, `smmlv_to_cop` or `caja_subsidy_bracket`.
- **The advisor's allowed links:** also take the hosts of the amending norms and of the minimum
  wages' decrees, so "Decreto 1469 de 2025 (fuente)" is a link.

## Calculator, "¿Me alcanza?" and comparison (SPEC 11d)

Everything is computed in the browser: no API call, and income and savings never go in a request.

| Page | Island | What the build hands it |
| --- | --- | --- |
| `/calculadora/` | `finance/Calculator.tsx` (`client:load`) | The catalog as `SearchItem`s, to count what fits, and the reference rate |
| `/proyectos/{slug}/` | `finance/AffordabilityBlock.tsx` (`client:visible`) and `compare/CompareButton.tsx` and `follow/FollowButton.tsx` (`client:visible` too: loaded with the page, they delayed the first photo on a phone and the LCP went over 2.5 s) | The "desde" price, its unit type and day, the rate |
| `/comparar/?p=a,b,c` | `compare/Comparison.tsx` (`client:load`) | `CompareItem`s (`lib/compare.ts`): current unit types with both areas, and the rate |

- **Maths:** `web/src/lib/finance.ts` is the port of `domain/finance.py` (decimals, never floats). `uv run python -m sobreplano.interface.cli.finance_vectors` writes what Python gives for fixed inputs to `web/tests/fixtures/finance-vectors.json`; `--check` fails CI if the file is stale. Change a formula in both places, then regenerate.
- **Calculator:** the max price never needs construction installments (the savings cover its down payment), so when the savings are the limit it also shows the price the income allows and what reaching it would take each month.
- **Comparison:** 2 to 4 projects, one area at a time (private or built, "No reportada" when missing, never estimated). The lowest price per m² is marked over every compared project. Price per m² rounds half to even, as the API does. Below 1024 px two columns show, each with a selector. In the local database (data up to 2 Nov 2026), 73 of 103 unit types report a private area (Constructora Capital 100 %, Londoño Gómez 32 %); all report a built one.
- **Selection:** the search's "Comparar" checkboxes and the project page's button. Opening `/comparar/?p=…` replaces the saved selection with the URL's; unknown and repeated slugs are ignored.

### Storage

| Key | What | Cleared by |
| --- | --- | --- |
| `sobreplano.finanzas.v1` (`lib/finances-store.ts`) | Income, savings, VIS or not, months, rate, term, down payment | "Olvidar mis datos" |
| `sobreplano.comparar.v1` (`lib/compare-store.ts`) | Up to 4 slugs | "Quitar todos" |
| `sobreplano.guardado.v1` (`lib/account/kept.ts`) | The account's id, the dates of the versions seen here and whether the advisor's question was asked. No amount | Another account's sign-in |

Without `localStorage` (private mode, full quota) the islands work in memory and say so.

### The reference rate

The average rate banks lent at for housing in the latest week, weighted by the amount disbursed, from the Superfinanciera's open data (dataset `qzsc-9esp`, format 414, weekly, CC BY-SA 4.0): VIS and not VIS, in pesos only. `web/src/lib/reference-rate.ts` queries it at build time when `REFERENCE_RATE=live` and falls back to `web/src/data/reference-rate.json` if the network fails or the answer does not pass (each rate 5 to 30 % EA and at least 50 loans, week under 45 days old).

To refresh the fallback, in a pull request: `pnpm --dir web rate:update`, then regenerate the screenshots. The 45-day limit applies to the live query only: an old versioned file is still used, and the cut-off date on the page is the only sign.

### JavaScript budget

`/calculadora/` and `/comparar/`: at most 90 KB gzip of initial JavaScript (89.5 kB and 85.8 kB when written; React alone is about 68). **Both are over it**: 100.1 and 93.7 kB on 2026-12-24 (100.0 with saving off), and 95.6 and 93.3 before SPEC 17b (`docs/backlog.md`). Their islands join classes with `cx`, not `cn` (tailwind-merge), import `button-variants.ts` rather than `button.tsx`, and use `finance/NativeSelect.tsx` instead of `ui/select.tsx`, whose icon brings every icon. CI does not check this budget.

## Running it locally

Node 24 and pnpm 12 through corepack (`corepack enable pnpm`, or `corepack pnpm …`). If `corepack enable` cannot write to `/usr/local/bin`, use `corepack enable --install-directory ~/.local/bin pnpm`.

The site is built and tested against the fictitious catalog (`web/tests/fixtures/catalog.json`), in a separate local database so the development data stays untouched:

```bash
supabase db start
# Recreate the sobreplano_web database, migrate it and load the fictitious catalog
uv run --env-file .env python -c "from pathlib import Path; from sobreplano.evals.advisor.database import prepare; print(prepare('postgresql+psycopg://postgres:postgres@127.0.0.1:54322/sobreplano_web', Path('web/tests/fixtures/catalog.json')))"
# The API on that database, without rate limits, open to the preview
DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:54322/sobreplano_web \
  RATE_LIMITS_ENABLED=false CORS_ALLOWED_ORIGINS='["http://localhost:4321"]' \
  uv run --env-file .env uvicorn sobreplano.interface.api.main:app --port 8000

pnpm --dir web install
SOBREPLANO_API_URL=http://localhost:8000 PUBLIC_API_URL=http://localhost:8000 \
  PUBLIC_MEDIA_TEST_ORIGIN=http://127.0.0.1:4410 pnpm --dir web build
pnpm --dir web preview          # http://localhost:4321
# The fictitious catalog's images (Playwright starts this one by itself)
python3 -m http.server 4410 --bind 127.0.0.1 --directory web/tests/fixtures/media
```

`pnpm --dir web dev` also works, with the same variables.

## Checks

| Command | What |
| --- | --- |
| `pnpm --dir web check` | `astro check`: types, 0 errors and 0 warnings |
| `pnpm --dir web test` | Vitest: formats, view model, history, search (also against the vectors the alerts share), map style, catalog coverage, contrast pairs, design rules, icons, the finance port against Python's vectors, the reference rate, the browser stores and the comparison. No test reaches the network |
| `pnpm --dir web rate:update` | Rewrites the versioned reference rate from datos.gov.co (reaches the network) |
| `pnpm --dir web rules` | Colors, radii, shadows and fonts outside the tokens fail, with file and line |
| `pnpm --dir web tokens` | Regenerates `src/styles/tokens.css`; CI fails if it changes |
| `uv run python -m sobreplano.interface.cli.export_openapi` then `pnpm --dir web api:types` | After any API change: the contract and its TypeScript types. `test_openapi_snapshot.py` fails until the contract is exported |
| `pnpm --dir web e2e` | Playwright against the build (API running): axe at 390 and 1440 px (also with "Más filtros" open and on the phone's map view), no horizontal scroll at 320 px, the `429` and `500` states, the keyboard, no CSP errors, and the search (`search.spec.ts`: filters and their URL, the map, its pills and groups, the phone's map view, the page without JavaScript), plus the calculator and "¿Me alcanza?" (`finance.spec.ts`), the comparison (`compare.spec.ts`), the developers' media (`media.spec.ts`) and each page's CSP (`csp.spec.ts`). A test that clicks or types right after loading waits with `hydrated()` first |
| `pnpm --dir web lhci` | Lighthouse CI on `/`, `/proyectos/`, one project page, `/asesor/`, `/calculadora/` and `/comparar/`, mobile, with the budgets in `web/lighthouserc.json` |

## Screenshots

The reference screenshots (`web/tests/e2e/visual.spec.ts-snapshots/`) are made and compared only on Linux, in the official Playwright image, because fonts render differently on each system. On macOS the visual tests are skipped. They are also skipped without the kit (`web/kit`), because they show its icons.

To update them after an intended change, run the build and the comparison in the image. Use a separate `node_modules` volume (the Mac one has macOS binaries), with the API above running on the host:

```bash
docker run --rm -v "$PWD:/work" -v sobreplano-web-node-modules:/work/web/node_modules -w /work/web \
  -e CI=1 -e SOBREPLANO_API_URL=http://host.docker.internal:8000 -e PUBLIC_API_URL=http://host.docker.internal:8000 \
  -e PUBLIC_TURNSTILE_SITE_KEY=1x00000000000000000000BB -e PUBLIC_MEDIA_TEST_ORIGIN=http://127.0.0.1:4410 \
  -e PUBLIC_ACCOUNTS_ENABLED=true -e PUBLIC_ALERTS_ENABLED=true -e PUBLIC_ACCOUNT_DATA_ENABLED=true -e PUBLIC_SUPABASE_URL=http://127.0.0.1:55321 \
  -e PUBLIC_SUPABASE_PUBLISHABLE_KEY=e2e -e PUBLIC_GOOGLE_CLIENT_ID=e2e.apps.googleusercontent.com \
  -e PUBLIC_AUTH_TURNSTILE_SITE_KEY=1x00000000000000000000BB \
  mcr.microsoft.com/playwright:v1.65.1-noble \
  bash -c 'npm i -g pnpm@12.23.0 && pnpm install --frozen-lockfile --store-dir /tmp/pnpm-store && pnpm build && node_modules/.bin/playwright test visual --update-snapshots=all'
```

`all` matters: the comparison allows 1 % of different pixels, so a small change in a tall page passes and, without it, the old image stays. It also rewrites images that did not really change (`advisor-long-step-320.png` differs by a few anti-aliased pixels from run to run): restore those with `git checkout`.

The API must listen where the container can reach it: start it with `--host 0.0.0.0`. The image server on 4410 runs inside the container, started by Playwright.

Then look at every changed image before committing it, and put the matching kit screen beside it in the PR. The image's version must match `@playwright/test` in `web/package.json`. When Dependabot updates one, update the other (also in `.github/workflows/web.yml`) and make the screenshots again.

## CI

`.github/workflows/web.yml` runs on pull requests that touch `web/`, the API, or the workflow. It migrates and seeds the fictitious catalog, starts the API, then runs:
- the install and `pnpm audit`;
- the tokens and API types, which must stay unchanged;
- the design rules, `astro check`, Vitest and the build;
- Playwright in the official image;
- Lighthouse CI.

The kit is checked out with `KIT_REPO_TOKEN` (see [deploy.md](deploy.md#the-sites-private-kit-spec-11a)). The build uses Cloudflare's invisible Turnstile test key; the e2e tests answer Turnstile's script with a fake (`tests/e2e/fixtures.ts`), except one that loads the real one.

`.github/workflows/deploy-web.yml` publishes the site: on `main` when `web/` changes, every day at 7:37 Bogotá, and by hand (`docs/deploy.md`).

## The kit

Icons come from the private repository `sobreplano-kit`, mounted as the submodule `web/kit` (`git submodule update --init web/kit`, which needs access to it). Without it, `src/lib/icons.ts` falls back to our own drawings in `src/assets/icons-fallback/`, and the site still builds. Never copy kit files into this repository (UI8 license).
