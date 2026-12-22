# Constructora Capital scraper

Reviewed on 2026-11-02 (SPEC 06, step 1) by downloading the listing and two project pages once with `HttpFetcher` (project user-agent, robots.txt, 2 s delay) into `data/raw/explore/` (git-ignored). Code: `src/sobreplano/infrastructure/scraping/constructora_capital.py` (`ConstructoraCapitalSite`, step 6).

## Site

- Listing: `https://www.constructoracapital.com/proyectos/1/medellin-y-alrededores`. All cards are in the server HTML (33 on 2026-11-02), with no pagination and no JavaScript needed, so the scraper uses `httpx`, not Playwright.
- Project page: `/proyecto/1/medellin-y-alrededores/{zone}/{id}/{slug}`, linked from the card with a relative `href` (no leading `/`). No redirect: the requested URL is the canonical URL (`<link rel="canonical">` matches it on Axis and Acento).
- The zone is not always the municipality: it is sometimes a neighborhood (`ciudad-del-rio`, `santa-ana`, `niquia`, `camino-verde`, `tierra-firme`, `loma-del-escobero`, …). See "Zones" below.
- The page has no `<header>`, `<nav>` or `<footer>` tags: page chrome lives in `div#header`, `div#footer`, `div#postfooter` and `div.contactos_barra`, so the generic `clean_text` lets the whole menu through. The Capital parser removes those blocks by id/class.

## robots.txt

`https://www.constructoracapital.com/robots.txt` is `User-agent: *` with no `Disallow`, plus a `Sitemap` line. Everything is allowed.

## Selectors

