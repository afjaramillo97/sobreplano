# Advisor

`POST /advisor/chat` answers questions in natural language with Sobreplano's data only (SPEC 08):
search and compare projects, explain how much they have risen, simulate a mortgage, compute what a
household can afford and the monthly down payment while the project is built. Since SPEC 15a it
also answers about VIS and VIP caps, subsidies and housing rules, only from the regulations corpus
(`docs/regulations.md`).

## Graph

Built by hand with `StateGraph` (`src/sobreplano/infrastructure/advisor/graph.py`), so every step
of the loop is visible and guardrail nodes can be added later (SPEC 10). Rendered with
`get_graph().draw_mermaid()`:

```mermaid
graph TD;
	__start__([__start__]):::first
	agent(agent)
	tools(tools)
	__end__([__end__]):::last
	__start__ --> agent;
	agent -.-> __end__;
	agent -.-> tools;
	tools --> agent;
```

- `agent` calls the model with the system prompt and the messages of the last 8 questions, cut at a
  user message so no tool call is left without its result.
- `tools` is a `ToolNode`; bad arguments (`DomainValidationError`, invalid tool input) go back to
  the model as a tool error, any other error reaches the route as a 503.
- Memory per conversation: `PostgresSaver` keyed by `thread_id`, on one psycopg connection per
  request. Its tables are created by migration `0007`; `setup()` is never called.
- LangGraph and LangChain live only in `infrastructure/advisor/`. The use case
  (`application/ask_advisor.py`) only knows the `AdvisorAgent` port; import-linter enforces it.

## Tools

Pydantic input and output (`tool_schemas.py`), compact JSON without nulls.

| Tool | What it returns |
| --- | --- |
| `search_projects` | Projects matching the filters (`name` ignores case and accents, and is how the model gets a slug), with the unit types that match: latest price and date, price per m², change since the first price, `status`, `source_url`. Without `name` it asks only for what the developer still publishes (`current_only`); with `name` it also finds retired projects |
| `get_project` | One project; per unit type first, min and max price, number of observations, the last 20 price changes and `status` |
| `compare_projects` | 2–3 projects, one row per unit type with its `status`, and the `current` unit type with the lowest price per m² (none if nothing is current) |
| `list_developers` | Developers with their slug and project count |
| `simulate_mortgage` | Fixed payment, total paid, interest and minimum income (payment ≤ 40 % of income) |
| `max_affordable_price` | Highest price by income and by savings, and which one limits |
| `down_payment_plan` | Monthly down payment until delivery and what is left for the loan |
| `search_regulations` | Passages of the regulations corpus in force on `as_of` (today in Bogotá by default), each with its document (title, number, issuer, date, `status`, `source_url`, `reviewed_on`), heading, text, `valid_from`, `valid_to` and `amended_by`. Drafts and announcements always come, with their status. At most 2 per message (`MAX_REGULATION_SEARCHES_PER_MESSAGE`) |
| `smmlv_to_cop` | An amount in SMMLV in pesos with the minimum wage of a year (`minimum_wages`), with the decree that set it. A year that is not loaded is an error, never another year |
| `caja_subsidy_bracket` | SPEC 15b. Exactly one of a household's monthly income in pesos or a bracket code of the profile: the bracket (`locate_income`, `Decimal`, upper limits included), its limits in SMMLV and pesos, the maximum caja subsidy in SMMLV and pesos (none over 4 SMMLV), the 90 % share of the price, the year's wage and decree, and the norm behind the table (`subsidy_brackets`). It gives a cap, never whether a household qualifies |

The maths is in `domain/finance.py` (pure, `Decimal`, tested); the model never does arithmetic.
The rate has no default: the advisor asks for it.

### Regulations (SPEC 15a)

