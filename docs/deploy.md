# Deploy

How Sobreplano reaches production: the daily scraper (SPEC 05) and, since SPEC 12, the API and the site at https://viviendasobreplano.com ([The site and the API](#the-site-and-the-api-spec-12)). The one-time prerequisites, the cloud database, and how each piece is deployed and checked. AWS accounts and access are in `docs/aws-accounts.md`.

This repo is public: account IDs (AWS and Cloudflare), project refs, function URLs, passwords and keys are **not** written here. Where a name contains the account ID it appears as `<account-id>`.

## How it runs

```text
EventBridge Scheduler, one schedule per developer (var.scrape_schedules, America/Bogota):
  sobreplano-scraper-londono-gomez 06:00, sobreplano-scraper-constructora-capital 06:15
  -> Lambda sobreplano-scraper (container image, arm64, 512 MB, 10 min)
       reads DATABASE_URL and OPENAI_API_KEY from SSM at cold start
       fetches the developer's site, writes raw HTML to S3
       extracts with the LLM, writes to Supabase (transaction pooler, port 6543)
  -> on error: CloudWatch alarm -> SNS -> email; Lambda retries twice

push to main (src/, Dockerfile, uv.lock) -> GitHub Actions (OIDC) -> ECR -> update the Lambda
```

| Piece | Where |
| --- | --- |
| Infrastructure | `infra/` (Terraform, applied by hand) |
| Image | `Dockerfile` |
| Lambda entry point | `src/sobreplano/interface/lambda_handler.py` |
| Image deploy | `.github/workflows/deploy-scraper.yml` |

## Prerequisites (done once, by hand)

All AWS resources live in the `sobreplano-prod` account, region `us-east-1`. Sign in first with `eval "$(scripts/aws-sso.sh)"`.

