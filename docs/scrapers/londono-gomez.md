# Londoño Gómez scraper

Reviewed on 2026-11-30, after the move to WordPress/Elementor (first reviewed on 2026-10-30, SPEC 04). Code: `src/sobreplano/infrastructure/scraping/londono_gomez.py` (`LondonoGomezSite`).

```
uv run --env-file .env python -m sobreplano.interface.cli.scrape londono-gomez
```

## Site (WordPress, since 2026-11-26)

Londoño Gómez replaced its Drupal site with WordPress and Elementor around 2026-11-26. From that day the scraper listed 0 pages and every run failed with "no page recorded a price"; the last observation before the fix is from 2026-11-25. A listing that answers 200 with no project links now fails the run with `listing has no project links; did the site change?`, so the next redesign shows up by name.

- Listing: `https://londonogomez.com/proyectos-vivienda/` (`/proyectos-vivienda` redirects to it). The cards are in the initial HTML, so the scraper still uses `httpx`, not Playwright.
- Pagination: 12 cards per page, `?e-page-50e6480=N`. On 2026-11-30, 40 cards in 4 pages. The scraper follows the `a.page-numbers.next` link until a page has none (`ScrapeDeveloper._listing_urls`, at most 10 pages, never the same page twice). Each page is one more request, with the fetcher's 2 s pause.
- A second loop grid (a carousel) repeats the first page's 12 projects on every page; the URLs are deduplicated, so it adds nothing.
- Each card links straight to the project page `https://londonogomez.com/proyecto-vivienda/{department}/{municipality}/{slug}/` (singular "proyecto", trailing slash), which is also its canonical URL. There are no `/node/{N}` redirects any more.

## robots.txt

`https://londonogomez.com/robots.txt` is Yoast's: `User-agent: *` with an empty `Disallow:`, so everything is allowed (checked on 2026-11-30). The fetcher still checks it against the requested URL and the final URL after redirects.

## Selectors

| What | Where |
| --- | --- |
| Project links | every `a[href]` whose path is `/proyecto-vivienda/antioquia/{municipality}/{slug}/` on `londonogomez.com` |
| Next listing page | `a.page-numbers.next` |
| Canonical URL | `link[rel="canonical"]` |
| Coordinates | `location_from_links` (`geo_links.py`) after removing `<header>` and `<footer>`: the project's Waze link `ul.waze.com/ul?…&ll={lat}%2C{lon}`, latitude first; else `MANUAL_LOCATIONS`; else no location |
| Removed before the clean text | `<header>`, `<footer>` (as for every site), `.elementor-widget-loop-grid` and the price list items labelled `USD` or `EURO` |
| Unit types | cards with "Apartamento tipo B", "Área total", "Desde"; read by the LLM from the clean text, not by selector |
| Cover candidate | `meta[property="og:image"]` (Yoast, absolute, with `og:image:width`): one of the gallery images on 17 of 23 pages. It is the cover only when the gallery has it with its Elementor crop; otherwise the first gallery image with one. On 2026-12-09 that shows the main image on 10 of 13 current projects; Mazzi, M Living and River Park keep a gallery image, since their main image is not in the gallery and would cost about 500 KB per card (River Park's is a pool). Unlike Capital, no `cover_from_og` (owner's decision, SPEC 14, step 13) |
| Gallery image | `.elementor-widget-image-carousel .swiper-slide:not(.swiper-slide-duplicate) a[href]`, `href` = the original upload `/wp-content/uploads/AAAA/MM/{name}.webp`. Usually two or three carousels in tabs ("Zonas comunes", "Apartamento modelo", …), in page order |
| Gallery small image | the slide's `img[src]`: an Elementor crop `/wp-content/uploads/elementor/thumbs/{name}-{hash}.webp`, 420 × 280. **No `srcset`** on any gallery image, and only 35 of 672 gallery images have a `-{W}x{H}` file of the same name anywhere on the page |
| Unit type block | the grandparent container of an `.elementor-widget-image` whose link goes to `/wp-content/uploads/` and whose text has "Área total:" (always two levels up, on all 143 blocks) |
| Unit type area | inside the block, the text right after "Área total:": `143.7 m²`, `51,70 m²` (comma decimals on some pages), `194` (no unit), `76,2 m² Interior` (Ezzenti). The area is in the block on every page; the file name is not needed. "Área privada" appears in 1 block |
| Floor plan | the block's `.elementor-widget-image a[href]` (the original) and its `img[srcset]` (WordPress sizes `-300x…`, `-768x…`, `-1024x…`, `-1536x…`, `-1920x…` with `w` descriptors), on all 143 blocks |
| Unit type tour | none: no block has a tour link |
| Project tours | `iframe[src]` in the "Video 360°" and "Experiencia 360°" tabs: `onelinkapps.com/LondonoGomez/{Name}` (16 pages), `visualid-arq.com/public/…` (Parc Avignon), `my.matterport.com/show/?m=…` (Madero de los Bosques), `360.tres31.com/share/collection/…` (Reserva de los Bosques) and `umbra3d.studio/masterplans/…` (Primavela). Selector: `.video-360 iframe[src]`; the other iframes on the page are Zoho forms |
| Videos | `img[src^="https://img.youtube.com/vi/"]` (`…/vi/{id}/maxresdefault.jpg`) in an `.elementor-widget-shortcode`, on 10 pages; no YouTube iframe or link in the server HTML. Ferrara and Florencia show the same video, as do Graz and Linz |
| `<meta name="robots">` | Yoast's `index, follow, max-image-preview:large, …` on every page, with no `noimageindex`: image URLs are kept |

