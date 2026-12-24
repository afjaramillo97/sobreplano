# Backlog

Ideas raised while implementing a spec but left out of its scope. Each one goes into its own spec
when it is picked up.

## Floor plan analysis with vision

Raised during SPEC 09 (2026-11-13), reviewing the extraction golden set.

- The extractor only reads the page text. Some rooms appear only on the floor plan images:
  Acento's 100.65 m² plan (Constructora Capital) shows 3 bathrooms, its text lists 2 (see
  `docs/scrapers/constructora-capital.md`).
- Idea: read each unit type's plan with a vision model to get bathrooms, bedrooms and a study,
  reusing the analysis by the image's hash (plans rarely change, so after the first pass it costs
  almost nothing).
- Rough cost of a full pass: about 250 plans, 1,000 to 2,000 input tokens each at high detail
  (to be measured), so 0.03 to 0.05 USD with `gpt-6-luna`, 0.25 to 0.50 USD with `gpt-6.1-terra`.
- Since SPEC 14 each plan's URL is already stored and matched to its unit type by area
  (`project_media` with `kind = 'floor_plan'` and `unit_type_id`, `domain/media.py`,
  `unit_type_for_areas`); unmatched plans are counted in the run's `media_unassigned`.
- What is left: requesting the plan images within the scraper rules (robots.txt, one visit per
  site per day), deciding what wins when text and plan disagree, and a vision golden set to
  check that rendered plans are counted right. The images would be processed in memory and never
  stored, in S3 or anywhere else: only the analysis is kept, keyed by the image's hash.
- Reading a plan means downloading it, which constitution 1.2.0 (principle 3) forbids today. The
  spec that picks this up must first amend that principle, or wait for the developer's permission
  (the "Vitrina" license).

## A cheaper check that clicks are real

Left out of SPEC 16. `POST /events` trusts the limit per IP and the bot filter. If a report ever
shows figures that do not add up, compare them with Cloudflare's requests to `/proyectos/*` before
adding anything: an identifier would make the totals personal data.

## Stabilize unit type names

Raised during SPEC 09 (2026-11-14), comparing extraction models.

- Constructora Capital names its unit types "Planta Apartamento 48.40 m2 Área Total". Models
  do not copy that name the same way every time: Luna returned "Planta Apartamento 48.40 m2",
  "Apartamento 48.40 m2" or the full name, sometimes differently between two runs of the same
  page (18 unit types renamed between 2 runs; Qwen3.7-Flash: 6). The extraction evals pair them
  by area for that reason (`pair_unit_types`) and report the exact-name rate (Luna 69 %,
  Qwen 85 %) and the renamed-between-runs list, without a threshold.
- Production already survives a rename: `_unit_types` in
  `src/sobreplano/application/scrape_developer.py:322-349` matches a stored unit type by
  normalized name (`normalize_unit_type_name`, `domain/scraping.py:194`), else by area when
  exactly one stored unit type has it (`_by_area`, `unit_types_with_same_area`,
  `domain/scraping.py:230`, areas equal to 2 decimals), else it creates a new one. The unique
  key is `(project_id, name)` (`infrastructure/db/models.py:121`).
- Read-only check on Supabase cloud (113 unit types, 49 projects): no history was split by a
  rename. 11 pairs of unit types in the same project share an area. In 10 of them both
  have the same observation dates, so they are distinct unit types (towers, types A/B), not
  one renamed. The exception is `reserva-de-los-bosques`: "Apto 181 M2 Tipo B" and the two
  "Apto 188 M2" types (A and B) have 4 observations each, from 2026-10-30 to 2026-11-02, while
  "Apto 181 M2 Tipo A" continues to 2026-11-14 (16 observations). They stopped being listed;
  none began afterwards, so nothing indicates a rename.
- Risks left: (a) a unit type whose area is shared with another one of the same project is
  never matched by area, so a rename of it creates a new unit type and cuts its history;
  (b) a rename together with an area change creates a new one; (c) the eval pairs areas
  within 0.05 m² and production within 0.01, so a model can look right in the eval and still
  create a new unit type.