| What | Name | Notes |
| --- | --- | --- |
| Supabase project | `sobreplano` | Region `us-east-1`, Free plan. Connection string in the git-ignored `.env.cloud` |
| Terraform state bucket | `sobreplano-tfstate-<account-id>-us-east-1-an` | Versioned, all public access blocked; locking with `use_lockfile` |
| SSM parameter | `/sobreplano/prod/database_url` | `SecureString`. Supabase shared pooler, transaction mode (port 6543) |
| SSM parameter | `/sobreplano/prod/openai_api_key` | `SecureString` |
| SSM parameter | `/sobreplano/prod/rate_limit_key` | `SecureString`, `RATE_LIMIT_KEY` in `.env.cloud` (SPEC 12) |
| SSM parameter | `/sobreplano/prod/origin_secret` | `SecureString`, `ORIGIN_SECRET` in `.env.cloud`; the same value as the Worker's secret (SPEC 12) |
| SSM parameter | `/sobreplano/prod/alert_link_key` | `SecureString`, `ALERT_LINK_KEY` in `.env.cloud`; signs the unsubscribe links (SPEC 17b). **Never rotate it:** the links of the emails already sent would stop working |
| GitHub secret | `AWS_DEPLOY_ROLE_ARN` | The `github_deploy_role_arn` Terraform output; there are no AWS keys in GitHub |
| GitHub secret | `KIT_REPO_TOKEN` | Read-only token for the private kit repository (SPEC 11a); see [The site's private kit](#the-sites-private-kit-spec-11a) |
| `.env` (local) | `TF_STATE_BUCKET`, `TF_VAR_alert_email`, `TF_VAR_supabase_url`, `TF_VAR_accounts_enabled` | Terraform's backend bucket and variables, kept out of the public repo |
| GitHub secrets | `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | `deploy-web.yml` (SPEC 12); see [Secrets and settings](#secrets-and-settings) |
| GitHub variables | `SITE_URL`, `PUBLIC_TURNSTILE_SITE_KEY`; for the accounts (SPEC 17a) `PUBLIC_ACCOUNTS_ENABLED`, `PUBLIC_SUPABASE_URL`, `PUBLIC_SUPABASE_PUBLISHABLE_KEY`, `PUBLIC_GOOGLE_CLIENT_ID`, `PUBLIC_AUTH_TURNSTILE_SITE_KEY`; for the alerts (SPEC 17b) `PUBLIC_ALERTS_ENABLED`, unset until the shadow period ends; for saving in the account `PUBLIC_ACCOUNT_DATA_ENABLED`, unset until 2027-01-22 | `deploy-web.yml`; public values |

Upload or rotate the SSM parameters with `scripts/sync-ssm-secrets.sh` (`--dry-run` to preview). Terraform only knows the parameter names, so the values never enter its state. The Lambda reads them once per container, so a rotated value takes effect at the next cold start. To force one, run `deploy-scraper.yml` by hand (`workflow_dispatch`): a new deploy starts fresh containers. Do not edit the function's settings in the console or the CLI; Terraform would show the change as drift.

Set the GitHub secret once, after the first `terraform apply`:

```bash
gh secret set AWS_DEPLOY_ROLE_ARN --body "$(terraform -chdir=infra output -raw github_deploy_role_arn)"
```

## The site's private kit (SPEC 11a)

The website uses icons from the Estatery UI kit. The UI8 license forbids redistributing the kit's files, so they live in the private repository `afjaramillo97/sobreplano-kit`, mounted as the submodule `web/kit`. This public repository only stores the submodule's commit.

- **Locally:** `git submodule update --init web/kit` (needs access to the private repository). Without it the site builds with our own fallback icons (`web/src/assets/icons-fallback/`).
- **In CI:** `web.yml` checks out the kit at the submodule's commit with the secret `KIT_REPO_TOKEN`. Without the secret, as in a fork, the site builds with the fallback icons and the screenshot comparison is skipped (the log says so).

`KIT_REPO_TOKEN` is a fine-grained GitHub token:
- resource owner `afjaramillo97`, repository access limited to `sobreplano-kit`;
- permissions **Contents: read-only** (Metadata is read-only by default);
- **expires on 22 Feb 2027.**

To renew it before then:

1. GitHub → Settings → Developer settings → Fine-grained tokens → Generate new token, with the same owner, repository and permission, and an expiry of at most a year.
2. `gh secret set KIT_REPO_TOKEN` and paste the token (it is never written to a file).
3. Re-run `web.yml` on an open PR and check that the screenshot tests ran, not skipped.
4. Delete the old token, and write the new expiry date here.

## Database connections

| Use | Connection | Port |
| --- | --- | --- |
| Lambda | Shared pooler, transaction mode | 6543 |
| Alembic, `pg_dump` and `psql` from a laptop | Shared pooler, session mode | 5432 |
| Local development | Local Supabase | 54322 |

The direct connection is IPv6-only on the Free plan, so everything goes through the shared pooler. Transaction mode does not support prepared statements; the engine turns them off for port 6543.

## Migrating the cloud database

`.env.cloud` holds the session-pooler URL, so Alembic runs against the cloud exactly as it does locally. **Migrate before merging code that needs the new schema**: the merge deploys the image at once, and the next run would fail against the old schema.

```bash
uv run --env-file .env.cloud alembic upgrade head
uv run --env-file .env.cloud alembic check
```

When a migration renames something the running image writes (SPEC 06's `0004` renames `page_extractions.content_sha256`), the old image breaks as soon as the migration runs. Migrate and merge back to back, outside 05:45–06:45, so no scheduled run falls in between; then apply Terraform if the change needs it, and invoke the Lambda by hand.

### The regulations corpus (SPEC 15a)

Migration `0011` needs the `vector` and `unaccent` extensions in the `extensions` schema; check
that the cloud project offers them before migrating:

```bash
uv run --env-file .env.cloud python -c "from sqlalchemy import text; from sobreplano.infrastructure.db.engine import create_db_engine; print(create_db_engine().connect().execute(text(\"select name, default_version from pg_available_extensions where name in ('vector','unaccent')\")).all())"
```

Order: migrate `0011`; ingest the corpus with a dry run, then `--apply`
(`docs/regulations.md`); then merge. The ingestion builds the embedder even when nothing is to
embed, and `.env.cloud` has no OpenAI key: load both, the cloud file last so its database wins
(`uv run --env-file .env --env-file .env.cloud python -m sobreplano.interface.cli.ingest_regulations`).
SPEC 15b's subsidy brackets went in this way on 2026-12-20, after migration `0012`. Since SPEC 15c a corpus change merged to `main` is ingested by
`regulations-ingest.yml` after an approval, so this by-hand ingestion is only for a migration or a
repair. The site's build reads `GET /regulations`, so the API must
be deployed before the site (deploy-web waits for deploy-api); a site built against an older
API fails instead of shipping without the official links.

## Copying the local history to the cloud

Done once, on 2026-11-01, before the first cloud run, with the cloud database freshly migrated and empty. It preserves the price history recorded locally on 2026-10-30 and 2026-10-31. The `price_observations` triggers only block `UPDATE`, `DELETE` and `TRUNCATE`, so the `INSERT`s load fine.

`pg_dump` and `psql` come from `libpq` (`brew install libpq`, keg-only). SQLAlchemy URLs use `postgresql+psycopg://`; the libpq tools need plain `postgresql://`. Keep the dump outside the repo: scraped data is never committed.

```bash
export PATH="/opt/homebrew/opt/libpq/bin:$PATH"
set -a; source .env; set +a;       LOCAL="${DATABASE_URL/postgresql+psycopg/postgresql}"
set -a; source .env.cloud; set +a; CLOUD="${DATABASE_URL/postgresql+psycopg/postgresql}"

pg_dump "$LOCAL" --data-only --no-owner --no-privileges \
  -t developers -t projects -t unit_types -t price_observations \
  -t scrape_runs -t scraped_pages -t page_extractions \
  -f /tmp/history.sql

psql "$CLOUD" -v ON_ERROR_STOP=1 --single-transaction -f /tmp/history.sql
rm /tmp/history.sql

for t in developers projects unit_types price_observations scrape_runs scraped_pages page_extractions; do
  printf "%-20s %6s %6s\n" "$t" \
    "$(psql "$LOCAL" -Atc "select count(*) from $t")" \
    "$(psql "$CLOUD" -Atc "select count(*) from $t")"
done
```

Result on 2026-11-01 (local and cloud):

| Table | Local | Cloud |
| --- | ---: | ---: |
| `developers` | 2 | 2 |
| `projects` | 24 | 24 |
| `unit_types` | 52 | 52 |
| `price_observations` | 96 | 96 |
| `scrape_runs` | 2 | 2 |
| `scraped_pages` | 42 | 42 |
| `page_extractions` | 42 | 42 |

## Applying Terraform

`infra/` is applied from a laptop by an admin, never from CI. Sign in, then load Terraform's variables from `.env` (see `.env.example`): the state bucket and every `TF_VAR_`. **All of them:** without `TF_VAR_accounts_enabled` and `TF_VAR_supabase_url` the plan goes back to the defaults and turns the accounts off (SPEC 17a).

```bash
eval "$(scripts/aws-sso.sh)"
eval "$(grep -E '^(TF_STATE_BUCKET|TF_VAR_[a-z_]+)=' .env | sed 's/^/export /')"

terraform -chdir=infra init -backend-config="bucket=$TF_STATE_BUCKET"
terraform -chdir=infra plan -out=tfplan
terraform -chdir=infra apply tfplan
```

### First apply only: the bootstrap image

The Lambda cannot be created before its image exists in ECR. The first time, create the repository alone, push the local image as `bootstrap`, then apply the rest. Afterwards GitHub Actions deploys every commit to `main`, and Terraform ignores `image_uri`.

```bash
terraform -chdir=infra apply -target=aws_ecr_repository.scraper
REPO="$(terraform -chdir=infra output -raw ecr_repository_url)"
aws ecr get-login-password | docker login --username AWS --password-stdin "${REPO%%/*}"
docker build --platform linux/arm64 --provenance=false -t "$REPO:bootstrap" .
docker push "$REPO:bootstrap"
terraform -chdir=infra apply
```

### New-account limits

A new AWS account starts with low Lambda limits. On 2026-11-01 `sobreplano-prod` had 5 concurrent executions and a 512 MB memory cap (`CreateFunction` rejected 1024 MB). Hence 512 MB and no reserved concurrency; one run per developer per day is enforced in the database instead (SPEC 05). An increase to 1000 concurrent executions was requested in Service Quotas; on 2026-11-02 AWS raised the limit to 40, and SPEC 06 reserves 2 for the scraper as a cost cap (one run per developer at a time; AWS keeps 10 unreserved, so 38 remain).

After the first apply, confirm the SNS subscription from the email AWS sends, or the error alarm reaches nobody.

## Deploying code

Merging to `main` a change under `src/`, the `Dockerfile` or `uv.lock` runs `deploy-scraper.yml`: it builds the image on a native arm64 runner, pushes it to ECR tagged with the commit SHA and the run ID, and points the Lambda at that image by digest. Run it again by hand from the Actions tab (`workflow_dispatch`). Check what is deployed:

```bash
aws lambda get-function --function-name sobreplano-scraper \
  --query '{image:Code.ResolvedImageUri,state:Configuration.State,updated:Configuration.LastModified}'
```

Infrastructure changes (`infra/`) are never applied from CI: CI only runs `terraform fmt -check` and `terraform validate`. Apply them by hand as above, after reading the plan.

The deploy does not need anyone's SSO session: the workflow assumes the `sobreplano-github-deploy` role with the job's OIDC token. If it fails with `Not authorized to perform sts:AssumeRoleWithWebIdentity`, compare the `sub` the role trusts with the one GitHub sends. This repo uses GitHub's immutable subject (`repo:owner@id/repo@id:...`, see `gh api repos/afjaramillo97/sobreplano/actions/oidc/customization/sub`); CloudTrail shows the rejected `sub` as the `userName` of the `AssumeRoleWithWebIdentity` event.

## Changing the schedule

The schedules are the `scrape_schedules` Terraform variable: a map from developer slug to a Scheduler expression in Bogotá time (default: `londono-gomez` at 06:00, `constructora-capital` at 06:15, every day). Each entry creates `sobreplano-scraper-{slug}`, which invokes the Lambda with `{"developer": "{slug}", "limit": null}`. A new developer is one more line in the default; keep them 15 minutes apart.

To change a time, edit the default in `infra/variables.tf` (or pass the whole map) and plan as usual:

```bash
terraform -chdir=infra plan -var 'scrape_schedules={"londono-gomez":"cron(0 6 ? * MON,THU *)","constructora-capital":"cron(15 6 * * ? *)"}' -out=tfplan
terraform -chdir=infra apply tfplan
```

Renaming a developer slug replaces its schedule (`create_before_destroy`, so the new one exists first); apply outside 05:45-06:30.

## Running the scraper by hand

```bash
aws lambda invoke --function-name sobreplano-scraper \
  --payload '{"developer":"londono-gomez"}' \
  --cli-binary-format raw-in-base64-out --log-type Tail out.json
cat out.json
```

The same with `{"developer":"constructora-capital"}`. Reserved concurrency is 2: at most two runs at a time, so a third invocation waits (asynchronous) or is throttled (synchronous).

`--log-type Tail` returns the last 4 KB of the log. `out.json` holds the `ScrapeReport`: `succeeded` or `skipped`. A `failed` run raises instead, so Lambda counts an error, the alarm emails and Lambda retries twice. A second run on the same day ends `skipped` without visiting the site.

## When the alarm emails

The alarm fires when the Lambda raises: a `failed` run (no page got a price, or the listing could not be fetched), a timeout, or a crash. Lambda retries twice within minutes; the retries are safe, and once one succeeds the rest end `skipped`.

1. Read the run's summary in the logs (below) and `scrape_runs.error`.
2. If the site blocked the request or changed its markup, fix the scraper and merge; run it by hand once deployed.
3. If the database did not answer, check that the Supabase project is not paused (the Free plan pauses after 7 days without activity).

## Checking a run

- Logs: `aws logs tail /aws/lambda/sobreplano-scraper --since 1d`. Each run ends with the same summary the CLI prints, then a `REPORT` line with the duration and `Max Memory Used`.
- Raw HTML: `aws s3 ls "s3://$(terraform -chdir=infra output -raw raw_html_bucket)/{developer}/" --recursive` (`londono-gomez/`, `constructora-capital/`).
- Database: `select run_on, status, pages_fetched, observations_recorded, error from scrape_runs order by started_at desc limit 5;` with `psql` and `.env.cloud`.

## First run in AWS (2026-11-01)

Manual invocation from a laptop, before the first scheduled run:

```text
status: succeeded
pages: 25 listed, 21 fetched, 3 out of scope, 1 failed
projects added: 0, unit types added: 0
unit types: 45 valid, 33 rejected
observations: 44 recorded, 1 already recorded today
extractions: 21 new, 0 reused
tokens (openai:gpt-6-luna): 31687 input, 3859 output
estimated cost: 0.0051 USD
failed: https://londonogomez.com/node/203631: no Google Maps directions link in .../ezzenti
REPORT Duration: 86349.08 ms  Memory Size: 512 MB  Max Memory Used: 238 MB
```

Second invocation the same day: 175 ms, no HTTP requests:

```text
status: skipped
reason: a run already succeeded on 2026-11-01
```

`scrape_runs` in the cloud database afterwards:

| run_on | status | pages_fetched | observations_recorded |
| --- | --- | ---: | ---: |
| 2026-10-30 | succeeded | 21 | 44 |
| 2026-10-31 | succeeded | 21 | 44 |
| 2026-11-01 | succeeded | 21 | 44 |
| 2026-11-01 | skipped | 0 | 0 |

The first two rows are the local history copied above.

Raw HTML in S3 afterwards: `aws s3 ls "s3://<bucket>/londono-gomez/" --recursive | wc -l` gives `21`, all under `londono-gomez/2026-11-01/`, about 132 KB each (2.7 MB in total), with `ContentType: text/html; charset=utf-8` and SSE-S3 (`AES256`).

No extraction was reused: the HTML of all 21 pages differed from 2026-10-31, so every raw-HTML hash was new. At 0.005 USD a run this is negligible for one developer; if the HTML keeps changing every day, a later spec should hash the cleaned page text instead. SPEC 06 did: per-request Drupal form tokens change the HTML every day, the clean text does not (`docs/scrapers/londono-gomez.md`).

## SPEC 06 rollout (2026-11-02 and 2026-11-03)

Order, all on 2026-11-02 at about 22:20 Bogotá, outside the scheduled window: cloud migration, merge of PR #9 (`32300d7`), `deploy-scraper.yml` green, then `terraform apply`.

```
$ uv run --env-file .env.cloud alembic upgrade head
Running upgrade 0003 -> 0004, Scraping: reuse extractions by the clean-text hash instead of the raw HTML hash.
Running upgrade 0004 -> 0005, Projects: allow a NULL location while the developer publishes no map.
$ uv run --env-file .env.cloud alembic check
No new upgrade operations detected.

$ aws lambda get-function --function-name sobreplano-scraper --query '...'
image: ...sobreplano-scraper@sha256:fb4279f5…   (tag 32300d7d…-41571895014)   state: Active   update: Successful

$ terraform -chdir=infra apply tfplan
aws_scheduler_schedule.scraper["constructora-capital"]: Creation complete
aws_scheduler_schedule.scraper["londono-gomez"]: Creation complete
aws_scheduler_schedule.scraper["londono-gomez"] (deposed object): Destroying... [id=default/sobreplano-scraper-daily]
Apply complete! Resources: 2 added, 1 changed, 1 destroyed.

$ terraform -chdir=infra plan
No changes. Your infrastructure matches the configuration.

$ aws scheduler list-schedules --name-prefix sobreplano-scraper --query 'Schedules[].[Name,State]' --output text
sobreplano-scraper-londono-gomez         ENABLED
sobreplano-scraper-constructora-capital  ENABLED
(londono-gomez: cron(0 6 * * ? *); constructora-capital: cron(15 6 * * ? *); both America/Bogota)

$ aws lambda get-function-concurrency --function-name sobreplano-scraper
2
```

The 2 IAM policy updates in the plan were "known after apply" only: the apply changed 1 resource (the Lambda), not 3.

No manual invocation: both sites had already been visited on 2026-11-02, so the first runs were the scheduled ones of 2026-11-03.

### Scheduled runs of 2026-11-03

| | Londoño Gómez (06:00) | Constructora Capital (06:15) |
| --- | --- | --- |
| Pages | 25 listed, 22 fetched, 3 out of scope, **0 failed** | 27 listed, 27 fetched, 0 out of scope, 0 failed |
| Projects added | 1 (Ezzenti, without location) | 24 (+ 3 seed projects found by `source_url`) |
| Unit types | 46 valid, 38 rejected, 5 added | 60 valid, 32 rejected, 52 added |
| Observations | 46 recorded, **0 already recorded today** | 60 recorded, 0 already recorded today |
| Extractions | 22 new, 0 reused (the one-time re-extraction after `0004`) | 27 new, 0 reused |
| Tokens (`openai:gpt-6-luna`) | 33,396 input, 4,145 output, 0.0054 USD | 74,904 input, 5,242 output, 0.0101 USD |
| Lambda | 103.8 s, 239 MB of 512 | 78.6 s (+2.2 s init), 240 MB of 512 |

From the logs: `no location for …/medellin/ezzenti: no map link nor manual entry` (warning, not a failure); `…/bello/verdeventura: 1 unit types listed twice, kept once`; 8 seed unit types matched by area (Axis Tipo 02/04/06/12/14, Murano Apto 02/09, Acento Tipo 2).

Checks on the cloud database (`.env.cloud`):

```
select count(*) from projects where slug like '%ciudad-peldar%';                              -> 3
select count(*) from projects where slug ilike '%rosa%' or slug ilike '%urbanity%';           -> 0
select slug, municipality, location is null from projects where slug = 'ezzenti';            -> ezzenti | medellin | true
select ut.name, count(*) from price_observations po join unit_types ut on ut.id = po.unit_type_id
  join projects p on p.id = ut.project_id where p.slug = 'axis-ciudad-peldar' group by ut.name;
  -> Tipo 02 | 2, Tipo 04 | 2, Tipo 06 | 2, Tipo 12 | 2, Tipo 14 | 2   (manual 2026-10-28 + scraper 2026-11-03, same prices)
```

API against the cloud database (`uv run --env-file .env.cloud uvicorn …`):

```
$ curl -s "localhost:8000/projects" | jq '[.items[].developer.slug] | unique'
["constructora-capital","londono-gomez"]
$ curl -s "localhost:8000/projects?limit=100" | jq '.total'
49
```

Ezzenti comes back with `"location": null`.

## The site and the API (SPEC 12)

```text
browser ── https://viviendasobreplano.com/      → Worker "sobreplano" → static files (Cloudflare, free)
        └─ https://viviendasobreplano.com/api/  → Worker (run_worker_first: /api/*)
                                                ├─ POST /api/advisor/chat/stream: Turnstile siteverify
                                                ├─ drops /api, adds X-Origin-Secret and X-Client-IP
                                                └─ fetch → Lambda function URL (RESPONSE_STREAM)
                                                           → sobreplano-api: Lambda Web Adapter → uvicorn → FastAPI
                                                           → Supabase (pooler 6543) and OpenAI

EventBridge Scheduler 03:00 Bogotá → Lambda sobreplano-maintenance (prune_rate_limits, advisor_cleanup)
GitHub Actions 12:37 UTC (7:37 Bogotá) → build from GET /api/projects → wrangler deploy
```

| Piece | Where |
| --- | --- |
| API and maintenance images | `Dockerfile.api`, targets `api` (with Lambda Web Adapter) and `maintenance` (without it) |
| API process in Lambda | `src/sobreplano/interface/run_api.py` (SSM, then uvicorn on 127.0.0.1:8000) |
| Maintenance handler | `src/sobreplano/interface/maintenance_handler.py` |
| Secrets from SSM | `src/sobreplano/interface/ssm_settings.py` (`SSM_PARAMETERS="VARIABLE=/path,…"`) |
| Infrastructure | `infra/api.tf`, `infra/ecr.tf` (`sobreplano-api`), `infra/alerts.tf` |
| Worker | `web/worker/`, `web/wrangler.jsonc`. It drops the API's `x-amzn-*` and `x-amz-*` headers, and answers `502` `{"detail": "upstream unavailable"}` (`no-store`) when the function URL does not answer, instead of Cloudflare's 1101 page (SPEC 13) |
| Deploys | `.github/workflows/deploy-api.yml`, `.github/workflows/deploy-web.yml` |

Why one image per target: Lambda Web Adapter is an extension in `/opt/extensions`, which loads in every function that uses the image and cannot be turned off. In the maintenance function it would wait for a web app that never starts. `deploy-api.yml` checks that only the `api` image has it.

### Secrets and settings

| Where | Name | Value |
| --- | --- | --- |
| SSM | `/sobreplano/prod/rate_limit_key`, `/sobreplano/prod/origin_secret` | `openssl rand -base64 32`, kept in `.env.cloud` and uploaded with `scripts/sync-ssm-secrets.sh` |
| Worker secret | `API_ORIGIN` | `terraform -chdir=infra output -raw api_function_url`, without the final slash |
| Worker secret | `ORIGIN_SECRET` | the same value as the SSM parameter |
| Worker secret | `TURNSTILE_SECRET_KEY` | Turnstile → `sobreplano-asesor` → secret key, kept in `.env.cloud` |
| GitHub secret | `CLOUDFLARE_API_TOKEN` | API token `github-deploy-web`: template *Edit Cloudflare Workers*, limited to the account and the zone `viviendasobreplano.com`. **Expires about 2 Dec 2027** |
| GitHub secret | `CLOUDFLARE_ACCOUNT_ID` | from the dashboard URL |
| GitHub variable | `SITE_URL` | `https://viviendasobreplano.com` |
| GitHub variable | `PUBLIC_TURNSTILE_SITE_KEY` | Turnstile → `sobreplano-asesor` → site key (public) |
| GitHub secret | `KIT_REPO_TOKEN` | see [The site's private kit](#the-sites-private-kit-spec-11a). **Expires 22 Feb 2027.** If it lapses, `deploy-web.yml` still publishes with the fallback icons and warns |
| GitHub secret | `CROMA_API_KEY` | Croma's console → API keys, an organization key (`croma_live_…`) on the free plan (1,500 credits a month). Corpus watch (SPEC 15c) |
| GitHub secret | `TAVILY_API_KEY` | app.tavily.com → API keys (`tvly-…`), free "Researcher" plan (1,000 credits a month). Corpus watch |
| GitHub secret | `OPENAI_API_KEY` | already there for the evals (CI-only project with its own monthly limit); the watch's classifier uses it too, under 0.10 USD a month |
| GitHub secret | `WATCH_BOT_TOKEN` | fine-grained token of the corpus watch, see [The corpus watch and its ingestion](#the-corpus-watch-and-its-ingestion-spec-15c). Created 2026-12-20 **without expiration** (owner's choice): rotate it by hand if it leaks or once a year |

The Worker's secrets go up from a private temporary file, never on the command line:

```bash
F="$(umask 077 && mktemp)"; trap 'rm -f "$F"' EXIT
# write {"API_ORIGIN": "...", "ORIGIN_SECRET": "...", "TURNSTILE_SECRET_KEY": "..."} to "$F"
pnpm --dir web exec wrangler secret bulk "$F"
```

Each `wrangler secret` call deploys a new version of the Worker. For a minute or two old and new versions answer side by side: right after the secrets of 2026-12-01, `/api/health` answered `500` with Cloudflare's `error code: 1104` once, then `200`. Wait before testing.

### The Cloudflare zone (by hand, once)

The zone `viviendasobreplano.com` was bought in Cloudflare Registrar on 2026-11-30 (DNSSEC, Always Use HTTPS, minimum TLS 1.2, SPF `v=spf1 -all` until Email Routing replaced it on 2026-12-15, DMARC `p=reject`). On 2026-12-01, in the dashboard:

| What | Setting |
| --- | --- |
| Turnstile widget `sobreplano-asesor` | Hostname `viviendasobreplano.com`, mode **Invisible**, no pre-clearance. Invisible mode requires the privacy policy to link Cloudflare's Turnstile Privacy Addendum (`docs/terms-of-use.md`, item 9) |
| Turnstile widget `Sobreplano ingreso` (2026-12-23, SPEC 17a) | Same hostname, mode **Managed**, no pre-clearance. Only for the sign-in: Supabase keeps its secret |
| Rate limiting rule `api-coarse` | `starts_with(http.request.uri.path, "/api/")`, per IP, 20 requests in 10 s, block for 10 s (the free plan allows one rule) |
| DNS `www` | `AAAA 100::`, proxied: an address that exists only to be redirected |
| Redirect rule | Template *Redirect from WWW to root*: `https://www.*` → `https://${1}`, 301, **Preserve query string** turned on (the template leaves it off). Verified on 2026-12-06 (SPEC 13): `https://www.viviendasobreplano.com/proyectos/?municipio=itagui` answers `301` to `https://viviendasobreplano.com/proyectos/?municipio=itagui`, path and query kept; nothing to change |
| Apex | Created by `wrangler deploy` from `routes` in `wrangler.jsonc` (custom domain) |
| Real User Monitoring (Web Analytics) | **Turned off** (Speed → Real User Monitoring → *Desactivar completamente*). New zones come with it on, and it injects `static.cloudflareinsights.com/beacon.min.js` into every HTML page served to a browser (not to `curl`): the CSP blocked it, leaving one violation per page. The change took about 2.5 minutes to reach the edge. SPEC 12 keeps to the edge analytics, without a script |
| HSTS | On 2026-12-01 with `max-age` of **1 month** (the dashboard offers no shorter value), no `includeSubDomains`, no preload. **From 2026-12-08, raise it to 6 months** (SSL/TLS → Edge Certificates) |

### Email Routing for contacto@ (SPEC 14, by hand, once)

`contacto@viviendasobreplano.com` is the address `/constructoras/` and the terms (item 10) give
developers to ask for a takedown. Cloudflare Email Routing forwards it to the owner's personal
inbox, which is written nowhere in the repository or on the site. It costs nothing and only
receives: nothing is sent from the domain.

Done on 2026-12-15, in this order (the dashboard's account section: *Servicio de correo
electrónico → Enrutamiento de correo electrónico*):

1. *Incorporar dominio*, zone `viviendasobreplano.com`, *Activar*. The wizard adds three `MX`
   records (`route1/2/3.mx.cloudflare.net`, priorities 26, 53 and 82) and a DKIM `TXT` at
   `cf2024-1._domainkey`. It lists the new SPF too, but **does not replace** the old one: the
   overview then says "Registros DNS de correo electrónico mal configurados".
2. *Dirección de destino → Añadir dirección*: the owner's inbox. An address that is already the
   Cloudflare account's own shows *Verificado* at once; any other gets a verification email and
   stays unusable until its link is clicked.
3. *Reglas de enrutamiento → Crear regla de enrutamiento*: `contacto` @ `viviendasobreplano.com`,
   action *Enviar a un correo electrónico*, the destination above. It is active on save. Leave
   the catch-all as it comes (off, *Descartar*): mail to any other address of the domain is
   dropped.
4. *Configuración → Registros DNS*: the old `v=spf1 -all` shows *En conflicto* and the new one
   *Faltante*. *Eliminar* the old one (permanent), then *Añadir registros faltantes*, which
   creates `v=spf1 include:_spf.mx.cloudflare.net ~all`; forwarded mail needs it to pass SPF.
   The first click did nothing visible: reload the page and click again. Between the two steps
   the zone has no SPF at all, a few minutes. The summary then shows the records as *Bloqueado*.
   DMARC (`p=reject`) stays as it is.
5. Check: `dig +short TXT viviendasobreplano.com` gives only the new SPF, and
   `dig +short MX viviendasobreplano.com` the three routes. Send a message to `contacto@` from an
   outside account and see it arrive (also in the junk folder). In *Registro de actividad* it
   shows as forwarded.

A reply sent from the personal inbox shows that address to the developer. That is accepted for
now: Email Routing does not send mail.

### The rights channel datos@ (SPEC 15b, by hand, once)

`datos@viviendasobreplano.com` is the address the data protection policy gives for queries and
claims. It receives through Cloudflare Email Routing, like `contacto@`, and **answers from the
domain through Amazon SES**, never from the owner's personal inbox. SES costs 0.10 USD per 1,000
emails. Each step that applies or sends to AWS needs the owner's OK.

1. **Receiving.** In *Enrutamiento de correo electrónico → Reglas de enrutamiento*, a second rule:
   `datos` @ `viviendasobreplano.com`, *Enviar a un correo electrónico*, the same destination as
   `contacto@`. Nothing else changes in the zone.
2. **SES in Terraform** (`infra/ses.tf`): the domain identity with Easy DKIM (2048 bits) and the
   IAM user `sobreplano-ses-smtp`, allowed only `ses:SendRawEmail` as `datos@`.
   `terraform -chdir=infra plan`, then `apply` with the owner's OK.
3. **DKIM.** `terraform -chdir=infra output ses_dkim_records` gives three CNAMEs. Add them in
   Cloudflare's DNS, *DNS only* (grey cloud). The SES console shows the identity *Verified* when
   it reads them (minutes to hours). SPF stays as it is: DMARC (`p=reject`) passes on DKIM,
   which is signed with the domain.
4. **SMTP credentials**, never in the repo nor in the Terraform state:
   `aws iam create-access-key --user-name sobreplano-ses-smtp`, then
   `python3 scripts/ses_smtp_password.py us-east-1` with the secret on stdin. The SMTP user is
   the access key id; the password is what the script prints. Keep both only in the mail client.
5. **Sending as datos@.** In the owner's mail client, *Send mail as* `datos@viviendasobreplano.com`
   through `email-smtp.us-east-1.amazonaws.com`, port 587, TLS, with those credentials. Gmail
   confirms the address with a code sent to `datos@`, which arrives through step 1.
6. **Out of the sandbox.** A new SES account only sends to verified addresses. Ask for
   production access in the SES console (*Account dashboard → Request production access*):
   transactional mail, a few replies a month to people who wrote first, bounces handled by hand.
   Until AWS answers, reply only to addresses verified in the console.
7. **Check.** Send from `datos@` to an outside mailbox and open the original: `dkim=pass` with
   `header.d=viviendasobreplano.com` and `dmarc=pass`.

### Accounts (SPEC 17a, by hand, once)

**Done and turned on on 2026-12-23.** The steps stay here to repeat them or to turn accounts off. Each
one that applies or sends to AWS needs the owner's OK.

1. **SES out of the sandbox** (step 6 of the section above): the use to declare is sign-in codes
   and, later, alerts the person asks for; bounces and complaints go to the account's suppression
   list. Until AWS answers, codes only reach verified addresses. The request belongs to one account
   and region: `aws sesv2 get-account` shows it under `Details.ReviewDetails`. Granted on 2026-12-23
   (50,000 emails a day).
2. **Terraform.** `TF_VAR_supabase_url` in `.env`, then `plan` and `apply`: the IAM user
   `sobreplano-ses-smtp-accounts` (sends only as `cuenta@`), the alarm `sobreplano-ses-sends` and
   the API's `SUPABASE_URL` and `ACCOUNTS_ENABLED=false`.
3. **SMTP credentials:** as in step 4 above, with `--user-name sobreplano-ses-smtp-accounts`. They
   go only into Supabase.
4. **Google Cloud:** a project; the consent screen in production with the name, the logo,
   `/privacidad/` and `/terminos/`; only the scopes `openid`, `email` and `profile`; and a web OAuth
   client with the origin `https://viviendasobreplano.com` and no redirect URI.
5. **Cloudflare:** a second Turnstile widget for the domain, only for the sign-in: its secret is
   kept in Supabase, and the advisor's must not be.
6. **Supabase**, in the dashboard, **before the first sign-up**:

   | Setting | Value |
   | --- | --- |
   | JWT signing keys | ES256 as the current key |
   | Audit logs: write to the database | **Off**. Turning it off later does not delete earlier rows |
   | Email: confirm email | **On**. Off, whoever registers another person's email gets a session |
   | Email: code | 6 digits, 600 seconds, one every 60 seconds |
   | Google | On, with the client id of step 4; the nonce check stays on |
   | Manual linking, anonymous sign-ins | Off |
   | SMTP | `email-smtp.us-east-1.amazonaws.com`, port 587, from `cuenta@viviendasobreplano.com` |
   | Rate limit | 100 emails an hour |
   | Templates | `supabase/templates/code.html` in *Magic link* and *Confirm sign up*, with the subject of `supabase/config.toml`; `unused.html` in all the others |
   | Captcha | Turnstile, with the secret of step 5 |
   | Data API | Off: nothing uses it |

   Supabase locks the templates and the email limit until the SMTP is saved. Google asks for no client
   secret: the site only sends ID tokens.

7. **Migrate the cloud** to the head revision before merging, outside 5:45–6:45 Bogotá.
8. **The site's variables**, in GitHub → Settings → Secrets and variables → Actions → Variables. All
   are public, and none has an effect until step 10:

   | Variable | Value |
   | --- | --- |
   | `PUBLIC_SUPABASE_URL` | `https://<ref>.supabase.co`, the same as `TF_VAR_supabase_url` |
   | `PUBLIC_SUPABASE_PUBLISHABLE_KEY` | Supabase → Settings → API Keys → the publishable key. Never the secret one |
   | `PUBLIC_GOOGLE_CLIENT_ID` | The client id of step 4. Without it there is only the code by email |
   | `PUBLIC_AUTH_TURNSTILE_SITE_KEY` | The site key of step 5 |

9. **Repeat the checks marked (G)** in `docs/accounts.md` with the real Google client. It only accepts
   the production origin, so on 2026-12-23 they were made right after step 10.
10. **Turn on** once codes reach real Gmail and Outlook mailboxes: `TF_VAR_accounts_enabled=true` and
    `apply`, then the repository variable `PUBLIC_ACCOUNTS_ENABLED=true` and `deploy-web.yml`. To
    turn off, the same two in the opposite order; no code is reverted.

**When `sobreplano-ses-sends` fires:** SES sent 100 emails or more in an hour besides the alerts of
SPEC 17b, which leave with their own configuration set and are subtracted. It is also where
Supabase stops, so people may be left without a code. Look at the Auth logs in Supabase. Many
addresses from few IPs is an attack: Turnstile should be stopping it, so check that it is still on.
Many people is a good day: raise the limit in Supabase and `ses_sends_alarm_threshold` together.

### Alerts by email (SPEC 17b, by hand, once)

**Not done yet.** Each step needs the owner's OK. **The order matters:** an image without this code does
not know `ALERT_LINK_KEY` and stops at start, so `terraform apply` before the merge takes the API down.

1. **Migrate the cloud** to `0019`, outside 5:45–6:45 Bogotá. The running code ignores the new tables.
2. **Merge**, and wait for `deploy-api.yml`. Nothing is sent: there are no schedules yet.
3. **The key:** `openssl rand -base64 32` into `.env.cloud` as `ALERT_LINK_KEY`, then
   `scripts/sync-ssm-secrets.sh --dry-run` and without it. Kept forever.
4. **`terraform plan`, then `apply`** (`infra/ses_alerts.tf`): the configuration set `sobreplano-alerts`,
   its SNS topic to the maintenance Lambda, the schedules of 6:53 and 8:23, the permission to send as
   `alertas@`, the MAIL FROM, the alarm of complaints and the role's `environment:alerts`. From the
   next morning the owner gets the shadow copies (`docs/alerts.md`).
   Then check that the suppression is really off for that set, or a complaint about an alert would also
   stop that person's sign-in codes. It must answer `[]`:
   `aws sesv2 get-configuration-set --configuration-set-name sobreplano-alerts --query SuppressionOptions.SuppressedReasons`
5. **MAIL FROM.** `terraform -chdir=infra output ses_mail_from_records` gives an MX and a TXT record for
   `rebotes.viviendasobreplano.com`. Add them in Cloudflare; `aws sesv2 get-email-identity` shows
   `MailFromDomainStatus: SUCCESS`. Until then SES keeps using `amazonses.com`.
   DMARC has `aspf=s`, so SPF passes without counting for it and DKIM keeps passing alone. `aspf=r` in
   the `_dmarc` record would make both count.
6. **The environment `alerts`.** GitHub → Settings → Environments → New environment `alerts`: required
   reviewer, the owner; deployment branches, `main` only. `send-news.yml` stops without the reviewer.
7. **Two weeks in shadow.** Meanwhile, with an account of the owner's, one alert to Gmail and one to
   Outlook, and the bounce and complaint addresses of the SES simulator.
8. **Turn on**, if no alert was false, both reach the inbox and the policy's version 4 rules:
   `TF_VAR_alerts_mode=live` and `apply`; then the repository variable `PUBLIC_ALERTS_ENABLED=true` and
   `deploy-web.yml`. To turn off, the same two in the opposite order.

**When `sobreplano-ses-complaints` fires:** somebody marked an email of ours as spam. If it was an alert,
their alerts are already off. One is a person; several after the same morning are a reason to go back to
`shadow` and look at that email: Gmail asks for less than 1 in 1,000, and the codes share the domain.

### Saving in the account (SPEC 17b, part B, by hand, once)

**Not done yet.** Each step needs the owner's OK.

1. **Migration `0020` and the merge go together**, outside 5:45–6:45 Bogotá: the migration first, then
   the merge at once, and wait for `deploy-api.yml` and `deploy-web.yml`. From the migration on, a yes to
   `advisor_profile` v1 no longer counts, and only the new site can ask for v2. In between, the advisor
   answers without the profile.
2. **By 2027-01-19 at the latest**, since the site must announce policy v5 three days before it rules. The
   deploy publishes it, and the footer announces it by itself.
3. **From 2027-01-22**, when v5 rules: the repository variable `PUBLIC_ACCOUNT_DATA_ENABLED=true` and
   `deploy-web.yml`. To turn off, delete the variable and deploy: what was saved stays, and
   `DELETE /me` and "Descargar mis datos" still cover it.

**Before the 22nd,** with the switch off, the site already shows `advisor_profile` v2, whose text says that
a yes given with the account counts on every device. That is not true until step 3. To avoid it, publish
policy v5 alone in a small pull request first and leave step 1 for the 22nd.

### First rollout (2026-12-01)

Order, because each step needs the one before. The site's daily build reads `https://viviendasobreplano.com/api`, which only exists once the Worker is up, so the first Worker deploy is done from a laptop.

1. Secrets: `RATE_LIMIT_KEY` and `ORIGIN_SECRET` into `.env.cloud`, `scripts/sync-ssm-secrets.sh --dry-run`, then without `--dry-run`.
2. `terraform apply -target=aws_ecr_repository.api -target=aws_ecr_lifecycle_policy.api -target=aws_ecr_repository_policy.api`.
3. The bootstrap images (Terraform ignores `image_uri` afterwards):
   ```bash
   REPO="$(terraform -chdir=infra output -raw api_ecr_repository_url)"
   aws ecr get-login-password | docker login --username AWS --password-stdin "${REPO%%/*}"
   for target in api maintenance; do
     docker buildx build --platform linux/arm64 --provenance=false --load \
       --target "$target" -f Dockerfile.api -t "$REPO:$target-bootstrap" .
     docker push "$REPO:$target-bootstrap"
   done
   ```
   Without `--provenance=false`, buildx pushes an OCI index with attestations, which Lambda may reject.
4. `terraform apply` of the rest: 21 added, 1 changed (the GitHub deploy role), 0 destroyed.
5. The zone settings above, the Turnstile widget and the API token.
6. The first build, from a local API that reads the cloud database (only `DATABASE_URL` from `.env.cloud`, limits off), with `PUBLIC_API_URL=/api`, `PUBLIC_SITE_URL=https://viviendasobreplano.com`, `REFERENCE_RATE=live` and the real site key; then `pnpm --dir web exec wrangler deploy` and the Worker's secrets.
7. The GitHub secrets and variables, then the merge to `main`: `deploy-api.yml` replaces the bootstrap images, and the daily `deploy-web.yml` starts.

### Deploying code

- **API and maintenance:** merging a change under `src/`, `Dockerfile.api` or `uv.lock` runs `deploy-api.yml`. It builds both targets, checks that only `api` has the adapter, pushes `api-<sha>` and `maintenance-<sha>`, and updates both functions. If either image fails, neither function changes; if one update fails, both go back to their previous images. A re-run of the same commit reuses the images it pushed (tags are immutable).
- **Site:** a change under `web/` on `main`, every day at 12:37 UTC, or by hand, runs `deploy-web.yml`. GitHub does not run schedules on time: at 12:30 the first runs started 2 h 44 min and 8 h 36 min late, hence the odd minute; a late build still comes after the scrapers. If the build fails (the API down, say), nothing is deployed and yesterday's site stays up. Before deploying it fails if any file in `web/dist` contains `"history"`.
- **A push that changes the API and the site** runs both workflows at once. `deploy-web.yml` waits for `deploy-api.yml` of the same commit (polling every 30 s, up to 30 min) and does not deploy if it failed. On 2026-12-06 it did not wait: the build read the old API, without `status`, while the Lambda was being updated, and published every retired price as current; a manual run fixed it. The build also refuses a project or unit type without a known `status` (`web/src/lib/projects.ts`), so an API older than the site stops it instead.
- **GitHub turns scheduled workflows off after 60 days without activity in a public repository.** The scraper commits nothing, so two months without pushes stop the daily rebuild; GitHub emails before, and one click turns it back on (Actions → deploy-web → Enable workflow).

### The corpus watch and its ingestion (SPEC 15c)

The watch (`regulation-watch.yml`) and the ingestion after a corpus change
(`regulations-ingest.yml`) are explained in `docs/regulations.md`. What they need, once:

1. **The bot's token, `WATCH_BOT_TOKEN`.**
   - Created from GitHub → Settings → Developer settings → Fine-grained tokens, as follows:
     - **Repository access:** only `afjaramillo97/sobreplano`.
     - **Permissions:** Contents read and write (the state branch and the wage branch), Issues
       read and write, Pull requests read and write; Metadata read comes with them.
     - **Expiration:** none. The owner chose a token without expiration on 2026-12-20, against
       GitHub's advice; the narrow scope above is what limits it.
   - Kept as a repository secret.
   - Why not the workflow's `GITHUB_TOKEN`: a PR opened with it does not trigger CI, and the wage
     PR needs CI.
   - **To rotate it** (if it leaks, or as a yearly habit): create the new one the same way,
     replace the secret, then revoke the old one. A revoked or invalid token makes the next run
     fail reading the issues, and GitHub mails the failure.
2. **The other secrets:** `CROMA_API_KEY` and `TAVILY_API_KEY` (above).
   - Without one of them its source fails in every run and, at the third run, opens a "fuente
     caída" issue.
   - Without `OPENAI_API_KEY` the run stops with exit code 2.
3. **The environment `corpus`.** GitHub → Settings → Environments → New environment `corpus`:
   - required reviewer: the owner;
   - deployment branches: `main` only.
   The apply job waits there.
4. **Terraform** (by hand, `terraform plan` then `apply`, like every change in `infra/`):
   - the maintenance Lambda reads `OPENAI_API_KEY` from SSM, for the embeddings of `--apply`;
   - the deploy role trusts the subject `environment:corpus` too;
   - the deploy role may invoke the maintenance Lambda, and only that one.
   Apply it before merging the code that invokes the Lambda.

The state lives on the `regulation-watch` branch, created by the first run. Do not protect it:
the bot pushes `state.json` there every run. Deleting it is a fresh start:
- every page and source keeps a new baseline;
- the next run reads a week back;
- issues are not repeated, because their markers are still on GitHub.

Running the ingestion in the cloud by hand, from an SSO session (`scripts/aws-sso.sh`):

```bash
aws lambda invoke --function-name sobreplano-maintenance --cli-binary-format raw-in-base64-out \
  --cli-read-timeout 900 --payload '{"task": "ingest_regulations", "apply": false}' /tmp/plan.json
jq -r '.exit_code, .lines[]' /tmp/plan.json
```

`"apply": true` writes. The scheduler's daily event has no `task`, so it still runs the cleanups.

### Rotating the origin secret

The secret is in two places that must agree: the Worker and SSM. In this order:

1. `openssl rand -base64 32` into `ORIGIN_SECRET` in `.env.cloud`.
2. `scripts/sync-ssm-secrets.sh` (SSM), then the Worker's secret (`wrangler secret bulk` as above, with the new value only).
3. Restart the API so it reads SSM again: run `deploy-api.yml` by hand. Until it finishes, warm Lambda instances still expect the old secret and answer `403` to the Worker: a few minutes of errors on `/api`, the site itself keeps working.

If the function URL leaks, nothing needs to change: without the secret it answers `403` to everything. If the secret leaks, rotate it: meanwhile whoever has it can choose their own IP, and the daily limits and the advisor's budget are the ceiling.

### Rolling back

- **Site:** `pnpm --dir web exec wrangler rollback` (choose the previous version), or re-run an older green `deploy-web.yml`.
- **API:** point the function at the previous image, which ECR keeps (last 5 per prefix):
  ```bash
  aws ecr describe-images --repository-name sobreplano-api \
    --query 'reverse(sort_by(imageDetails,&imagePushedAt))[].[imageTags[0],imageDigest]' --output text
  aws lambda update-function-code --function-name sobreplano-api --image-uri "<repo>@<digest>"
  ```
  The same for `sobreplano-maintenance` with a `maintenance-` image.

### Taking down a developer's media (SPEC 14)

`/constructoras/` and the terms (item 10) promise that a developer who asks at `contacto@` stops
seeing its images, tours and videos on the site **within 48 hours**. Nothing is copied, so there is
nothing to delete: switch them off and rebuild.

1. In the Supabase dashboard (SQL editor of the production project), with the developer's slug:
   ```sql
   UPDATE developers SET media_allowed = false WHERE slug = 'constructora-capital';
   ```
   From then on the API returns no media for its projects; the scraper keeps storing the URLs,
   so turning them back on needs no new run.
2. Rebuild the site, which holds the media in its pages: `gh workflow run deploy-web.yml --ref main`
   (or Actions → deploy-web → Run workflow). Until it finishes, yesterday's pages still show them.
3. Check that the API returns none, and that a project page of the developer shows our drawing:
   ```bash
   curl -s 'https://viviendasobreplano.com/api/projects?limit=50' \
     | jq '[.items[] | select(.developer.slug == "constructora-capital")
            | (.media | length) + ([.cover_image_url, .unit_types[].floor_plan, .unit_types[].tour_url]
            | map(select(. != null)) | length)] | add'   # 0
   ```
   With more than 50 projects, repeat with `offset=50`.
4. Answer the developer from the inbox, saying it is done.

To show them again, when the developer agrees: the same `UPDATE` with `true`, then step 2.

### Checks

```bash
curl -s https://viviendasobreplano.com/api/health                      # {"status":"ok","database":"ok"}
curl -sI https://viviendasobreplano.com/ | grep -iE 'content-security|nosniff|referrer|permissions|strict-transport'
curl -sI https://viviendasobreplano.com/api/health | grep -i '^x-amz'      # nothing (SPEC 13)
curl -sI https://www.viviendasobreplano.com/proyectos/ | grep -iE '^HTTP|^location'   # 301 to the apex, same path
aws logs tail /aws/lambda/sobreplano-api --since 1h
aws logs tail /aws/lambda/sobreplano-maintenance --since 1d             # "maintenance rate_limit_windows_deleted=… conversations_deleted=…"
pnpm --dir web exec wrangler tail sobreplano                            # live Worker logs
```

Measured on 2026-12-01: `/api/health` warm in 0.3 to 0.9 s (a new connection to the pooler per request, `NullPool`). The **first cold start took 15.8 s**: the process was not ready within Lambda's 10 s init phase (`Init Duration: 9999.77 ms`), so Lambda restarted it inside the invocation. It included pulling the image: the next cold starts (2026-12-02) took about 4 s. Advisor turns took 3.7 to 31 s, mostly the model. Notes and options in `docs/backlog.md`.

A turn slower than 60 s ends with an `error` event, not a cut: tested on 2026-12-01 through `wrangler dev` with a fake agent that never answers, the client got the `step`, a `: ping` every 15 s, and at 60 s `event: error` with `{"status":503,"detail":"advisor could not answer"}`.

### The owner's reports by email (SPEC 16)

The maintenance Lambda also runs `{"task": "catalog_health"}` on Mondays at 7:47 (schedules in
`report_schedules`, `infra/variables.tf`). It emails what to look at in the catalog: projects still
listed without a price on 2 or more runs, changes of sale status or VIS since the last report,
galleries that lost more than half their photos, VIS projects over the cap, missing locations and
rooms. With nothing to tell it says "Sin novedades". It publishes the count as the metric
`Sobreplano/CatalogAnomalies` (embedded metric format, no permission needed).

- **Addresses:** from `informes@viviendasobreplano.com` (the SES domain identity; nobody reads its
  replies) to `REPORT_EMAIL_TO`, which Terraform sets to `alert_email`. While SES is in the sandbox
  that address must be a verified identity.
- **By hand:** `uv run --env-file .env.cloud python -m sobreplano.interface.cli.catalog_health` prints
  the report and saves nothing; `--send` emails it and keeps the snapshot.
- **If it fails**, `sobreplano-maintenance-errors` fires. The snapshot is saved after the email, so a
  retry compares with the same week.

**The developers' monthly reports.** `{"task": "developer_report"}`, on day 1 at 7:17, takes the month
before. For each developer it stores `{YYYY-MM}/{slug}.html` and `.csv` in the private reports bucket
(`REPORT_STORE`, `infra/storage.tf`) and sends one email with the HTML files attached, ready to forward.

- **Another month:** invoke the Lambda with `{"task": "developer_report", "month": "2027-01"}`. It
  replaces that month's files.
- **From a laptop:** `uv run --env-file .env.cloud python -m
  sobreplano.interface.cli.report_developer_clicks --developer constructora-capital --month 2027-01`
  writes to `data/reports/` and prints the email; `--send` sends it.
- "Clics hacia la constructora" are `site`, `whatsapp` and `tour`: the ones that leave for the
  developer. A plan or a video opens on our page.

### Rolling out SPEC 16 (with the owner's OK for each step)

1. Migrate the cloud to `0015`, outside 5:45–6:45. The running code ignores the new columns and tables.
2. `terraform apply`: the reports bucket, the two schedules, the SES and S3 permissions, and the
   variables of the maintenance Lambda. The schedules only work with the new image, so do it close to
   the merge.
3. Merge: the scraper, the API and the site deploy. The new prompt extracts every page again once
   (about 0.01 USD).
4. After the next scraper run, check the statuses, then ask for a report by hand of each kind.

### Alarms

| Alarm | When |
| --- | --- |
| `sobreplano-api-rate-limited` | More than 100 `rate_limited` log lines in 15 minutes |
| `sobreplano-api-errors`, `sobreplano-maintenance-errors` | Any Lambda error in an hour (a crash, a timeout, a failed cleanup, an alert that did not leave). A `500` from FastAPI is a response, not a Lambda error |
| `sobreplano-api-throttles`, `sobreplano-maintenance-throttles` | Any invocation refused because the reserved concurrency (10 and 2) was full |
| `sobreplano-ses-sends` | 100 emails or more in an hour, without the alerts |
| `sobreplano-ses-complaints` | Any email of ours marked as spam |

To test the `429` alarm, lower its threshold and put it back:

```bash
terraform -chdir=infra apply -var rate_limited_alarm_threshold=1   # then 12 quick requests to one project
terraform -chdir=infra apply                                       # back to 100
```
