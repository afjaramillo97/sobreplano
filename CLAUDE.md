# CLAUDE.md

Sobreplano is a portfolio project (AI Engineer): a search engine for new off-plan housing in the Aburrá Valley, Colombia, with a daily price history and an AI advisor. What sets it apart from the portals: how much each project has risen since its first observed price.

**Status:** SPECs 01–11e are in `main`; SPEC 12 put Sobreplano live at https://viviendasobreplano.com: two developers scraped daily in AWS, the read API and the advisor (LangGraph) on Lambda behind a Cloudflare Worker, and the site in `web/` (search with map, project pages, `/asesor/`, calculator, comparison) rebuilt every morning. SPEC 13 stops showing as current a price the developer no longer publishes: the API gives each project and unit type a `status`, and a retired project keeps its page with its history. SPEC 14 shows the developers' images, tours and videos, loaded by the browser from each developer's site: only their URLs are stored (`project_media`), never the files, and `/constructoras/` says how to ask for a takedown. SPEC 15a lets the advisor answer about VIS caps, subsidies and housing rules only from a dated corpus of official texts and our own fichas (`corpus/`), with hybrid search in Postgres and citations checked in code. SPEC 15b publishes the data protection policy (`/privacidad/`, texts in `legal/`), records each permission with the hash of the notice shown (`consent_events`, append-only), and lets the advisor use a subsidy profile kept in the browser, checked on the server before each turn. SPEC 15c watches the corpus sources from GitHub Actions (weekly, and daily in the minimum wage window), opens an issue per relevant change and a PR for the year's minimum wage, ingests a corpus change merged to `main` in the maintenance Lambda after an approval, and lists what the advisor uses at `/normas/`. SPEC 16 follows the developer's own sale status (a sold or withdrawn project leaves the listing and keeps its page), stores the project's own "desde" apart from its unit types' prices, counts views and clicks as daily totals with no data about who made them (`POST /events`), and emails the owner a weekly catalog health report and a monthly report per developer. SPEC 17a adds accounts without a password (a code by email or Google, on Supabase Auth), `/me` and `/cuenta/`, and gives the advisor 10 questions a day without an account and 30 with one; switched on on 2026-12-23 (`docs/accounts.md`). SPEC 17b (not live yet) lets an account follow projects and save searches, finds what changed in the catalog every day, and emails it weekly or daily, with news written by a person: in shadow and behind `PUBLIC_ALERTS_ENABLED` until two weeks without a false alert (`docs/alerts.md`). Its part B lets the account keep the simulation, the subsidy profile and answers of the advisor, each with a tap and its own permission, behind `PUBLIC_ACCOUNT_DATA_ENABLED` until policy v5 rules on 2027-01-22 (`docs/deploy.md`). The spec list is the history: `specs/`.

**Budget:** about 20 USD a month in total. Check the cost before proposing any service.

## Stack

- **Scraper:** Python and httpx, one `DeveloperSite` per developer. EventBridge Scheduler → Lambda (container image) → Supabase; raw HTML in S3. An LLM (`openai:gpt-6-luna`) extracts into Pydantic models, reused by clean-text hash.
- **Data:** Supabase Postgres with PostGIS and pgvector; Alembic owns the schema.
- **API:** FastAPI and synchronous SQLAlchemy, with per-IP rate limits. In Lambda (Lambda Web Adapter, function URL with response streaming), reached only through the Worker with an origin secret.
- **Advisor:** hand-built LangGraph graph with 10 tools (projects, finance, regulations, caja subsidy brackets), memory in Postgres, streamed steps over SSE; the subsidy profile goes per turn, never into the thread.
- **Regulations RAG:** reviewed transcriptions and fichas in `corpus/`, ingested after the merge by `regulations-ingest.yml` with an approval (`ingest_regulations`, dry run by default); pgvector and Spanish full text with RRF, validity per passage version.
- **Corpus watch:** `watch_regulations` in GitHub Actions; no database or AWS.
  - Sources: Croma, MinVivienda's lists, fixed pages and Tavily.
  - A deterministic noise filter, then `gpt-6-luna`.
  - Issues and the wage PR with the bot's fine-grained token; state on the `regulation-watch` branch.
