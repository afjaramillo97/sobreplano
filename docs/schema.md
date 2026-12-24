# Database schema

Postgres (Supabase, local via `supabase db start`) with PostGIS. Alembic is the only owner of the schema: see `migrations/versions/` (`0001` schema v1, `0002` scraping, … `0014` catalog status, `0015` project events, `0016` accounts, `0017` the account notice). The models live in `src/sobreplano/infrastructure/db/models.py`.

```mermaid
erDiagram
    developers ||--o{ projects : builds
    projects ||--o{ unit_types : offers
    unit_types ||--o{ price_observations : "is priced by"
    developers ||--o{ scrape_runs : "is scraped by"
    scrape_runs ||--o{ scraped_pages : fetches
    projects ||--o{ project_media : shows
    projects ||--o{ project_price_observations : "publishes its own from price"
    projects ||--o{ project_events_daily : "is viewed and clicked"
    unit_types |o--o{ project_media : "floor plan and tour"

    developers {
        uuid id PK
        text name
        text slug UK
        text website_url
        boolean media_allowed "default true, since 0010"
        timestamptz created_at
        timestamptz updated_at
    }
    projects {
        uuid id PK
        uuid developer_id FK
        text name
        text slug UK
        varchar municipality "CHECK: 10 municipalities"
        text neighborhood "nullable"
        geography location "POINT, 4326, GIST index, nullable"
        text source_url
        varchar sale_status "CHECK: launch, selling, sold_out, not_housing, unknown; since 0014"
        varchar housing_class "CHECK: vis, vip, vis_vip, no_vis, unknown; what the developer declares"
        date last_listed_on "nullable, last day in the developer's listing"
        text whatsapp_number "nullable, CHECK: 10 to 15 digits"
        timestamptz created_at
        timestamptz updated_at
    }
    unit_types {
        uuid id PK
        uuid project_id FK
        text name "unique per project"
        numeric private_area_m2 "nullable, 7.2"
        numeric built_area_m2 "nullable, 7.2"
        smallint bedrooms "nullable since 0002"
        smallint bathrooms "nullable since 0002"
        date sold_on "nullable, first day its page said Vendido"
        timestamptz created_at
        timestamptz updated_at
    }
    price_observations {
        uuid id PK
        uuid unit_type_id FK
        bigint price_cop "whole pesos, > 0"
        timestamptz observed_at
        date observed_on "day of observed_at in America/Bogota"
        varchar source "CHECK: manual or scraper"
        text source_url
        timestamptz created_at
    }
    scrape_runs {
        uuid id PK
        uuid developer_id FK
        date run_on
        timestamptz started_at
        timestamptz finished_at "nullable"
        varchar status "CHECK: running, succeeded, failed"
        int pages_fetched
        int pages_failed
        int observations_recorded
        text error "nullable"
        timestamptz created_at
        timestamptz updated_at
    }
    scraped_pages {
        uuid id PK
        uuid scrape_run_id FK
        text url "canonical URL, unique per run"
        smallint http_status
        char content_sha256
        text storage_key "raw HTML under data/raw/"
        timestamptz fetched_at
        timestamptz created_at
    }
    page_extractions {
        uuid id PK
        char content_sha256 "unique with model"
        text model "provider:model"
        int input_tokens
        int output_tokens
        jsonb payload "validated extraction"
        timestamptz created_at
    }
    llm_usage {
        uuid id PK
        text feature "CHECK: advisor"
        uuid thread_id "nullable, no FK"
        text model "provider:model"
        int input_tokens ">= 0"
        int output_tokens ">= 0"
        numeric cost_usd "nullable, 12,6"
        timestamptz created_at "indexed"
    }
    project_media {
        uuid id PK
        uuid project_id FK
        varchar kind "CHECK: image, tour, video, floor_plan"
        uuid unit_type_id FK "nullable: floor plans and tours only"
        text url "CHECK: https, at most 500"
        smallint position "unique per project and kind"
        text thumb_url "nullable, the developer's small variant"
        smallint width "nullable"
        smallint thumb_width "nullable"
        timestamptz created_at
    }
    project_price_observations {
        uuid id PK
        uuid project_id FK
        bigint price_cop "whole pesos, > 0"
        timestamptz observed_at
        date observed_on "unique per project"
        text source_url
        timestamptz created_at
    }
    project_events_daily {
        uuid project_id PK "FK"
        date day PK "in America/Bogota"
        varchar kind PK "CHECK: view, site, whatsapp, tour, video, plan, advisor_link"
        int count "> 0"
    }
    accounts {
        uuid user_id PK "FK to auth.users, ON DELETE CASCADE"
        text display_name "1 to 40 characters"
        timestamptz created_at
        timestamptz updated_at
    }
    site_events_daily {
        date day PK "in America/Bogota"
        varchar kind PK "CHECK: auth_prompt, account_created, sign_in_method"
        text detail PK "CHECK: a reason, or google / email"
        int count "> 0"
    }
    catalog_snapshots {
        date taken_on PK
        jsonb payload "slug: sale status, VIS class, images"
        timestamptz created_at
    }
    advisor_threads {
        uuid id PK
        int turns ">= 0"
        timestamptz last_message_at
        timestamptz created_at
    }
```