Why the removals:

- The header menu and the footer link the company's offices on Google Maps (`@6.2085163,-75.5775259`, a sales room in Barranquilla). They come before the project's own map, so without removing them every project would get the office as its location. The project's Google links are short `maps.app.goo.gl` links with no coordinates; only Waze carries them.
- Two loop grids at the end of each page show other projects (with their prices) and blog posts. They would put another project's prices in this page's text.
- The `USD` and `EURO` references next to each price follow the exchange rate, so they change every business day and would make the clean-text hash never repeat (the same reason as Capital's dollar reference).

## Media (SPEC 14, step 1, 2026-12-08)

The selectors above were fixed from the 23 project pages stored in S3 on 2026-12-08 (`londono-gomez/2026-12-08/`), without visiting the pages. `<header>`, `<footer>` and the loop grids are removed first, as for the location: they carry logos and other projects' images.

| On 2026-12-08 | Count |
| --- | --- |
| Pages with gallery images | 23 of 23, 7 to 60 images each (672 in total) |
| Gallery images with a WordPress size variant (`srcset` or `-{W}x{H}`) | 35 of 672; every one has an Elementor crop |
| Unit type blocks | 143, all with a floor plan with `srcset` and the total area in the block |
| Pages with two blocks of the same total area | 8 (Graz, Cristtali, Ezzenti, Verdeventura, River Park, Parc Avignon, Reserva de los Bosques, Poblado Central): those plans are not assigned. Parc Avignon repeats every area across towers 2 and 3 |
| Blocks marked "Vendido" | 79 of 143, with no price: a plan is assigned only if a unit type with its area was stored while it still had one |
| Pages with a project tour | 17 |
| Pages with a YouTube video | 10 |
| Image hosts | `londonogomez.com` only |
| Tour hosts | `onelinkapps.com`, `visualid-arq.com`, `my.matterport.com`, `360.tres31.com`, `umbra3d.studio` |

**Hotlink and sizes**, checked by hand once on 2026-12-08 with a browser user agent and `Referer: https://viviendasobreplano.com/proyectos/x/` (a `HEAD` and the first 64 bytes of each file, read in memory, nothing saved). Every image answered `200` (`206` for the range), `image/webp`, with no `Access-Control-Allow-Origin` nor `Cross-Origin-Resource-Policy`: hotlinking is allowed. `robots.txt` still allows everything.

| Gallery image | Original (`width`, KB) | Elementor crop (`width`, KB) |
| --- | --- | --- |
| Avenida Central, facade | 4072, 337.6 | 420, 31.7 |
| Salón social (`-scaled`) | 2560, 499.1 | 420, 22.5 |
| `Foto-1` | 5981, 481.0 | 420, 19.0 |
| Vittrio, coffee | 1920, 521.5 | 420, 33.9 |
| Linz, padel court | 2519, 461.1 | 420, 34.6 |
| Average | 3410, 460.1 | 420, 28.3 |

The originals are 16 times heavier than the crops and up to 5981 px wide: a card that loads the original downloads about 460 KB for a 352 px box.

- **The gallery's small variant is the Elementor crop** (owner's decision, 2026-12-08): the slide's `img[src]` under `/wp-content/uploads/elementor/thumbs/`, a fixed 420 px wide, so `MediaPolicy(thumb_width=420)`. It is the developer's own file on its own host, like Capital's `mini_`, and the 35 WordPress sizes would cover 5 % of the gallery. A crop (3:2) fits the cards, which crop with `object-cover` anyway; the gallery dialog shows the original.
- The originals have no fixed width (1920 to 5981 px), so `MediaPolicy.image_width` stays null and the gallery has no `srcset`: the project page's collage loads the originals, about 460 KB each. Cards, the map, the advisor and the comparison use the crop.
- Floor plans use their own `srcset`: the smallest size of at least 640 px is the `-768x…` one.
- `THUMB_BUDGET_KB = 60` for both developers (owner's decision, 2026-12-08): the average crop is 28.3 KB, the heaviest 34.6 KB.

**Gallery on another host (2026-12-10).** On the 2026-12-10 run, Madero de los Bosques and Parc Avignon served their galleries from `live-lg-make-global.pantheonsite.io/wp-content/uploads/…`, the Pantheon environment their WordPress runs on, instead of `londonogomez.com` (107 and 184 such URLs in the HTML; none the day before). The host allowlist dropped them: 42 and 92 lines `media URL dropped … (not an image on an allowed host)` in the log. Both pages kept only the cover, which comes from the `og:image` on `londonogomez.com`; the other 21 pages were unaffected. The owner decided not to allow that host (2026-12-10): it is the hosting platform's domain, not the developer's, and allowing it would open the allowlist and the CSP's `img-src` to it. By 2026-12-15 the developer had fixed both pages, and they show 15 photos again. If a gallery drops to the cover alone, look for these log lines before touching the selectors.

## Catalog status (SPEC 16, step 1, 2026-12-21)

Read from the 23 project pages stored in S3 on 2026-12-21, the runs of 2026-12-14 to 2026-12-21 and Vivaltta's last page (2026-12-02), without visiting the site.

| What | Where |
| --- | --- |
| Sale status | the first `.estado-badge` after removing `<header>`, `<footer>` and the loop grids (whose cards carry other projects' badges): "Lanzamiento", "En venta", "Construcción y venta", "Completamente vendido" |
| Project type | the `.elementor-widget-heading` before the badge, in the same container: "Apartamentos", or "Suites" (M-Living) |
| Sold unit type | an `.elementor-heading-title` inside the block that says "Vendido" (or "Totalmente vendido", Primavela tipo F). Those blocks have no price |
| WhatsApp | `a[href*="api.whatsapp.com/send"]` after removing `<header>` and `<footer>`: one number per page, in `phone=`. The header and the footer link two company-wide numbers |
| VIS | title and meta description. Only Verdeventura declares it ("Venta de Apartamentos VIS Verdeventura") |
| Short map link | `a[href^="https://maps.app.goo.gl/"]` after removing `<header>` and `<footer>`: one per page |

**Sold out.** Eight pages say "Completamente vendido": Mokana, Florencia, Ferrara, Costa Azul, Cristtali, Vittrio, Hacienda Niquía and **Bosque Alto**. **Graz does not**: its badge is "Construcción y venta", but its 6 unit types are all marked "Vendido". No other page without the sold-out badge has every block sold, so the rule "every unit type block is sold" gives `sold_out` to Graz only. Reserva de los Bosques is **not** sold out: "Lanzamiento", 0 of 5 blocks sold (its last price is from 2026-12-03).

**Vivaltta** left the listing after 2026-12-02, so no run visits it any more. Its last page has no badge and no unit type block, and its title is "Vivaltta: oficinas y consultorios médicos en venta". The parser would call it `not_housing`, but it never sees the page: migration `0014` sets it once.

**Primavela's rooms are not an extraction error.** The stored extraction of 2026-12-21 has them (1, 2, 2, 3, 2 and 3 bedrooms). Its six unit types were created on 2026-10-31, when the page gave no rooms, and the scraper never filled in a field that was stored empty. Since SPEC 16 an empty bedroom or bathroom count is filled when the page publishes it; a stored one is never overwritten. "1 o 2 habitaciones" is 1, the minimum of the range, as everywhere else (owner's decision, 2026-12-21).

**Short galleries are the developer's.** Mazzi, Verdeventura and Reserva de los Bosques publish 7, 7 and 8 gallery images, and all of them are stored. No `media URL dropped` line for them in the 2026-12-21 run, and no `lh3.googleusercontent.com` URL on any of the three pages any more. Nothing to fix.

**Floor plans: the page has one in every block** (143 blocks on 2026-12-08, the same on 2026-12-21). They were lost in the match by area: 134 `no single unit type with areas` lines in one run. Three causes: two unit types with the same area (Parc Avignon, River Park, Ezzenti), an area that changed in the decimals (Linz 91.00 → 91.02, Poblado Central 96.31 → 96), and blocks of sold unit types that were never stored. Since SPEC 16 the block's name decides when the area does not.

**Short map links**, resolved by hand once on 2026-12-21 (one request each with the project user agent, the redirect read from `Location` and not followed; `maps.app.goo.gl/robots.txt` answers 400, so there are no rules):

| Project | Point (`!3d…!4d…`) |
| --- | --- |
| Mazzi | 6.1904539, -75.5801972 |
| Ventto del Río | 6.2198588, -75.5751532 |
| Vittrio | 6.1719627, -75.5941007 |
| Ezzenti | 6.2660625, -75.6096875 (it now publishes a map, so it needs no manual entry) |

The `@lat,lon` of those URLs is the **centre of the view**, about 285 m west of the place in Mazzi, Vittrio and Ezzenti. The place itself is `!3d{lat}!4d{lon}`, so that comes first (owner's decision, 2026-12-21).

How the scraper uses it (`londono_gomez.py`, `page_labels.py`):

- The badge gives `sale_status`; every block "Vendido" also means `sold_out` (Graz).
- `not_housing` needs a title or type that names offices, lots or another use. A page with no
  badge and no such title is `unknown` with a warning: a redesign must not empty the catalog.
- "Vendido" is moved after the block's title before the clean text, so the model reads it as
  part of its own block. A stored unit type gets `sold_on`; one never stored is not added.
- A floor plan goes to the unit type with its block's name and about its area, else its area.
- With no coordinates in the page, the first `maps.app.goo.gl` link costs one request, whose
  `Location` is read and not followed. Only `https://www.google.com/maps…` is accepted. A
  project that has a location never spends it. `data/locations.yaml` wins over the page.

## Filters

Before fetching a project page, from its URL: keep only `antioquia` with a municipality in `Municipality`, and skip slugs with "outlet" or "prueba". The cards' type ("Apartamentos", "Suites", "Lotes", "Mixto"…) is not used: Rionegro, El Retiro, La Ceja, Jericó and Barranquilla, where the lots and offices are, fall out by municipality.

After fetching, from the canonical URL: the same rules. The parser also accepts the Drupal canonical `/proyectos-vivienda/antioquia/{municipality}/{slug}` (plural), so `evals extraction build` can still re-parse the pages stored before the move. A page dropped here is not stored, not extracted and not recorded in `scraped_pages`; it only counts as "out of scope" in the summary.

## Renamed slugs and source_url (2026-11-30)

Projects are found by slug first and by `source_url` second. The new site renamed 8 slugs, and every `source_url` changed, so without help those projects would have been created again and their history split. `SLUG_ALIASES` maps the new slug to the stored one, so the history and the public `/proyectos/{slug}` URL stay the same:

| New slug on the site | Stored slug | History on 2026-11-30 |
| --- | --- | --- |
| `avenida-central` | `avenida-central-el-poblado` | 3 unit types, 81 observations |
| `bosque-alto` | `bosque-alto-apartamentos` | 3 unit types, 81 observations |
| `linz` | `linz-del-rio` | 1 unit type, 27 observations |
| `costa-azul` | `costa-azul-apartamentos` | none |
| `cristtali` | `cristtalli-apartamentos` | none |
| `ferrara` | `ferrara-del-rio` | none |
| `florencia` | `florencia-del-rio` | none |
| `graz` | `graz-del-rio` | none |

When a stored project's page has a new canonical URL, the run updates its `source_url` and logs `source_url of {slug} moved`. Locations are still never overwritten: a page whose point moved (Primavela's Waze point is about 5 m from the old Google one) only logs it.

Unit types: the site renamed them too ("TIPO B" is now "Apartamento tipo B", "Tipo 01 - TORRE 2" is now "Apartamentos TORRE 2: Tipo 1"). The match by area (`_unit_types`) kept some, as in Primavela, where the six areas match one to one, but not all. The first run split the history of 9 projects, repaired by hand the same day: see *Unit type repair (2026-11-30)*.

Catalog changes seen on 2026-11-30, against the 22 stored projects:

- 19 stored projects are still listed (11 with the same slug, 8 through `SLUG_ALIASES`).
- New in scope: Mazzi, Ventto del Río and River Park (their Drupal canonical did not match, see *Known gaps*), Vivaltta (a "Mixto" card in Envigado; before, its cards were "Oficinas" and "Hotel") and Vittrio.
- No longer listed: Réflex Living (Sabaneta, 54 observations), Acuarela del Parque and Art City (no observations). They stay in the catalog with their history.

## Unit type repair (2026-11-30): a one-off exception to principle 2

**What happened.** The first run on the WordPress site (Lambda, invoked by hand at 00:52 UTC on 2026-12-01, `observed_on` 2026-11-30) succeeded: 24 pages, 5 new projects, 62 observations. It also created 46 unit types, 31 of them in projects that already had others. The site renamed its unit types, and the match by area could not find them in two cases:

- the area changed in the decimals (Atlántica "TIPO S - TORRE 3" at 64.00 m² is now "Tipo 3B - Apartamento tipo S" at 63.99 m²);
- two stored unit types share the area (Ezzenti "Tipo A" and "Tipo B", both 81.85 m²; Parc Avignon's towers 2 and 3).

So the day's price went to a new row, the old row stopped getting prices, and from the next day the new row would have matched by name. It also matched one unit type wrongly: Parc Avignon's "TORRE 2: Tipo 2" (145 m²) took "Tipo 02 - TORRE 3", the only stored unit type with that area.

**Decision (owner, 2026-11-30).** Take the site's unit types of 2026-11-30 as the real ones, and rewrite the history once so they match. It is an exception to principle 2 of `docs/constitution.md` (price observations are append-only), accepted because no price had been published yet: the site is not live. It is not a precedent. After launch, a split history is fixed in code or left as it is.

**What was changed** (one transaction, committed at 01:13 UTC on 2026-12-01):

- **18 merges.** The old row's observations moved to the row created by the run, which keeps the site's current name, areas and rooms; the old row was deleted. Atlántica S, W, U, V, T and M; Avenida Central Tipo B (80.05 → "Tipo B · 80 m²"); Ezzenti A and B; Madero de los Bosques C-D → 3C, A-B → 3B, E-F → 3E; Parc Avignon "Tipo 01 - TORRE 2", "Tipo 01 - TORRE 3", "Tipo 03 - TORRE 3" and "Tipo 04 - TORRE 3" → "Apartamentos TORRE N: Tipo M"; Poblado Central "Tipo C2 (NORTE)_TORRE 2" → "Torre 2 - Tipo C2"; Reserva de los Bosques "Apto 181 M2 Tipo A" → "PLANTA TIPICA 3 AL 8".
- **1 split.** The run's price on Parc Avignon's "Tipo 02 - TORRE 3" moved to a new row "Apartamentos TORRE 2: Tipo 2"; the old row, with its history, is now "Apartamentos TORRE 3: Tipo 2" (no price on the site that day).
- **16 renames.** Rows that kept their history took the site's current name, so later runs match them by name instead of by area: Primavela (6), Ezzenti E, F and G, Atlántica L and R, M-Living "Suite de 90.80 m2" → "Tipo A norte", Verdeventura "Tipo A" → "Tipo A y B – 150 SMMLV (Piso 1)", Parc Avignon "Tipo 04 - TORRE 2", Poblado Central's two "Tipo C1".
- Untouched: unit types the site no longer lists (Atlántica K, Poblado Central A1 of tower 2, Parc Avignon "Tipo 03 - TORRE 3 CON ALCOBA DE SERVICIO", Reserva 181 B and the two 188) keep their history up to their last day; genuinely new unit types (Atlántica O, Ezzenti C and D, Madero 9F, Parc Avignon "TORRE 1: Tipo 2" and "TORRE 2: Tipo 3", and others) start on 2026-11-30.

Three pairs are a judgment, not an exact match: Madero E-F → 3E (same letter, 198 → 198.49 m², price −4 %); Parc Avignon "Tipo 03 - TORRE 3" → "TORRE 3: Tipo 3" (the site lists that name twice, 2,984,900,000 and 2,942,500,000, and the run keeps the lowest; the "con alcoba de servicio" row stops); Reserva "Apto 181 M2 Tipo A" → "PLANTA TIPICA 3 AL 8" (same area and price).

**How.** The pairs were chosen from the old and new raw HTML in S3 (2026-11-25 and 2026-11-30) and the run's extractions, by name, area and price. The script disabled the trigger `price_observations_no_update_delete` inside its transaction and enabled it again before commit. It checked that no unit type had two observations on the same day and that the totals add up: 1,296 observations before and after, 95 → 78 Londoño Gómez unit types. It ran first as a dry run (rollback), then with the owner's OK. Afterwards the trigger was checked enabled, and an `UPDATE` was still refused. A backup of the 53 unit types and 956 observations it touched was kept outside the repo, as it is scraped data.

**What would have prevented it**: see *Stabilize unit type names* in `docs/backlog.md`, risks (a) and (b), which this run made real.

## Drupal site (2026-10-30 to 2026-11-25)

Kept for the history of the sections below.

- Listing: `https://londonogomez.com/proyectos-vivienda`, all 62 cards in the initial HTML, no pagination. Cards (`.view-busqueda-proyectos .views-row`) linked to `/node/{N}`, which redirected (301) to `/proyectos-vivienda/antioquia/{municipality}/{slug}`.
- Cards were filtered by title ("outlet", "prueba"), type (`.views-field-field-tipo-de-proyecto`, only `Vivienda`) and municipality (`.views-field-nothing`).
- Coordinates came from the `google.com/maps/dir//{lat},{lon}` link, else the Waze link `to=ll.{lat}%2C{lon}`.
- robots.txt disallowed only Drupal paths (`/core/`, `/admin/`, `/user/…`…).

## First full run (2026-10-30)

| | |
| --- | --- |
| Cards after the card filters | 25 |
| Pages fetched and stored | 21 |
| Out of scope after fetching | 3 (MAZZI, Ventto del Río, River Park) |
| Failed | 1 (Ezzenti: no Google Maps directions link) |
| Projects | 21 in 5 municipalities (Medellín 13, Bello 5, Sabaneta, Envigado, La Estrella) |
| Unit types | 45 valid, 32 rejected (almost all "no price": "PLANTA TÍPICA" blocks and projects that publish no prices) |
| Observations | 44, in 12 projects |
| Tokens (`openai:gpt-6-luna`) | 31,687 input, 3,821 output, about 0.005 USD |

## Extraction reuse (SPEC 06)

An extraction is reused when the **clean text** sent to the model and the model are the same as a stored one: `page_extractions` is keyed by (`text_sha256`, `model`). The raw HTML hash (`content_sha256`) only names the raw file in S3 and on disk. Both hashes are stored per page in `scraped_pages`.

Until SPEC 06 the key was the raw HTML hash, which never repeats on this site (see below), so every run paid for every extraction. Old extractions keep the HTML hash in the renamed column and never match again: the first run after migration `0004` re-extracts every page once (about 0.005 USD); from then on, a page is extracted again only when its visible text changes.

Unit types the page lists twice with the same name, areas and price count once; same name with different areas are stored as two unit types with the area in the name (`Tipo A · 55.58 m²`); same name and areas with two prices keep the lowest (`dedupe_unit_types`). This fixed the `1 already recorded today` every run reported (Verdeventura listed "Tipo A" twice).

## What changes in the HTML from day to day (SPEC 06, step 1)

Drupal site. Primavela on 2026-10-30 and 2026-10-31: same size (145,075 bytes), 14 changed lines, all of them Drupal per-request tokens:

- `form_build_id` (and its `data-drupal-selector`) of the 3 forms on the page.
- `honeypot_time` of the same 3 forms.
- The `js-view-dom-id-…` class of the `view-oficinas` block.

All of them live inside `<form>` or in attributes, which `clean_text` already drops. Over the 21 pages stored on both days, the raw HTML hash differs every day and the `clean_text` hash is identical for all 21 (Graz del Río and M Living were stored twice on 2026-10-30, also with the same text). So the clean text is a stable reuse key and `clean_text` needs no change.

The same check on the HTML the Lambda stored in S3 on 2026-11-01 and 2026-11-02 gives the same result: 21 of 21 pages with identical clean text, the same 14 token lines changed in Primavela, and the same clean-text hashes as on 2026-10-30 and 2026-10-31, so the text was stable over four days.

Ezzenti (`/node/203631` → `/proyectos-vivienda/antioquia/medellin/ezzenti`, downloaded once on 2026-11-02): no Google Maps link, no Waze link, and its map script has empty coordinates (`parseFloat(parseFloat().toFixed(7))`). The page does say it is in Calasanz, Medellín. No point is inferred from that: since SPEC 06 the project is stored without coordinates (`location` NULL, a warning in the log) instead of failing, and the scraper stores the point the day the developer publishes its map. A point can also be added by hand to `MANUAL_LOCATIONS` (`src/sobreplano/infrastructure/scraping/manual_locations.py`).

## Known gaps

- **MAZZI, Ventto del Río and River Park** were out of scope on the Drupal site because their canonical URL did not match the expected pattern. On the WordPress site they match and are scraped (2026-11-30).
- **Ezzenti** publishes no map, so it is stored without coordinates (since SPEC 06; before, it failed every run).
- **9 projects have no price** on the site ("Desde" with no amount). They are created in the catalog but have no observations.