- **Reports:** weekly catalog health and monthly developer reports by SES, from the maintenance Lambda (`docs/deploy.md`).
- **Quality:** golden sets and a calibrated LLM judge, deterministic guardrails, Langfuse.
- **Alerts:** `detect_changes` and `send_alerts` in the maintenance Lambda, SES with its own sender and configuration set (`infra/ses_alerts.tf`); `ALERTS_MODE` is `shadow` or `live`.
- **Accounts:** Supabase Auth only to sign in (browser, `@supabase/auth-js`); the rest through FastAPI with the token checked against its JWKS. Two switches: `ACCOUNTS_ENABLED` (API) and `PUBLIC_ACCOUNTS_ENABLED` (site build).
- **Site:** Astro 7 static with React islands, Tailwind v4, shadcn/ui on the Estatery UI kit, pnpm and Node 24. Served by a Cloudflare Worker (`web/worker/`, wrangler) that bridges `/api/*` to the API and checks Turnstile.
- **Infra:** Terraform in `infra/` (applied by hand), GitHub Actions with OIDC, Infracost. Cloudflare zone settings by hand, written in `docs/deploy.md`.

## Layout

```
src/sobreplano/   domain/ → application/ + infrastructure/ → interface/ (api/, cli/, Lambda handlers, run_api); evals/ on top
tests/            unit/, integration/ (need Postgres), llm/ (paid, opt-in)
migrations/       Alembic        seeds/  seed catalog      evals/  golden sets and verdicts
corpus/           regulations: manifest, reviewed transcriptions and fichas
news/             emails about subsidies and the wage, written by a person (docs/alerts.md)
legal/            data protection policy and consent notices, versioned; a published file never changes
web/              the site and its Worker (web/worker/); rules in web/DESIGN.md; kit icons in the private submodule web/kit
infra/            Terraform      scripts/  aws-sso.sh and helpers      specs/  one spec per step
```

Layers only depend downwards, enforced by import-linter (`docs/constitution.md`, principle 1). `domain` and `application` never import `sqlalchemy`, `fastapi`, `openai`, `httpx` or LangChain. LangGraph and LangChain stay in `infrastructure/advisor/` and in the `advisor` dependency group, which the scraper image excludes.

## Commands

```
uv sync                          # CI: uv sync --locked
uv run ruff check                # lint (rules include S and ASYNC)
uv run ruff format --check
uv run pyright                   # strict
uv run lint-imports              # layer contracts
uv run pytest -m "not integration"            # no database
uv run --env-file .env pytest                 # all, after supabase db start (port 54322)
uv run --env-file .env alembic upgrade head   # also: alembic check
uv run --env-file .env uvicorn sobreplano.interface.api.main:app --reload
pnpm --dir web check && pnpm --dir web test && pnpm --dir web rules
```

Tools: uv, Docker, the Supabase CLI, Node 24 with pnpm (corepack), and `jq` for the Claude Code hook `.claude/hooks/ruff-edited.sh` (runs ruff on edited `.py` and `.md` files).

More commands, by topic: scraper runs in `docs/scrapers/`, the corpus and its watch in `docs/regulations.md`, advisor in `docs/advisor.md`, evals and judge calibration in `docs/evals.md`, rate-limit upkeep in `docs/security.md`, site build, Playwright and screenshots in `docs/frontend.md`, Terraform and production in `docs/deploy.md`.

## Conventions