The advisor's memory also uses the four tables of `langgraph-checkpoint-postgres` 3.2.0
(`checkpoints`, `checkpoint_blobs`, `checkpoint_writes`, `checkpoint_migrations`). Migration `0007`
creates them with the library's own SQL (without `CONCURRENTLY`) and marks its 10 migrations as
applied; they have no SQLAlchemy model and `migrations/env.py` leaves them out of `alembic check`.
A unit test fails if a new library version adds migrations.

## Rules the database enforces

- **Price observations are append-only** (constitution, principle 2). A trigger on `price_observations` (and on `project_price_observations`) rejects `UPDATE` and `DELETE` per row, and `TRUNCATE` per statement, with `… is append-only`. The table has no `updated_at`.
- **One observation per unit type per day:** unique (`unit_type_id`, `observed_on`). Because the table is append-only, a duplicate could not be removed later, so the use case checks first and a retry is not an error.
- **A unit type needs at least one area**, and any given area is greater than 0.
- **Row-level security is on** for every table, `alembic_version` included, with no policies. The Supabase REST API gets no access; the application connects as the table owner and is unaffected.
- **One extraction per HTML and model:** unique (`content_sha256`, `model`) in `page_extractions`, so an unchanged page is never sent to the model again, and switching models re-extracts instead of mixing results.
- **`llm_usage` has no foreign key** to `advisor_threads`: the cost log must survive the deletion of a conversation after 7 days (`docs/advisor.md`).
- **Municipality, source and scrape run status** are `varchar(16)` with a CHECK, not native Postgres enums, which are harder to change in a migration. So is `project_media.kind`.
- **Media URLs are `https`** and at most 500 characters (`url` and `thumb_url`). The only exception is the fictitious catalog's local server, `http://127.0.0.1:4410/` (SPEC 14, step 9).
- **One floor plan and one tour per unit type:** partial unique index `ux_project_media_unit_type` on (`unit_type_id`, `kind`) where `unit_type_id` is set. A floor plan always has a unit type; an image or video never has one; only images and floor plans have sizes.

## Publication rule (SPEC 13)

Whether a developer still publishes a price is decided when it is read, in one place:
`domain/listings.py` (`publication_cutoff`, `unit_type_status`) and the same rule in SQL in
`infrastructure/db/project_listing_query.py` (`_publication_cutoffs`). There is no column and no
migration for it.

- **Window and cutoff.** A developer's window is its last `PUBLICATION_WINDOW_DAYS = 3` distinct days
  with at least one price observation, of any of its projects and from any `source`. The cutoff is
  the oldest of those days. With fewer days, the oldest of them; without observations, no cutoff.
- **Unit type status.** `current` when its last observation is on or after its developer's cutoff;
  `not_published` when it is older; `no_price` without observations.
- **Project status.** `current` with one `current` unit type, else `not_published` with one priced
  unit type, else `no_price`. In a filtered listing it is computed from the unit types it carries.
- **Reads.** `GET /projects` and `GET /projects/{slug}` give `status` per project and unit type.
  `min_price`, `max_price` and `sort=price` count only `current` unit types; `current_only=true`
  keeps only those, so it is one more unit type filter (the one that matches must be current).
  By default every project is listed: the site builds a page for each one.

Why so: a day counts only when the developer's scraper observed something, so a scraper outage
never ages a price (the window stays put until the next good run; the 26 to 29 Nov outage of
Londoño Gómez would have retired its whole catalog under a calendar rule). Three days absorb a page
or a unit type missed for one or two runs; a unit type really withdrawn turns `not_published` on the
third good run without it. The rule reads `price_observations`, not `scrape_runs`, so it works the
same on the fictitious catalogs, which have no runs.

### Sale status and withdrawal (SPEC 16)