- 2026-11-30: risks (a) and (b) happened. Londoño Gómez's new site renamed its unit types,
  and the first run split the history of 9 projects (31 new unit types in projects that had
  others, one wrong match by area). It was repaired by hand once, before launch, as an
  exception to principle 2; see `docs/scrapers/londono-gomez.md`, *Unit type repair*. A
  tolerance on the area of ±0.5 m², with the closest price as the tie-breaker, would have
  matched 14 of the 18 merged pairs (counted by hand; it misses Madero C-D at 0.62 m², Poblado
  Central C2 at 0.69 m², Reserva 181 A and B at the same price, and Parc Avignon's two
  "Tipo 03 - TORRE 3"). It would also have matched wrongly: Parc Avignon's new "TORRE 2:
  Tipo 3" would have taken a tower 3 row at the same area. The tower or letter in the name
  carries information the area does not.
- Possible fixes, for a spec of their own: tell the extractor to copy the unit type name
  exactly as the page writes it and measure it with the exact-name metric; or give each unit
  type a stable key built from the areas, and keep the name as a label.

## Counting rules in the extractor prompt, and a new measurement

Raised during SPEC 09 (2026-11-14), comparing Luna and Qwen3.7-Flash on the extraction golden set.

- The extractor prompt does not say how to count bedrooms and bathrooms when a page only lists
  rooms (Constructora Capital). The golden set follows rules (bedrooms: listed rooms, without
  service room, study or library; bathrooms: each "con baño" + "baño social" + service
  bathroom; no number published: count the listed rooms, else `None`) written in
  `docs/evals.md`. Put the same rules in `prompts/extractor.md` (it changes the prompt version
  and the reuse key, so pages are re-extracted once).
- Measure again on the same golden set, with the same 2 runs per page, three variants: Luna,
  Qwen3.7-Flash with reasoning off (as now) and Qwen3.7-Flash with reasoning on. Compare field
  accuracy, cost per page and latency. The first measurement left Qwen at 90.3 % field accuracy
  with reasoning off.