- Type hints everywhere; Pydantic at the edges (scraper output, API I/O, tool I/O).
- Every module has a one-line docstring. Public classes and functions say what they do, validate and raise. Inline comments explain why, never what. Comments short and plain, in English.
- Code, commits, docs, README and this file in English. Specs (`specs/`) and `docs/constitution.md` in Spanish.
- Conventional Commits (`feat:`, `fix:`, `docs:`, `chore:`, `refactor:`, `test:`, `ci:`), small and in English.
- After an API change: `uv run python -m sobreplano.interface.cli.export_openapi && pnpm --dir web api:types`. After a change to `finance.py`: `finance_vectors`, then port it to `web/src/lib/finance.ts`.
- Changing a prompt in `src/sobreplano/infrastructure/llm/prompts/` changes its version: update `tests/unit/infrastructure/test_prompt_store.py` in the same change.

## FastAPI rules

- Endpoints are `def`, never `async def`: SQLAlchemy is synchronous. The lifespan is the only `async` function.
- The engine is created once, in the lifespan; requests open sessions with `get_session`. Never create an engine in a dependency.
- Dependencies use `Annotated` aliases (`SessionDep`), never `x: T = Depends(f)`.
- Raise `HTTPException`, never return it. `/health`'s 503 is the documented exception.
- A check that can refuse a streamed request goes in a dependency: inside the generator it would arrive after the 200.
- Tests swap dependencies with `app.dependency_overrides`, never `unittest.mock`.

## Migration rules

- Review every `--autogenerate` by hand. Renames need `op.alter_column(..., new_column_name=...)` or `op.rename_table`: autogenerate drops and recreates, and the data is lost.
- CHECK expressions, extensions (always `WITH SCHEMA extensions`), triggers, functions and RLS are written by hand.
- Nullability comes from the type (`Mapped[T | None]`); no `nullable=`.
- Never `supabase db diff` nor `supabase/migrations/`.
- Migrate Supabase cloud before merging code that needs it, outside 5:45–6:45 Bogotá (scraper runs).

## Scraper rules

- One visit per site per day, user agent `SobreplanoBot/0.1 (+https://github.com/afjaramillo97/sobreplano)`.
- Respect robots.txt and each site's terms. Keep the raw HTML so it can be re-extracted.
- No personal data. Scraped content is untrusted input (prompt injection).

## Never break

- Never commit secrets, `.env` files, scraped HTML or scraped data.
- Personal data only in the account tables (`auth.users`, `accounts` and what hangs from them: what it follows, its searches and alerts), with the person's permission, and never in logs, traces, events or the advisor's thread (SPEC 17a). The subsidy profile and the simulation stay in the browser unless the person saves them in the account (`account_sync`, SPEC 17b); without an account the server keeps only the consent record (SPEC 15b).
- Never edit a published file in `legal/`: a change is a new version (`legal/README.md`).
- Never commit Estatery UI kit files (`.fig`, PNG, icons, illustrations, photos): they live in the private repo `sobreplano-kit`.
- Never put the price history in the static site: it is served only by `GET /projects/{slug}`, under its rate limit.
- Never store anything about the visitor with an event: `project_events_daily` holds totals only.
- Never cache `/projects/{slug}` at the edge: a cached answer would skip its per-IP limit.
- Never apply Terraform from CI. Every workflow action is pinned by commit SHA.

## How we work

- The owner writes in Spanish: answer in Spanish.
- Write the spec before implementing (`/spec`, then `/spec-impl`); read `docs/constitution.md` first. Implement only what the current spec says; use plan mode for anything non-trivial.
- Ask before anything that costs money: `terraform apply`, AWS deploys, paid model calls (scraper, evals, `tests/llm`), new services.

## Docs

`docs/schema.md` · `docs/scrapers/` · `docs/advisor.md` · `docs/regulations.md` · `docs/accounts.md` (sign-in, `/me`, what was checked in Supabase Auth) · `docs/alerts.md` (detector, emails, news, the shadow period) · `docs/data-protection.md` (processors, retention, rights) · `docs/evals.md` · `docs/security.md` (threat model) · `docs/terms-of-use.md` · `docs/frontend.md` · `web/DESIGN.md` · `docs/deploy.md` · `docs/aws-accounts.md` · `docs/backlog.md` (ideas left out of a spec). Keep this file an index: depth goes in `docs/`.