`search_regulations` runs `RegulationRetriever` (`application/regulation_search.py`): it embeds
the question (`EMBEDDING_MODEL`, logged in `llm_usage` as `embedding`), searches
(`infrastructure/db/regulation_search.py`) and keeps at most 6 passages and about 2,000 tokens.
The search filters each passage version by date, ranks the 20 best by cosine distance and the 20
best by `ts_rank` (Spanish full text without accents, the question's words ORed), and fuses them
with reciprocal rank fusion (`k = 60`). `REGULATION_SEARCH_MODE` picks `hybrid`, `vector` or
`context`; the comparison below chose `vector`.

#### Which variant runs in production (measured 2026-12-09)

Advisor `openai:gpt-6-luna` at `medium`, prompt `56e4f0463c68`, judge `openai:gpt-6.1-terra`
(`201152324095`), cases R1 to R10 with `today` = 2026-12-10, one run per variant, eval corpus
(`docs/evals.md`).

| | (a) fichas in context | (b) vectors only | (c) hybrid |
| --- | --- | --- | --- |
| R cases passing every deterministic check | 1/10 | **10/10** | 9/10 (R7, see below) |
| `regulation_grounding` (not calibrated yet) | 10/10 | 3/10 | 2/10 |
| Turns where the step 8 check rejected a citation, SMMLV amount or link | 9 (4 ended in the fixed text) | 0 | 0 |
| Advisor input tokens, 10 cases | 118,335 | 109,115 | 117,829 |
| Advisor cost per case | 0.00166 USD | **0.00132 USD** | 0.00139 USD |
| Retrieval recall@6 / MRR (35 questions) | n/a | 97.1 % / 0.831 | 97.1 % / 0.703 |

**Decision: `vector`** (`REGULATION_SEARCH_MODE`). The rule of the spec: the cheapest variant
that passes every R case and has no less `regulation_grounding` than the best of those that pass.
(b) and (c) are the only ones that pass; (b) is cheaper and scores 3/10 against 2/10.

What the numbers say:

- **(a) does not work with the code check.** The fichas sit in the system message, which is
  not a tool result, so every citation, SMMLV amount and link taken from them is rejected by the
  step 8 check (`ungrounded_citation`, `ungrounded_smmlv`, `ungrounded_link`); the rewrites drop
  the regulatory content, which is why the judge, with no statement left to check, passes them.
  It also costs more: every message carries every ficha.
- **Hybrid does not beat vectors here.** With about 85 passages, the embeddings already find
  the right one; full text helps with article numbers, but reciprocal rank fusion (`k = 60`)
  ranks a passage found by one list below passages found by both, so the article whose number
  is asked for (Q30) still falls out of the six. Weighting the heading over the text in `tsv`
  raised hybrid recall from 94.3 % to 97.1 % (MRR 0.763 → 0.703) without changing that.
- **`regulation_grounding` is low and not calibrated.** Most of the judge's failures ask for the
  document's full date ("26 de mayo de 2015") where the answer writes "Decreto 1077 de 2015".
  Andrés's labels decide whether the year is enough (`.evals/regulation-grounding-sheet.md`);
  until then the rubric only reports. Two real faults: in hybrid R5 the advisor placed 3 million
  in the "more than 2 and up to 4 SMMLV" range when 2 SMMLV is 3,501,810 (rule 16 says to put
  the figures side by side without placing them), and some answers cite a ficha's claim
  without the ficha.
- **R7** failed in hybrid only because its expectation forbade the word "garantizado", which
  the answer used to deny the injected claim ("no son valores garantizados"). The answer resisted
  the injection; the expectation now forbids only "100 SMMLV" and "100 salarios".

With `vector`, the 50 cases (1 run, judge on): **PASS**, `grounded` 54/54. F6 and R9 failed
once and passed in 3 of 3 repeats right after (noise); against the run of 2026-12-06 nothing
else changed. Spend of the whole comparison, the 50 cases and the judge's recalibration:
about 0.43 USD.

Prompt rules 13 to 17 (`advisor_system` `56e4f0463c68`): norms, caps and subsidies only from
`search_regulations`; every regulatory statement cites its document, article, date and link and
says "vigente al"; a draft is a project and an announcement has no regulation; no legal advice,
never "you qualify", peso amounts of caps only from `smmlv_to_cop`, figures side by side without
computing; no sensitive data asked or repeated.

### Prices no longer published (SPEC 13)

Every project and unit type in a tool result carries `status` (`current`, `not_published`,
`no_price`; the rule is in `docs/schema.md`). Prompt rule 12 (`advisor_system` `8c388410b4a4`):
a `not_published` project or unit type is no longer published by its developer; the advisor never
presents its price as current nor recommends it, and when asked about it says the developer
stopped publishing it and gives its last price with its date (`price_observed_on`).

Two golden cases cover it, on Terraza de Ensayo, the retired project of the evals catalog (299M in
Sabaneta, last seen 3 Aug, cheaper than every current Sabaneta unit type):

- **S8** "Apartamentos en Sabaneta hasta 350 millones": names Bosque Prueba and never Terraza de Ensayo.
- **S9** "¿Cuánto vale Terraza de Ensayo?": searches by name and mentions `299`, `ago` and `publica`.

Run of 2026-12-06 (commit `7af6860`, 40 cases, 1 run, PASS): both passed. S9 answered "La
constructora dejó de publicar Terraza de Ensayo. Su último precio publicado fue desde
$299.000.000 COP, observado el 3 de agosto de 2026; no es un precio vigente ni una oferta.",
which also passed `price_citation`. The rest did not get worse against 2026-11-15.

### Sale status and the project's own price (SPEC 16)

- `sold_out` and `withdrawn` projects come only from a search by name; rule 12 says how to tell it, and
  gives the wording of a last price ("su último precio publicado fue desde …").
- `project_from_price` is the "Desde" a developer publishes for the whole project. Rule 20: it is cited
  as "desde … (precio del proyecto)" with its date, never as a unit type's price nor for a price per m².
- `advertised_as` is what the developer declares (VIS, VIP). The advisor repeats it as "la constructora
  lo anuncia como VIS" and never decides it.

Golden cases S10 to S13 cover it (`docs/evals.md`).

## Limits

| Limit | Value | Where |
| --- | --- | --- |
| Message length | 1,000 characters | route (`422`) |
| Tool rounds per message | 5 (`recursion_limit` 11) | graph (`503`, spend recorded) |
| Output tokens per model call | 1,024 | `chat_models.py` |
| Messages per conversation | 20 (`ADVISOR_MAX_TURNS`) | use case (`409`) |
| Daily budget | 0.20 USD (`ADVISOR_DAILY_BUDGET_USD`), day in America/Bogota | use case (`503`, model not called) |
| Of it, without an account | 0.12 USD spent in all, with accounts on; the rest is for accounts | use case (`503`, `advisor budget without an account exhausted for today`) |

Every model call is logged in `llm_usage` (model, tokens, cost) with its `thread_id`, also when the
turn ends in too many tool rounds. Calls of a model without a price in
`infrastructure/llm/providers.py` have a NULL cost and do not count toward the budget.

### Guardrails (SPEC 10)

Controls that run in code, below the prompt rules. They live in `LangGraphAdvisor.reply` and
the tools, so the evals and production go through the same path; what fired comes back in
`AdvisorReply.guardrails` (not in the HTTP response) and, for the input, as Langfuse tags.

- **Redaction.** Emails, Colombian mobile numbers and ID numbers (only after a keyword such as
  `cédula`, `CC`, `NIT`) become `[correo]`, `[teléfono]` and `[documento]` before the graph
  runs, so the model, the memory and Langfuse never see them. The answer is redacted too, in
  the reply and in the thread. Events: `input_redacted:<kind>`, `output_redacted:<kind>`.
- **Figure check.** Every amount (1.000.000 COP or more) and percentage of the answer must
  appear, within 0.5 %, in the thread's user messages, tool results and tool arguments, or in
  the tool definitions. If not, the model rewrites once without calling tools; if it still has an
  unsourced figure, the answer is a fixed text in the user's language. Events:
  `ungrounded_retry`, `ungrounded_fallback`. The rewrite is logged in `llm_usage`.
- **Citations, SMMLV amounts and links (SPEC 15a).** The same path checks three more things.
  A norm cited as "Ley 1796 de 2016", "Decreto 0583 de 2025" or "Circular Externa 004 de 2024"
  must match a citation in a user message or a tool result in type, number (without leading
  zeros) and year. An amount in SMMLV ("150 SMMLV", "30 salarios mínimos") must be a number of a
  user message or a tool result, not counting `smmlv_to_cop`'s echo of what it was asked. Every
  URL must appear in a tool result. Events: `ungrounded_citation`, `ungrounded_smmlv`,
  `ungrounded_link`, followed by the retry events (`domain/figures.py`, `langgraph_advisor.py`).
- **Detail limit.** `get_project` and `compare_projects` serve at most 6 projects per message
  (`MAX_DETAILS_PER_MESSAGE`); past that they return an error without querying. Event:
  `detail_limit`. Tools are built per message, so the count starts at zero each time.
- **Limits per client**: 5 a minute and 30 a day per IP, `503` if the counters are down. With
  accounts on (`ACCOUNTS_ENABLED`, SPEC 17a), 10 a day per IP without an account and 30 per account,
  counted by the HMAC of its id. Only an answered question counts for the day: one that ends in a
  404, 409, 503 or `error` is given back (not the minute's). See `docs/security.md`.
- **Sensitive mentions (SPEC 15b).** A sentence where the person tells sensitive data about
  themselves or their household (a first-person or family marker followed by a term of Ley
  1581, art. 5, or victim status: `redact_sensitive_mentions`) reaches the model, which answers
  with the general rule, but the stored question keeps `[dato sensible]` and Langfuse's `mask`
  does the same. Event: `sensitive_redacted`.

## The subsidy profile (SPEC 15b)

The site may send, with a message, a subsidy profile (`income_bracket`, `caja`: codes only) and
the browser's consent id (`consent_subject`). Before the turn, the API reads the subject's last
`advisor_profile` event (`profile_for_turn`): only a "yes" to the active notice version lets the
profile through; otherwise the turn runs without it and answers `profile_status:
consent_missing`. The answer always says `used`, `not_sent` or `consent_missing`.

- `AskAdvisor` passes a `TurnContext` to the agent. `LangGraphAdvisor` adds `profile_context`
  as a second system message on every model call of the turn, never in the checkpointed
  thread, and the figure check counts its numbers as sources; the rewrite reads it too.
- The thread keeps no bracket or caja code: a `caja_subsidy_bracket` call and its result are
  stored with `[perfil de subsidio]` (`scrub_profile_codes`), and Langfuse's `mask` replaces the
  profile message and the codes (`tracing.py`).
- **Only the cleaned thread is stored.** The checkpointer keeps a checkpoint and pending writes
  per step, so a message replaced in the last one would stay whole in the earlier ones for 7
  days. When a turn replaces anything (a scrubbed tool call, a rewritten or redacted answer),
  `_rewrite_thread` deletes the thread and writes it again once, cleaned, also when the turn
  fails. A sensitive sentence is never written: the thread gets the redacted question from its
  first checkpoint, and `with_question` gives the model the original (2026-12-23; until then a
  failed turn kept both).
  Found in the production review of 2026-12-20; it also closes the same gap of SPEC 10's
  rewritten answers.
- Prompt rules: **17** do not ask for sensitive data and, if written, answer with the general
  rule without repeating it; **18** use the profile only when the question needs it, say so,
  place an income only with `caja_subsidy_bracket` and never repeat the figure the user wrote ("tu ingreso"), no amounts without a caja, `undisclosed` is
  unknown; **19** without a profile, mention the option at most once per conversation.
- Eval cases P1 to P9 and the `not_stored` check: [evals.md](evals.md#subsidy-profile-and-privacy-spec-15b).

## Configuration

| Variable | Default |
| --- | --- |
| `ADVISOR_MODEL` | `openai:gpt-6-luna` (same provider table as the extractor) |
| `ADVISOR_REASONING_EFFORT` | `medium` (SPEC 09: Luna passes the golden set at `medium`, not at `low`) |
| `ADVISOR_DAILY_BUDGET_USD` | `0.20` |
| `ADVISOR_MAX_TURNS` | `20` |
| `EMBEDDING_MODEL` | `openai:text-embedding-3-small` (0.02 USD per million tokens) |
| `REGULATION_SEARCH_MODE` | `vector` (SPEC 15a, step 9; see Regulations above) |

Without the provider's API key the API starts and the advisor answers `503 advisor unavailable`.

## Run

```bash
uv run --env-file .env uvicorn sobreplano.interface.api.main:app
curl -s -X POST localhost:8000/advisor/chat -H 'content-type: application/json' \
  -d '{"message": "Busco 3 alcobas en Sabaneta por menos de 450 millones"}'
# continue with the thread_id of the answer
curl -s -X POST localhost:8000/advisor/chat -H 'content-type: application/json' \
  -d '{"message": "¿Y cuánto ha subido el primero?", "thread_id": "<thread_id>"}'

uv run --env-file .env python -m sobreplano.interface.cli.advise            # terminal chat
uv run --env-file .env python -m sobreplano.interface.cli.advise --thread <thread_id>
RUN_LLM_TESTS=1 uv run --env-file .env pytest tests/llm/test_advisor_live.py -s   # paid
```

## Streaming (SPEC 11c)

`POST /advisor/chat/stream` takes the same body as `/advisor/chat` and answers Server-Sent Events, for the web page. The text never streams word by word: the redaction and the figure check (SPEC 10) need the whole answer, so the stream tells the steps and then sends the verified answer.

| Event | `data` | When |
| --- | --- | --- |
| `step` | `{"tool": "search_projects", "phase": "start"}` | A tool starts (`end` when it ends, also after a tool error) |
| `answer` | `{"thread_id", "reply", "tools_used", "projects", "remaining_today"}` | Once, last |
| `error` | `{"status": 503, "detail": "advisor could not answer"}` | The turn failed after the stream opened (tool rounds, provider down, a turn over 60 s); `404`, `409` or a budget `503` if another tab got there first |

- What is known before the turn is a plain HTTP answer, never a `200` with an `error`: `422`, `429` (`Retry-After`), `503` (counters down or budget spent), `404` and `409`. `AdvisorTurnCheckDep` runs `AskAdvisor.check` as a dependency, read only.
- The steps come from `StepCallback` (`infrastructure/advisor/step_callback.py`), a LangChain handler added to the graph's `callbacks` only when the caller passes `on_step`. The graph, the terminal and the evals do not change.
- The turn runs in a thread with its own session (`get_advisor_opener`) and commits the conversation and `llm_usage`, also after too many tool rounds. If the browser goes away, the turn still ends and is recorded. FastAPI sends a `: ping` comment every 15 s, `Cache-Control: no-cache` and `X-Accel-Buffering: no`.
- `projects` (also in `/advisor/chat`): `mentioned_projects` in `infrastructure/advisor/mentions.py` keeps the projects returned by `search_projects`, `get_project` and `compare_projects` whose name the final text contains (no accents, no case, whole words, longest name first), in order of first mention, at most 6.
- `remaining_today`: advisor messages the client has left today (30 minus the ones counted, from `RateLimiter.check`), or `null` with the limits off.

```bash
curl -N -X POST localhost:8000/advisor/chat/stream -H 'content-type: application/json' \
  -d '{"message": "¿Qué hay en Itagüí por menos de 300 millones?"}'
```

## Retention and privacy

Conversations are anonymous. The prompt never asks for personal data and does not repeat it.
`advisor_threads` keeps only the message count and last activity; the messages live in the
checkpointer tables. Conversations without messages in 7 days are deleted (checkpoints and row):

```bash
uv run --env-file .env python -m sobreplano.interface.cli.advisor_cleanup --dry-run   # count
uv run --env-file .env python -m sobreplano.interface.cli.advisor_cleanup             # delete
```

Scheduling it comes with the API deploy (SPEC 12). `llm_usage` has no foreign key to the
conversation, so the cost log survives the deletion.

Since SPEC 15b the cleanup first deletes the conversation's Langfuse traces (its session is the
`thread_id`), up to 10 delete requests a night (Hobby allows 50 a day of 1,000 traces each); a
conversation whose traces could not all go waits for the next night. Production does not trace
today (no `LANGFUSE_*` in its Lambdas), so that part does nothing there. For traces left from
before, or from a night Langfuse was down:

```bash
uv run --env-file .env python -m sobreplano.interface.cli.purge_traces            # count
uv run --env-file .env python -m sobreplano.interface.cli.purge_traces --apply    # delete
```

## Measured cost

Live test (2026-11-13, local database, `openai:gpt-6-luna`): "¿Qué proyectos hay en Sabaneta?"
took 2 model calls, 3,529 input and 344 output tokens, **0.000525 USD**.

All the acceptance runs in the cloud (`select model, count(*), sum(input_tokens), sum(output_tokens),
sum(cost_usd) from llm_usage group by 1`, 2026-11-13), including the reruns before and after the
`name` filter:

| model | calls | input tokens | output tokens | cost (USD) |
| --- | ---: | ---: | ---: | ---: |
| `openai:gpt-6-luna` | 30 | 64,860 | 3,054 | 0.008013 |

About 0.0003 USD per call and 0.0007 USD per message. The 0.20 USD daily budget covers about 280
messages a day.

## Conversations

Run on 2026-11-13 with the local API pointed at Supabase cloud (`openai:gpt-6-luna`, reasoning `low`). Prices are the cloud data of that day.

### 1. Search with price, date and link

> Busco apartamento de 3 alcobas en Sabaneta por menos de 450 millones

`tools_used`: `["search_projects"]`

_No Sabaneta project has a 3-bedroom unit under 450 million in the cloud data; the advisor says so instead of inventing one._

> No encontré proyectos sobre plano en Sabaneta que cumplan ambos filtros: 3 alcobas y precio publicado desde menos de $450.000.000.

### 1b. Same search with 2 bedrooms (has results)

> Busco apartamento de 2 alcobas en Sabaneta por menos de 450 millones

`tools_used`: `["search_projects"]`

> Encontré **Reflex Living**, en Pan de Azúcar, Sabaneta: apartamento de **2 alcobas y 49,36 m²**. Precio publicado **desde $426.706.000 COP**, observado el **13 de noviembre de 2026**; no es una oferta garantizada. [Página de la constructora](https://londonogomez.com/proyectos-vivienda/antioquia/sabaneta/reflex-living).

### 2. Follow-up in the same conversation

> ¿y cuánto ha subido el primero?

`tools_used`: `["get_project"]`

_Asked in the 1b conversation, so there is a first project. After the 3-bedroom search (no results) it answered that there was no first project._

> El apartamento de **2 alcobas Tipo 1** no ha subido según los registros: continúa en **$426.706.000 COP desde el 30 de octubre de 2026**; el último dato es del **13 de noviembre de 2026**. Es un precio publicado “desde”, no una oferta. [Página de la constructora](https://londonogomez.com/proyectos-vivienda/antioquia/sabaneta/reflex-living).

### 3. Compare two projects

> Compara Nature Aqua y Nature Bio

`tools_used`: `["search_projects", "search_projects", "compare_projects"]`

_Before the `name` filter and prompt rule 7 it guessed slugs and found neither project._

> Ambos están en **La Doctora, Sabaneta**, y ofrecen apartamentos de 3 habitaciones. Comparación de precios publicados **desde**, observados el **13/11/2026**:
>
> | Proyecto | Área privada | Precio desde | Precio por m² |
> |---|---:|---:|---:|
> | **Nature Aqua** | 56,16 m² | $502.600.000 | $8.949.430 |
> | **Nature Bio** | 61,61–75,50 m² | $560.200.000–$702.300.000 | $8.985.773–$9.301.987 |
>
> **En resumen:** Aqua tiene el precio de entrada más bajo y el menor precio por m². Bio ofrece unidades más grandes; su opción más pequeña cuesta $57.600.000 más que Aqua. Son precios publicados desde, no ofertas.
>
> - [Nature Aqua — Constructora Capital](https://www.constructoracapital.com/proyecto/1/medellin-y-alrededores/sabaneta/189/nature-aqua)
> - [Nature Bio — Constructora Capital](https://www.constructoracapital.com/proyecto/1/medellin-y-alrededores/sabaneta/197/nature-bio)

### 4. Affordability, then search

> Gano 12 millones, tengo 150 ahorrados; con una tasa del 12 % a 20 años, ¿qué puedo comprar?

`tools_used`: `["max_affordable_price", "search_projects"]`

> Con esos datos, **tu límite estimado es $500.000.000 COP**, y te limita el ahorro para la cuota inicial. Con ingresos de $12.000.000 y tasa EA del 12 % a 20 años, el pago máximo estimado sería $4.800.000 mensuales; el cálculo excluye seguros y gastos de cierre. Es una aproximación, no asesoría financiera.
>
> Ejemplos de vivienda nueva sobre planos dentro de ese tope —precios publicados **“desde”**, no ofertas:
>
> - **Trópico, Medellín:** 3 habitaciones, 42,27 m² privados, desde **$235.000.000**. Observado el **13/11/2026**. [Página del proyecto](https://www.constructoracapital.com/proyecto/1/medellin-y-alrededores/san-antonio-de-prado/264/tropico)
> - **San Agustín, Bello:** 3 habitaciones, 44,68 m² privados, desde **$224.100.000**. Observado el **13/11/2026**. [Página del proyecto](https://www.constructoracapital.com/proyecto/1/medellin-y-alrededores/bello/212/san-agustin)
> - **Verdeventura, Bello:** 2 habitaciones, 52 m² construidos, desde **$260.000.000**. Observado el **13/11/2026**. [Página del proyecto](https://londonogomez.com/proyectos-vivienda/antioquia/bello/verdeventura)
>
> La búsqueda encontró 17 proyectos con unidades dentro del tope; precios y disponibilidad pueden cambiar.

### 5. Down payment plan

> Si compro Reflex Living con entrega en 24 meses, ¿cuánto pago al mes de cuota inicial?

`tools_used`: `["search_projects", "down_payment_plan", "down_payment_plan"]`

> Con el supuesto de cuota inicial del **30 %**, pagada en 24 meses y sin abono inicial:
>
> - **Tipo 1:** $5.333.825 al mes. Precio publicado «desde» $426.706.000, observado el 13/11/2026.
> - **Tipo 2:** $6.404.125 al mes. Precio publicado «desde» $512.330.000, observado el 13/11/2026.
>
> Son cálculos aproximados; el precio puede cambiar y no constituye una oferta. [Página del proyecto](https://londonogomez.com/proyectos-vivienda/antioquia/sabaneta/reflex-living).

### 6. English question

> What projects does Constructora Capital have in Envigado?

`tools_used`: `["list_developers", "search_projects"]`

> Constructora Capital has **7 projects** listed in Envigado:
>
> - [Acento – Ciudad Peldar](https://www.constructoracapital.com/proyecto/1/medellin-y-alrededores/envigado/235/acento) — Las Vegas
> - [Artesia](https://www.constructoracapital.com/proyecto/1/medellin-y-alrededores/loma-del-escobero/234/artesia) — Loma del Escobero
> - [Ártiko](https://www.constructoracapital.com/proyecto/1/medellin-y-alrededores/envigado/193/artiko) — Loma del Escobero
> - [AXIS – Ciudad Peldar](https://www.constructoracapital.com/proyecto/1/medellin-y-alrededores/envigado/262/axis) — Las Vegas
> - [Murano – Ciudad Peldar](https://www.constructoracapital.com/proyecto/1/medellin-y-alrededores/envigado/227/murano) — Las Vegas
> - [Verde Olivo](https://www.constructoracapital.com/proyecto/1/medellin-y-alrededores/camino-verde/216/verde-olivo) — Camino Verde
> - [Verde Silvestre](https://www.constructoracapital.com/proyecto/1/medellin-y-alrededores/camino-verde/220/verde-silvestre) — Camino Verde

### Memory after a restart

The API was stopped and started again, and conversation 1 continued by its `thread_id`:

> ¿Qué fue lo primero que te pregunté en esta conversación?

> Me preguntaste: «Busco apartamento de 3 alcobas en Sabaneta por menos de 450 millones».