| What | Where |
| --- | --- |
| Card | `ul.grid_proyectos > li` (class `inventario_si` or `inventario_no`, the latter for sold-out projects) |
| Card link | `a[href]` matching `proyecto/1/medellin-y-alrededores/{zone}/{id}/{slug}` (relative) |
| Card type | `p.tipo` (`APARTAMENTOS`, `OFICINAS`) |
| Card zone label | `h2.subrayado strong` (`Envigado`, `Ciudad del Río`, `Rionegro - Los Colegios`, …) |
| Card price | `p.precio` (`Desde $710,200,000`, or `Éxito en Ventas. Totalmente vendido.`) |
| Canonical URL | `link[rel="canonical"]` |
| Coordinates | `a[href*="google.com.co/maps/place/"]`: `maps/place/{lat}+{lon}/@{lat},{lon},17z`, latitude first |
| Waze link | `waze.com/{lang}/live-map/directions/co/antioquia/{municipality}/{name or address}?to=place.{google_place_id}`: a place id, **no coordinates** |
| Project sections | `div#p_presentacion`, `#p_ciudadela`, `#p_plantas`, `#p_urbanismo`, `#p_avances`, `#p_especificaciones`, `#p_contacto`, `#p_otrosproyectos`, each with a `…_tit` title block |
| Unit type (floor plan) | inside `#p_plantas`: `p.destacado.torre` (name, "Planta Apartamento 60.01 m2 Área Total"), `p.precio` (`$ 710,200,000`) or `p.enDolares` ("Consultar precios y disponibilidad con Sala de Ventas"), `p.destacado` (`ÁREA TOTAL: 60.01 m2`), next `p` (`ÁREA PRIVADA: 54.06 m2`, sometimes with no unit: `ÁREA PRIVADA: 64.32`). Read by the LLM from the clean text, not by selector |
| Construction progress | `div#p_avances_tit` and `div#p_avances` ("ULTIMA PUBLICACIÓN Octubre 2026", a YouTube iframe): changes monthly, removed from the clean text |
| Other projects | `div#p_otrosproyectos_tit` and `div#p_otrosproyectos` ("TAMBIÉN PUEDEN INTERESARTE / OTROS PROYECTOS"): cards of **other** projects with their own zone and "Desde" price. **The cards change on every request**: two loads of Verde Olivo on 2026-11-02 showed Bambú (Itagüí) and Nature Aqua (Sabaneta), then Bosque Rosa (Rionegro), Urbanity Office and Nature Bio (Sabaneta). Axis had the block in the downloaded HTML, Acento did not |
| Base URL for media | `<base href="https://www.constructoracapital.com"/>`: every media path is relative (`web_datas/…`) |
| Cover | `meta[property="og:image"]`, relative (`web_datas/….webp`): the page's main image, the same file as `.p_der img` (the facade in most pages). It is **always the cover** since 2026-12-09 (SPEC 14, step 13; `MediaPolicy.cover_from_og`). Its URL is never a gallery URL, but in 5 of 21 current pages the same image was uploaded again to the gallery under another numeric prefix (San Agustín: `1657757599_e7.webp` and `1657757910_e7.webp`); `upload_prefix` (`^\d+_`) matches them, so the cover takes that copy's `mini_` and the copy leaves the gallery. The other 16 covers are the original, 73 to 206 KB (112 KB on average; one `HEAD` each, by hand, on 2026-12-09). Before, the cover was the first gallery image with a `mini_`, often an amenity (San Agustín's football pitch). The developer's own listing cards are no better: they show a pool on most projects |
| Gallery image | `#p_imagenes a[rel^="shadowbox[galeria"]`, `href` = the large image. Sub-galleries in page order (`ul.submenu_galeria`: "Imágenes Ambientadas" first, then "Apartamento Modelo …"); 8 to 128 links per page (median 54 on 2026-12-09), of which the first 15 are kept with the cover |
| Gallery small variant | the same link's `style="background-image:url(web_datas/…_mini_….webp)"`. **Read it from the style, never build it from the name**: the numeric prefix can differ (Bambú: `1784654517_0001-…` and `1784654518_mini_0001-…`) |
| Construction progress photos | `#p_avances a[rel="shadowbox[galeria_avances]"]`: not gallery images, not read |
| Unit type block | `#p_plantas .planta`, one per floor plan, in page order |
| Unit type area | inside the block, `.resumen p`: `ÁREA TOTAL: 67.36 m2` (`p.destacado`) and `ÁREA PRIVADA: 61.61 m2` (sometimes without `m2`). Every block on 2026-11-04 has the total area |
| Floor plan | inside the block, `a[rel^="shadowbox[planta"]` (`href` = the large plan, one per block on 2026-11-04) and its small variant `.mini img[src]` (`…_mini_….webp`) |
| Unit type tour | inside the block, `.planta_r360 a[href]` ("VER RECORRIDO 360"): Matterport, once `visualid-arq.com` (Trópico). 61 of 85 blocks have one |
| Project tours | `#p_recorridos_360 a[href]`. The list **repeats** every block's tour with the block's name as text (twice with other decimals: San Agustín 49.83 vs 49.78, Tayrona 54.58 vs 54.26), so a project tour is a link of this list that no block has: Nature Bio "Vista Aérea" (`www.constructoracapital.com/panoramas360/nature-bio/`), Bulevar Verde's two "Apartamento Modelo VIS", Villa Vento's one (its block has no tour link) |
| Videos | `iframe[src*="youtube.com/embed/"]` in `#p_videos` (project videos, 19 pages) and `#p_video_ultimo_avance` inside `#p_avances` (latest construction progress, 20 pages), in that page order |
| `<meta name="robots">` | none on any page |

## Media (SPEC 14, step 1, 2026-12-08)

The selectors above were fixed from the 27 project pages stored on 2026-11-04 and checked again on the 27 stored in S3 on 2026-12-08 (same selectors, same findings), without visiting the site.

| On 2026-12-08 | Count |
| --- | --- |
| Pages with gallery images | 27 of 27, all with a `mini_` for every image |
| Unit type blocks | 92 (85 on 2026-11-04), all with a floor plan, its `mini_` and the total area |
| Pages with two blocks of the same total area | 1 (Entrebosques, 54.19 m²): its plans are not assigned |
| Blocks with their own tour | 59 (61 on 2026-11-04) |
| Project tours (not repeated in a block) | 4, in Nature Bio, Bulevar Verde and Villa Vento |
| Pages with a YouTube video | 23 |
| Image hosts | `www.constructoracapital.com` only |
| Tour hosts | `my.matterport.com` (61), `visualid-arq.com` (1), `www.constructoracapital.com` (`/panoramas360/{slug}/`, 1) |

**Hotlink and sizes**, checked by hand once on 2026-12-08 with a browser user agent and `Referer: https://viviendasobreplano.com/proyectos/x/` (a `HEAD` and the first 64 bytes of each file, read in memory, nothing saved). Every image answered `200` (`206` for the range), `image/webp`, with no `Access-Control-Allow-Origin` nor `Cross-Origin-Resource-Policy`: hotlinking is allowed.

| Image | Large (`width`, KB) | `mini_` (`width`, KB) |
| --- | --- | --- |
| Artevera, gallery | 1000, 97.5 | 350, 20.7 |
| Axis, gallery | 1000, 76.2 | 350, 12.3 |
| Nature Bio, gallery | 1000, 62.0 | 350, 9.4 |
| Bambú, gallery | 1000, 105.1 | 350, 17.8 |
| Villa Vento, gallery | 1000, 134.2 | 350, 20.0 |
| Average, gallery | 1000, 95.0 | 350, 16.0 |
| Nature Bio, plan 67.36 m² | 1000, 46.2 | 172, 4.0 |
| Plan 70.52 m² | 1000, 35.6 | 228, 4.2 |
| Bambú, plan | 1000, 21.6 | 250, 3.0 |
| Plan apto 08 | 1000, 79.0 | 250, 8.7 |

- Every large image is 1000 px wide and every gallery `mini_` 350 px wide, though the page says neither: `MediaPolicy(image_width=1000, thumb_width=350)` (owner's decision, 2026-12-08), so the gallery gets a `srcset`. Both apply to gallery images only: floor plan `mini_` files are not a fixed width (172 to 250 px, they fit a box about 250 × 170), so a plan keeps `width` and `thumb_width` null.
- No `mini_` reaches `THUMB_MIN_WIDTH` (640), so the rule picks the `mini_` as the widest of the smaller variants. A card (352 px) shows a 350 px file, a little soft on a 2x screen.
- `THUMB_BUDGET_KB = 60` for both developers (owner's decision, 2026-12-08): the average gallery `mini_` here is 16.0 KB, the heaviest 20.7 KB.

## Catalog status (SPEC 16, step 1, 2026-12-21)

Read from the 28 project pages stored in S3 on 2026-12-21 and from `page_extractions`, without visiting the site.

| What | Where |
| --- | --- |
| Project "from" price | `#p_landing .resumen p.precio`: `Desde $619,800,000`. The dollar reference is a separate `p.enDolares` and is ignored. `Desde $0` (Bulevar Verde on 2026-12-08) means no price |
| Sold out | the same `p.precio`: `Éxito en Ventas. Totalmente vendido.` (Acento and Villa Vento) |
| Project type | `#p_landing .resumen .info h2`: `APARTAMENTOS` on every page |
| VIS | an extra label before the type in `#p_landing` ("VIS", "Aplica Subsidio VIS"), plus title and meta description. The price footnote ("precio en pesos en VIS") and the menu mention VIS on **every** page and are never read |
| VIS and VIP | Trópico only: "Apartamentos con VIS y VIP" in the title and the description |
| WhatsApp | `#p_landing a[href*="api.whatsapp.com/send"]`, in `phone=`: `576044487440` on every page. It is the company's line, not one per project |

**Why Velvet and Puerto Vallarta were retired: no error, a change of the page.** The runs of 2026-12-18 to 2026-12-21 succeeded and extracted both pages well. Velvet's clean text changed on 2026-12-18: its two priced plans (67.71 m² at $576,300,000 and 73.04 m² at $637,300,000) now say "Consultar precios y disponibilidad con Sala de Ventas", so every unit type came back without a price. Puerto Vallarta did the same that day; on 2026-12-16 it had already had no price for one day. With no price there is no observation, and after 3 days the SPEC 13 rule marked them `not_published`. Both pages kept the header's "Desde" all along.

**Trópico's gallery is short because the page has 8 images** (two tabs), all stored. No `media URL dropped` line for it.

The scraper stores the header's "Desde" once a day in `project_price_observations`, tied to no
unit type. A page with only that price counts as priced, so the run does not fail.

## What the pages contain (Axis and Acento, 2026-11-02)

- **Prices:** comma thousands separator (`$ 710,200,000`), each followed by a dollar reference (`(223,124 US)`). Footnotes about VIS prices in pesos, SMMLV and dollar prices repeat on every page.
- **Not only the cheapest unit has a price.** Acento: 1 of 5 floor plans has a price (78.46 m², $822,200,000), the rest say "Consultar precios…". Axis: 5 of 6 have a price ($710.2M to $1,079.7M); only 72.38 m² says "Consultar precios…".
- **Unit type names include the area** ("Planta Apartamento 60.01 m2 Área Total"). The seed names them "Tipo 04" etc. Axis matches the seed one to one by built area: 60.01 → Tipo 04, 60.67 → Tipo 02, 60.10 → Tipo 12, 85.86 → Tipo 06, 94.73 → Tipo 14. Acento 78.46 → Tipo 2.
- **Coordinates:** Axis and Acento share `6.171977710068938,-75.59416941716492` (Ciudad Peldar). They appear only inside the Google Maps `place` link (`/maps/place/{lat}+{lon}/@{lat},{lon},17z`); there is no loose `lat,lon` outside a link. The seed has `6.1735` / `6.172` (hand-entered).

## Known limitation: bathrooms only from the text (2026-11-13)

The extractor reads only the clean text, never the floor plan images. Capital lists rooms per plan
("Habitación principal con baño", "Baño social"), and the bathroom count is inferred from those
lines. A bathroom drawn on the plan but missing from the list is lost: Acento's 100.65 m² plan
shows 3 bathrooms (main, hall and one next to the laundry), while its text lists 2. The golden set
of SPEC 09 labels what the text says (2), because it measures the extractor on its input; the
catalog and the advisor carry the same undercount. Reading the plans is in `docs/backlog.md`.

## Zones (all 33 cards on 2026-11-02)

| Zone in URL | Cards | Municipality | Note |
| --- | --- | --- | --- |
| `envigado` | 4 | `ENVIGADO` | Axis, Murano, Acento, Artiko |
| `loma-del-escobero` | 1 | `ENVIGADO` | Artesia |
| `itagui` | 4 | `ITAGUI` | |
| `bello` | 4 | `BELLO` | |
| `santa-ana` | 2 | `BELLO` | |
| `bello-santa-ana` | 1 | `BELLO` | |
| `niquia` | 1 | `BELLO` | |
| `sabaneta` | 2 | `SABANETA` | |
| `la-estrella` | 1 | `LA_ESTRELLA` | |
| `ciudad-del-rio` | 2 | `MEDELLIN` | |
| `guayabal-las-villas` | 1 | `MEDELLIN` | sold out |
| `san-antonio-de-prado` | 1 | `MEDELLIN` | |
| `robledo-pajarito` | 1 | `MEDELLIN` | |
| `camino-verde` | 2 | `ENVIGADO` | Verde Olivo, Verde Silvestre. Checked on Verde Olivo (2026-11-02): Google Maps `6.154604,-75.578111`, Waze path `antioquia/envigado/…` ("Zona 6, Envigado"), text "En Envigado…", sales room Calle 39 D Sur # 25 - 36 |
| `tierra-firme` | 1 | — | Turquesa, sold out: discarded by slug (`SKIPPED_SLUGS`, owner's decision, 2026-11-02); the zone stays out of the table, so a new project there warns |
| `santa-fe` | 2 | — | Urbanity Office and Urbanity Renta Selecta: skipped by the slug words `office` and `renta`; a new housing project there warns |
| `rionegro-los-colegios` | 3 | — | Monte Rosa, Valle Rosa, Bosque Rosa: outside the Aburrá Valley, skipped |

## Filters

Before fetching a project page, from the card URL, and again on the canonical URL after fetching: skip zones starting with `rionegro`, slugs in `SKIPPED_SLUGS` (`turquesa`) and slugs with `office` or `renta`. Any other zone not in `CAPITAL_ZONES` skips the card with a warning in the log; add it to the table after checking the project's location (map, Waze path, sales room address). On 2026-11-02 this leaves 27 of the 33 cards.

Sold-out projects (`inventario_no`) are not filtered: they enter the catalog without prices.

## Slugs

Project slugs get the prefix `capital-` (`capital-verde-olivo`): slugs are unique across developers and Capital's are short. Only the slug changes; the name users see is the one the model extracts. The three seed projects keep their slugs (`axis-ciudad-peldar`, …) and are found by `source_url`.

## Clean text

Removed before the text is built: `#header`, `#footer`, `#postfooter`, `.contactos_barra` (page chrome, since the site has no `<header>`/`<nav>`/`<footer>` tags), `#p_avances_tit` and `#p_avances` (construction progress, changes monthly) and `#p_otrosproyectos_tit` and `#p_otrosproyectos` (other projects' cards, different on every request and with their own prices). Axis goes from about 12,600 to 9,700 characters. The dollar reference next to each price, `p.enDolares` with `(139,820 US)`, is removed too: it follows the exchange rate, so on 2026-11-04 it changed the clean text of all 27 pages and nothing was reused. The `p.enDolares` that says "Consultar precios y disponibilidad con Sala de Ventas" stays, because it tells the model the floor plan has no price.

## First local run (2026-11-02, local database)

```
uv run --env-file .env python -m sobreplano.interface.cli.scrape constructora-capital --limit 2 --dry-run
uv run --env-file .env python -m sobreplano.interface.cli.scrape constructora-capital
```

| | |
| --- | --- |
| Pages listed and fetched | 27 of 27, 0 out of scope, 0 failed |
| Projects | 24 added, plus the 3 seed projects (Axis, Murano, Acento) found by `source_url` |
| Unit types | 59 valid, 33 rejected (almost all "no price": "Consultar precios…" and sold-out projects), 51 added |
| Seed unit types matched by area | 8: Axis Tipo 02/04/06/12/14, Murano Apto 02/09, Acento Tipo 2 |
| Observations | 59 |
| Projects without location | 0 |
| Tokens (`openai:gpt-6-luna`) | 74,904 input, 5,257 output, about 0.010 USD (dry run of 2 pages: 0.0007 USD) |

Checks on the local database after the run: `slug like '%ciudad-peldar%'` gives 3 projects; `slug ilike '%rosa%' or '%urbanity%'` gives 0; every Axis seed unit type has 2 observations (manual on 2026-10-28, scraper on 2026-11-02, same price).

**Raw HTML is not stable, the clean text is.** Velvet and Villa Vento were downloaded twice (dry run and real run): the raw HTML hash differed both times, the clean text from `ConstructoraCapitalSite` was identical. With the generic `clean_text` alone (other projects' cards left in) the text differed too, which confirms that `#p_otrosproyectos` has to go.

**The model names the same floor plan differently across pages** ("Apartamento 60.01 m2" on Axis, "Planta Apartamento 67.41 m2 Área Total" on Murano). Within a project this is stable as long as the clean text does not change (the extraction is reused), and the seed rows were matched by area anyway.

The seed's hand-entered coordinates (6.1735, -75.5925 for Axis) differ from the page's (6.1719777, -75.5941694): logged as "location changed", not overwritten.

## Not done in step 1

- Murano's page was not downloaded (not needed for the selectors; its seed unit types are matched in step 5).