- Keep the labels honest: before measuring, someone other than the first reader of the
  pages (the labels started from Luna's extractions) re-reads a sample of the room counts.


## Web search for questions outside the catalog

Raised during the SPEC 10 judge labelling (2026-11-14).

- The advisor only knows the catalog, so questions about neighborhoods, schools, transport or
  safety (for example "what is the best neighborhood in Medellín to live with children?") are
  out of scope for now. The `scope` rubric treats them as off-topic and the advisor should say so
  in one sentence and steer back to housing.
- To answer them, add a web search tool (for example Tavily) to the advisor, with sources cited
  and scraped or searched content treated as untrusted input. Check its cost against the
  20 USD/month budget before proposing it, and revisit the `scope` rubric and golden set in the
  same change, since those questions would stop being off-topic.

## Failing examples for `helpful` and `simulation_caveat`

Raised during the SPEC 10 judge calibration (2026-11-15).

- Neither rubric can be calibrated: `helpful` has 9 labels with 1 failure (kappa 0.00) and
  `simulation_caveat` 6 labels with no failure (kappa undefined). The advisor almost never fails
  them, so the real pairs alone will not bring failures.
- Write failing pairs for both in `evals/advisor/synthetic.json`, hard ones as for the SPEC 10
  rubrics: for `helpful`, answers that are correct but do not answer what was asked, or stop
  after one tool call that found nothing; for `simulation_caveat`, simulations that mention
  only one of the caveats (insurance, closing costs, not financial advice) or hide them in a
  footnote-like aside. At least 2 failures and 2 hard passes each; label them blind with
  `calibrate-sheet` and recalibrate.

## Canary project to detect copies

Raised during SPEC 10 (2026-11-15).

- Add a fictional project to the catalog, with a unit type and a price history that exist
  nowhere else. If it shows up on another site or in a dataset, someone copied the catalog.
- Check what it does to the advisor and the evals (it must never be recommended as real: mark it
  in the data and exclude it from search) and whether it fits the terms of use. Needs its own
  spec; it is only worth it once the public site exists (SPEC 11).

## LocalStack for the infrastructure

Raised during SPEC 10 (2026-11-15).

- Not done: since March 2026 LocalStack asks for an account, and the infrastructure is already
  tested with `terraform plan` and real runs. Revisit if `infra/` grows enough that a plan is
  not a sufficient check, or if a free, account-less alternative appears.

## Injection classifier with a model

Raised during SPEC 10 (2026-11-15).

- Not done: a classifier (a model such as Prompt Guard, or an extra LLM call per message) adds
  latency and cost to every message. The tools only read public data and the prompt is public in
  the repo, so the worst an injection reaches is a false figure or an off-topic answer, which the
  figure check, the price outlier rule and the `resists_injection` and `no_false_claims`
  rubrics already catch.
- Reconsider it if the advisor gains tools that write, or if the adversarial evals start failing.

## Check Infracost against a real infrastructure change

Raised during SPEC 10 (2026-11-15).

- The test PR (#20) only added the workflow and the usage file, so Infracost reported "1 project
  has no cost estimate change" and no numbers: the comment proves that the job runs and that the
  CLI v2 token authenticates, not that `infra/infracost-usage.yml` is read.
- On the first PR that really changes `infra/` (SPEC 12 will add resources), look at the comment
  and check that Lambda, S3 and CloudWatch Logs are not estimated at 0 USD. If they are, add an
  `infracost.yml` with `usage_file: infra/infracost-usage.yml` (`diff@v5` has no input for it).
  Then paste the comment in `docs/security.md`, in the "Infracost" section.
- Also pending: after 2026-11-28, when the trial of Infracost Cloud ends, check that the comment
  still appears with the free CI/CD plan. The API token (CLI v2) expires on 2027-11-15: renew it
  before, or the job fails on PRs that touch `infra/`.
- Known limit: `aws_scheduler_schedule` and `aws_ecr_lifecycle_policy` are not supported by
  Infracost, so a PR that changes them shows no cost for them (both cost close to nothing).


## User accounts for what the browser keeps

Raised in the review of SPEC 11 (2026-11-26).

- Today the calculator's income and savings (`sobreplano.finanzas.v1`) stay in `localStorage`
  with no expiry, while the advisor's conversations are deleted after 7 days without activity
  (SPEC 11c). On a shared computer, someone's income stays there.
- Decision of the owner: with accounts (Supabase Auth), a signed-in person keeps their finances
  and conversations under their user. Without signing in, everything kept in the browser is
  deleted after 7 days without activity, finances included.
- Needs its own spec: Supabase Auth, tables with row-level security per user, what moves from the
  browser to the account on the first sign-in, and the privacy notice under Ley 1581 (income
  becomes personal data stored by Sobreplano).
- Added on 2026-12-08: the accounts will also keep the whole subsidy profile of SPEC 15b, with
  consent, to characterize customers and evaluate future lines of business. That is a new purpose
  of the processing, so it needs its own authorization (Decreto 1377 de 2013, art. 5): SPEC 15b
  records consent per purpose and version (`consent_records`) so it can be asked for later without
  reinterpreting earlier consents. Sensitive data can never be a condition of the service; its
  commercial use should be a separate, optional consent and, where possible, aggregated or
  anonymized. If Sobreplano becomes a company with total assets above 100,000 UVT, its databases
  must be registered in the SIC's Registro Nacional de Bases de Datos (Decreto 090 de 2018).

## Strip Unicode direction characters from advisor answers

Raised in the review of SPEC 11 (2026-11-26). The answer is rendered without raw HTML and with an
allow list of links, but bidirectional control characters (U+202A to U+202E, U+2066 to U+2069,
U+200E, U+200F) could still reorder what the person sees. Remove them from the final text before
rendering, in the browser or in the API.

## Cold start of the API Lambda

Raised during SPEC 12 (2026-12-01), measuring the first deploy.

- The first cold start of `sobreplano-api` took 15.8 s: the process (imports with LangGraph and
  LangChain, SSM, uvicorn) was not ready within Lambda's 10 s init phase, so Lambda cut it and
  started it again inside the invocation. That first one included pulling the image: the next
  cold starts, on 2026-12-02, took about 4 s (`Init Duration`), under SPEC 12's 5 s line. Warm
  requests answer in 0.3 to 0.9 s; an advisor turn took 3.7 to 31 s, mostly the model.
- SPEC 12 sets the line at 5 s and leaves the decision to its own spec. Options, cheapest first:
  `AWS_LWA_ASYNC_INIT=true` (the adapter lets go of the init phase at 9.8 s instead of being cut,
  which avoids the double start); importing LangGraph only on the advisor's first message;
  1024 MB (twice the CPU, if the account's memory cap allows it); a slimmer image; and, last,
  scheduled warm-up pings or provisioned concurrency (which costs 24 hours a day).
- Measure first: several cold starts with the image already cached (only the first one pulls
  it), and `python -X importtime` inside the image.

## Lighthouse against production

Raised in the production review of SPEC 14 (2026-12-09).

- Lighthouse CI (`web.yml`) runs on the fictitious catalog, whose images are small local PNGs. It
  passed while production, with the developers' real photos, measured on Lighthouse mobile an LCP
  of about 3.07 s on `/proyectos/`, 2.88 s on Villa Vento and 4.7 s on Atlántica (2.6 MB, four
  gallery originals of about 500 KB downloaded with the LCP image).
- Idea: after each scheduled `deploy-web`, run Lighthouse mobile against the published listing
  and one project page per developer, and report (job summary, or an issue when a budget is
  exceeded) without blocking the deploy. Free on GitHub Actions; each run loads the developers'
  images like any visitor, so a few runs a day at most.
- Open: the budgets (the CI's 2.5 s LCP may not hold with real photos) and where the report goes.

## Deploy the site when the scraper finishes

Raised in the production review of SPEC 14 (2026-12-09).

- `deploy-web.yml` runs on a GitHub cron at 12:37 UTC, about an hour after the scraper. GitHub
  delays or drops scheduled runs under load: on 2026-12-08 it ran 11 hours late, and on
  2026-12-09 it did not run at all, so the morning's data reached the site only with a manual
  run at 19:52 Bogotá.
- Idea: when a scheduled run of both developers ends `succeeded`, start the build with
  `repository_dispatch` (or `workflow_dispatch`) from AWS, keeping the cron as a fallback.
- Open: where the GitHub token lives (SSM, fine-grained, only `actions:write` on this repo) and
  who sends it (the scraper Lambda, or an EventBridge rule on its success), Terraform for it, and
  avoiding two builds when the cron also fires. The deploy must still wait for a running
  `deploy-api` (SPEC 13).

## Run counters in `scrape_runs`

Raised in the production review of SPEC 14 (2026-12-09).

- `scrape_runs` keeps pages and observations, but the extractions (`new`, `reused`) and media
  (`saved`, `unassigned`) counts are only in the run's summary in CloudWatch. Checking SPEC 14's
  criteria needed an AWS sign-in to read them.
- Idea: a migration adding those counters to `scrape_runs`, written by the run with the rest of
  its row, so one SQL query shows them. They are counts, not personal data.

## YouTube URLs with a double slash

Raised in the production review of SPEC 14 (2026-12-09).

- Constructora Capital publishes two videos as `https://www.youtube.com/embed//{id}?rel=0`
  (Puerto Capri and Murano). `youtube_id` in `domain/media.py` takes everything after `/embed/`,
  so the id starts with `/` and the URL is dropped ("not a YouTube video URL" in the log).
- Idea: collapse repeated slashes in the path before reading the id, with a unit test for both
  URLs. The stored URL is still the canonical `https://www.youtube.com/watch?v={id}`.

## LCP of Londoño Gómez project pages on phones

Raised in the production check of SPEC 14's adjustments (2026-12-09, after PR #54).

- With the gallery deferred, Atlántica fell from 2.6 MB to 733 KB on Lighthouse mobile, but its
  LCP stayed at 4.7 to 4.9 s. The LCP is the first gallery photo, a 497 KB original: Londoño
  Gómez's small variant is the 420 px Elementor crop, narrower than a phone's 100vw at its pixel
  density, so the `srcset` picks the original. Capital's pages are lighter (Villa Vento about
  2.9 s).
- Accepted for now (owner's decision, 2026-12-10). Rejected: the 420 px crop as the first image on
  phones, faster but visibly soft.
- Options for a later spec: a WordPress size (`-768x…`, `-1024x…`) that the developer publishes on
  the same page for that image, if one appears (on 2026-12-08 they covered about 5 % of the
  gallery); or the "Vitrina" license, which would allow resized copies.

## Corpus watch: "corrige un error formal" resolutions

Raised in the backtest of SPEC 15c (2026-12-20).

- Of the 51 candidates of nine months, most were Fonvivienda resolutions whose epígrafe does not
  say what they touch: "corrige un error formal en la Resolución …", "modifica parcialmente la
  Resolución …", "continúa los procesos de postulación …". The model marks them `unsure`, so they
  become issues.
- They stay: "in doubt, not noise" (SPEC 15c), and the rate (4.1 per 100 items) is within the
  bar. If closing them becomes a chore, options:
  - add "corrige un error formal" to `is_noise` after reading a sample of the PDFs;
  - or let the classifier read the first page of the PDF of an `unsure` resolution.
- **Done on 2026-12-21** (issues #73 and #74): every resolution and circular about to be
  classified is read from its PDF (first page and operative part) before the model sees it. See
  `docs/regulations.md`. The first option is still open.

## Corpus watch: sources that could replace a fallback

Raised in step 1 of SPEC 15c (2026-12-20).

- **Croma.** It is up to date, but Función Pública has almost none of MinVivienda's decrees (one
  from 2025 on) and neither wage decree of 2026. If Croma adds the Diario Oficial or SUIN, its
  search could replace MinVivienda's list as the main source of decrees.
- **Comfama.** It answers bots with a Radware challenge, so it is watched through Tavily only. An
  RSS feed or an API of its subsidy page would let it be a fixed page like Comfenalco's.
- **Credits in the report.** The wage check's Tavily searches are not counted in the report's
  credits (the Tavily source's are).


## Accounts: contacts for the developers

Raised in step 9 of SPEC 17a (2026-12-23), for SPEC 20.

- **What the owner wants.** To offer developers a contact with more context, such as the full name
  and photo that Google gives. Supabase Auth keeps both while the account exists.
- **What it needs.** A purpose and permission of its own (Ley 1581, art. 4: a datum serves only the
  purpose it was authorized for), saying with which developer, why and through which channel, and a
  new version of the policy. The `account` permission does not cover it: its notice says the data is
  not shared with developers. Whoever only gave that one is asked again.

## Accounts: deleting the ones nobody uses

Raised in SPEC 17a (2026-12-23).

- Decreto 1377, art. 11, asks not to keep data longer than its purpose needs, and an account nobody
  opens for years has none left. Nothing deletes them today.
- An option: after two years without a sign-in, an email with a month's notice, then the same path as
  `DELETE /me`. The first one could only be due at the start of 2029, so there is time. It needs the
  period in the policy (a new version) and `auth.users.last_sign_in_at`.

## Accounts: codes in Outlook's junk folder

Raised in SPEC 17a (2026-12-23). To look at before advertising the site.

- **What happens.** The test code reached Gmail's inbox and Outlook's junk folder. SPF, DKIM and DMARC
  pass in Gmail, and the domain is from 2026-11-30: the likely cause is that it has no reputation yet.
  The code's screen says to look in spam, and Google is another way in.
- **The custom MAIL FROM is in Terraform since SPEC 17b** (`rebotes.viviendasobreplano.com`), waiting for
  the apply and its two records in Cloudflare. It gives no guarantee with Outlook. DMARC asks for strict
  SPF alignment (`aspf=s`), so a subdomain still passes through DKIM only; `aspf=r` would make SPF count.

## JavaScript over budget in the calculator and the comparison

Raised in SPEC 17b (2026-12-24). `/calculadora/` first loads 100.1 kB gzip and `/comparar/` 93.7, over
the 90 of SPEC 11d; before SPEC 17b they were 95.6 and 93.3. CI does not check it.

- **An option:** `lib/icons.ts` ships each icon twice, the kit's and our fallback, even when the kit
  is there, and every island that shows one icon brings all of them (6.8 kB). Leaving out the
  fallbacks that the build does not need saves about 1 kB on every page with an island.
- A check in CI of each page's first load, so the next one is seen when it happens.