- **Project status**, the first that applies: `sold_out` (its page says so), `withdrawn` (missing from
  its developer's listing on the last 3 days with a succeeded run, by `projects.last_listed_on`),
  `current`, `not_published`, `no_price`. A `sold_out` or `withdrawn` project is out of the listing, the
  map and the advisor, except in a search by name. A `not_housing` page is in no list, and its detail
  answers `410`.
- **A project's own "Desde"** (`project_price_observations`, append-only, one per project and day) also
  counts for the window and makes its project `current`. In the API it is `from_price`, with its date.
  It never belongs to a unit type: price filters match a project by it only when no unit type is
  current, and room or area filters then need an unsold unit type.
- **Unit type status** adds `sold`, from `unit_types.sold_on`.
- `catalog_snapshots` keeps the sale status, VIS class and gallery size of every project on the day of
  each health report (`docs/deploy.md`), to tell what changed since the last one.

**Nothing is deleted.** Observations stay append-only (constitution, principle 2): a retired unit
type keeps its whole history, and the API keeps returning its last price with `status:
not_published`. The history is what the site offers, the advisor needs the last price to answer
"¿cuánto valía?", and shared links to a retired project keep working.

## Views and clicks (SPEC 16)

`project_events_daily` holds one total per project, day and kind, raised by an upsert in
`POST /events`. There is no row per visit, and no column for an IP, a user agent, a referrer or an
identifier: it cannot say who came, nor whether two clicks were the same person
(`tests/integration/test_api_events.py` checks the columns). It is not append-only: a total grows.

## Accounts (SPEC 17a)

Migrations `0016` (tables) and `0017` (the hashes of the `account` v1 notice).

- **`accounts`** holds only the name. The email and how the person signs in are read from
  `auth.users`, never copied. The foreign key to `auth.users` is written by hand: Alembic does not
  look at the `auth` schema, and `include_object` leaves the key out of `alembic check`.
- **`consent_events.subject_kind`** also accepts `user`, with the account's id in `subject_ref`. There
  is no foreign key: the record must outlive the account. Reading the permission in force always
  filters by the kind, so an anonymous event with an account's id changes nothing.
- **`site_events_daily`**: totals of invitations, accounts created and sign-in methods, raised like
  `project_events_daily` and with nothing about who.

## Follow and alerts (SPEC 17b)

Migration `0018`. Seven tables, all with RLS and no grants. The first five belong to a person: their
key to `accounts` has `ON DELETE CASCADE`.

- **`followed_projects`** and **`saved_searches`**: at most 50 and 10 per account. The repository
  locks the account's row before counting, so two requests at once cannot pass the limit. `criteria`
  is a `SearchCriteria` without its empty fields; the name is what the person wrote.
- **`saved_search_matches`**: the projects a search has found. `known` marks those it found when it was
  saved, which are not told; the row goes if the project stops passing, so its return is. The others
  are told once, since the key is `(search_id, project_id)`.
- **`alert_preferences`**: what to tell and how often. Not the permission, which is the latest `alerts`
  event in `consent_events`. `paused_reason` is set by a bounce or a complaint; `resumed_at` keeps what
  happened during the pause from being sent.
- **`alert_sends`**: one row per email, committed **before** it is sent. Unique by account, kind and
  reference (the day, or the news), so a second run sends nothing. `covers_until` is where the next
  email of changes starts.
- **`project_states`**: the last photo of each project (`ProjectState` as JSON), with what was told of
  it. It is replaced every day; `docs/alerts.md` says how the detector uses it.
- **`project_changes`**: what the detector found, one per project, day, kind and unit type (`NULLS NOT
  DISTINCT`: a change of the project itself has none). **Append-only** by trigger, with one exception:
  `review` and `reviewed_at` of a held change, once. `unit_name` is the name it had that day.

`site_events_daily` also accepts the reasons `follow`, `saved_search` and `topic`.

## What an account keeps (SPEC 17b, part B)

Migration `0020`. Three tables with RLS and no grants; their key to `accounts` has `ON DELETE CASCADE`.

- **`account_finances`** and **`account_profiles`**: one row per account, the calculator's simulation
  and the subsidy profile. Written only with `account_sync` in force; withdrawing it deletes both rows
  in the same transaction. "Puedes comprar hasta" is not stored: it depends on the day's rate.
- **`advisor_notes`**: at most 50 answers per account, with their day and their projects. There is no
  column for the question. They need no other permission: the `account` notice covers what the person
  decides to keep, so withdrawing `account_sync` leaves them.

It also seeds the notices `account_sync` v1, `advisor_profile` v2 and `alerts` v2, and retires the
versions before them. `site_events_daily` accepts the reasons `save_note` and `sync`.

## Project media (SPEC 14)

`project_media` holds **URLs only**: the browser loads each image from the developer's own site,
and Sobreplano never downloads, stores or transforms the file (constitution 1.2.0, principle 3).
Per project: up to 15 images (cover first; 8 until 2026-12-09), 3 tours and 2 YouTube videos, plus a floor plan and a
tour per unit type, matched by area (`domain/media.py`, `unit_type_for_areas`).

**Not append-only.** Each read of a project page replaces the project's rows
(`replace_project_media`: delete, then insert, in the scrape's transaction). Media are not
observations: what matters is what the developer shows today, and a photo the developer took down
must disappear here too. Keeping old URLs would only keep links that answer 404.

**`developers.media_allowed`** (default `true`) is the takedown switch. With `false`, the scraper
still stores the URLs, but `GET /projects` and `GET /projects/{slug}` return no media for that
developer, so the next build shows our drawing (`docs/deploy.md`, *Taking down a developer's
media*). A `not_published` project (SPEC 13) returns no media either.

## Regulations corpus (SPEC 15a)

Migration `0011`. Three tables, all with RLS and no grants, like the rest:

- **`legal_documents`**: a norm or one of our fichas, without text. `kind` (`law`, `decree`,
  `resolution`, `circular`, `draft`, `announcement`, `ficha`), `status` (`in_force`, `repealed`,
  `draft`, `announced`), `source_url` (https), `source_sha256` (fingerprint of the official
  source at the last ingestion), `reviewed_on`, `review_by`, and the cited `sources` of a ficha.
- **`legal_passages`**: one part of one version of an article or section. Unique by
  `(document_id, heading, version, part)`. `valid_from` and `valid_to` (exclusive, null while it
  rules) say when that version applied; `amended_by` and `source_url` name the norm that wrote
  it. `tsv` is generated: `to_tsvector('spanish', extensions.immutable_unaccent(heading || ' ' ||
  text))` with a GIN index (`unaccent` is not `IMMUTABLE`, hence the wrapper in `extensions`).
  `embedding vector(1536)` with `embedding_model` and `text_sha256`, without a vector index: at
  about 1,000 rows an exact scan is fast and loses nothing (add HNSW past ~20,000).
- **`minimum_wages`**: the SMMLV of each year (`year` is the key) with its decree and link.

Not append-only: an ingestion closes old versions (`valid_to`) and replaces corrected text.
`llm_usage.feature` also accepts `embedding`.

## Consents and subsidy brackets (SPEC 15b)

Migration `0012` (and `0013`, which replaced the v1 notice's hashes after a correction made before it was published). Three tables, all with RLS and no grants:

- **`consent_purposes`**: one row per purpose and version (key `code`, `version`), with
  `status` (`active`, `retired`), `notice_hashes` (`{"es": sha256, "en": sha256}` of the notice
  files in `legal/`, normalized) and `created_on`. `advisor_profile` v1 and `account` v1 exist; the
  future purposes are in `docs/data-protection.md`, not here.
- **`consent_events`**: the proof of each permission given, refused or withdrawn.
  `subject_kind` (`anon`; `user` since SPEC 17a), `subject_ref` (the browser's random id, or the account's), the purpose and its version
  (foreign key), `granted`, `age_confirmed` (required when granted), the notice's version and
  hash, `policy_version`, `channel` (`web`, `email`), `locale` and `created_at`
  (`clock_timestamp()`, so two events of one transaction stay ordered). No IP, no name. Index
  `(subject_ref, purpose_code, created_at)` for the check before each turn. **Append-only**: a
  trigger refuses `UPDATE`, `DELETE` and `TRUNCATE` unless the session sets
  `sobreplano.consent_purge = 'on'`, for the retention purge the lawyer's period will need.
- **`subsidy_brackets`**: the cajas' table for new housing, loaded from `corpus/manifest.yaml`
  by `ingest_regulations`. Key `(housing, bracket, valid_from)`; income limits in SMMLV as
  `(min, max]`, the maximum subsidy, the 90 % share of the price, and the `document_slug` and
  `heading` of the passage behind it. Only `up_to_2` and `over_2_up_to_4` have rows.

## Conventions

- Ids are UUIDs generated in the domain (`uuid4`), so an entity has an identity before it is saved.
- Prices are whole pesos in `bigint`. There are no cents and no float rounding.
- Prices are observed per unit type, not per project, so price per m² can be computed (week 4).
- Coordinates are written as `WKTElement("POINT(lon lat)", srid=4326)` and read with `ST_Y(geometry(location))` and `ST_X(geometry(location))`, without `shapely`.
- `projects.location` is NULL while a developer publishes no map (SPEC 06, migration `0005`); the scraper fills it in the day the page publishes one, and never overwrites a stored point.
- Local seed data lives in `seeds/projects.json` (copied by hand from public pages, no scraping). Load it with `uv run --env-file .env python -m sobreplano.interface.cli.seed`; it is idempotent.

## Not in the schema yet

Construction progress, zones as polygons and copies of the developers' media (the "Vitrina" license). Each arrives in its own spec.
