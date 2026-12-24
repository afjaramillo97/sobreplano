# Data protection (SPEC 15b)

Internal manual of how Sobreplano processes personal data under Ley 1581 de 2012 and Decreto 1377
de 2013 (compiled in Decreto 1074 de 2015). The public texts are in `legal/` and their rules in
[`legal/README.md`](../legal/README.md); this file is what the controller needs to keep them true.
Threats and controls are in [security.md](security.md); the terms of use, which point to the
policy in item 6, in [terms-of-use.md](terms-of-use.md).

- **Controller (Responsable):** Andrés Felipe Jaramillo Rueda, an individual, Itagüí (Antioquia).
  Contact for data requests: `datos@viviendasobreplano.com`, never the personal mailbox.
- **Policy:** `legal/policy/v3.es.md` (governs) and `v3.en.md`, published at `/privacidad/` and
  `/privacidad/v3/`, in force since 2026-12-23 (SPEC 17a: it adds the account and changes no earlier
  purpose, so the subsidy profile's permission is not asked again). v1, of 2026-12-20, and v2, of
  2026-12-22 (SPEC 16, the counts of views and clicks), stay at `/privacidad/v1/` and `/privacidad/v2/`.
  The site shows the version whose date has come and announces the next one in the footer for the 3
  days before (section 12). v3 had no such notice: there were no accounts, and the site had not been
  advertised yet (owner's decision).
  Reviewed by the owner, not by a lawyer: the lawyer's changes come out as the next version and ask for the permission again (see "Questions for the lawyer"
  in `specs/15b-subsidy-profile-and-privacy.md`).
- **Notices:** `legal/notices/advisor_profile/v1.*.md` (the permission, hashed into every consent
  event), `legal/notices/account/v1.*.md` (the last screen of the sign-up, hashed too) and
  `legal/notices/advisor_chat/v1.*.md` (the line under the advisor's message box).

## Processors (encargados)

| Provider | What it processes | Where | Terms checked |
| --- | --- | --- | --- |
| OpenAI | The advisor's messages and, with the permission, the subsidy profile | United States | API data is not used for training; abuse-monitoring logs up to 30 days; zero data retention only on approval ([Your data](https://developers.openai.com/api/docs/guides/your-data)). The DPA is part of the Services Agreement ([DPA](https://openai.com/policies/data-processing-addendum/)) |
| Langfuse | Traces of the advisor's turns (quality and cost), masked | United States (`us.cloud.langfuse.com`) | Hobby plan: 30 days of access, **no automatic deletion**; the trace deletion API is available ([retention](https://langfuse.com/faq/all/data-access-vs-data-retention), [deletion](https://langfuse.com/docs/data-deletion)) |
| Supabase | Conversations (7 days), consent events, rate-limit keys; accounts: email, name, what Google gives, sessions, and its platform logs with emails and IPs | United States (`us-east-1`) | Platform logs: 24 hours on the Free plan ([pricing](https://supabase.com/pricing)) |
| Amazon Web Services | API and scraper Lambdas, CloudWatch logs, SES for replies, the sign-in codes and the alerts | United States (`us-east-1`) | |
| Cloudflare | The site, the Worker in front of the API, Turnstile, Email Routing | Global network, United States company | [Cloudflare cookies](https://developers.cloudflare.com/fundamentals/reference/policies-compliances/cloudflare-cookies/) |

Third parties the visitor's browser reaches directly, outside our processing: OpenFreeMap (map
tiles), the developers' sites (images), YouTube (only after a click) and Google (only when the sign-in
window opens; whoever uses its button signs in there). The policy says so.

**International transfers.** The United States is on the SIC's list of countries with an adequate
level of protection (Circular Externa 005 de 2017, Title V of the Circular Única). In 2026 the SIC
is updating that list (Brazil, Ecuador, Kenya, Panama and South Africa as candidates), with no sign
of removing the United States. Review it when the update is published.

**Names.** No legal text names a provider: the policy lists them by function and country, under
a transmission contract each (Decreto 1377, art. 24 num. 2 and art. 25), and says the names are
given on request at `datos@`. This table is the answer to that request. Decided on 2026-12-20,
before the policy was published; the lawyer is asked to confirm it.

**Changing a provider.** A new provider doing the same job, in an adequate country and within the
notices' retention, needs only an announcement on the site before the switch, and this table
updated. A change of country, retention or purpose needs a new version of the text that says it,
which asks for the permission again (`legal/README.md`, rule 6). In the code the model stays
behind its setting, as today.

**Contracts to keep on file** (art. 25), read on 2026-12-20. Keep a PDF of each version with the
date it was read; check them again before each policy version.

| Processor | Contract | How it binds | Processor, security, confidentiality | Gap |
| --- | --- | --- | --- | --- |
| OpenAI | [Data Processing Addendum](https://openai.com/policies/data-processing-addendum/), in force since 2026-01-01 | "Supplements and is incorporated into" the OpenAI Services Agreement; accepted by using the Services | Yes | None |
| Amazon Web Services | [AWS DPA](https://d1.awsstatic.com/legal/aws-dpa/aws-dpa.pdf) | "Supplements the AWS Customer Agreement" accepted with the account | Yes ("AWS will act as processor"; personnel bound to confidentiality; Security Standards) | None |
| Supabase | [Supabase DPA](https://supabase.com/legal/dpa) | "Forms part of" the Terms of Service; accepting them has the effect of signing | Yes (s. 2, 5, 8) | None |
| Cloudflare | [Customer DPA v6.4](https://www.cloudflare.com/cloudflare-customer-dpa/) | Incorporated by reference in the [Self-Serve Subscription Agreement](https://www.cloudflare.com/terms/), s. 6.1, **but only for personal data of European data subjects or under the CCPA** | Yes (cl. 3.1(c) and (d)) | Whether it covers Colombian data is for the lawyer (question 9). Cloudflare sees IPs and the routed email |
| Langfuse | [ClickHouse DPA](https://clickhouse.com/legal/agreements/data-processing-addendum), which names Langfuse Cloud (s. 6.1) | Not shown to be automatic: the general terms mention a DPA only "if executed between the parties" | Yes (s. 5.1) | Production does not trace, so Langfuse only gets eval traces with synthetic questions. Request and sign the DPA before production gets `LANGFUSE_*` |

**SES and the rights channel** (2026-12-20): the domain identity is verified with Easy DKIM
(`SUCCESS`), the three CNAMEs are in Cloudflare as DNS only, and `datos@` forwards through Email
Routing. SES left the sandbox on 2026-12-23. Still to do by the owner: the SMTP key and "Send mail as"
(docs/deploy.md, "The rights channel datos@").

**SES's suppression list** (2026-12-24, from its documentation): on by default since 2019. An address
that bounces for good, or that marks a code or a report as spam, stays in it until somebody removes it, so
deleting an account does not clear it. The alerts do not use it (`infra/ses_alerts.tf`). To honour a
deletion of such an address: `aws sesv2 delete-suppressed-destination --email-address …`.

## Facts the texts rely on

Verified on 2026-12-19 unless said otherwise. Check them again before each policy version.

- **OpenAI**: no training on API data; abuse logs up to 30 days; DPA available.
- **Langfuse Cloud Hobby**: no automatic deletion (configurable retention is a Pro feature).
  `DELETE /api/public/traces` takes up to 1,000 trace ids per request and 50 requests a day.
- **Supabase and AWS** in `us-east-1`.
- **API logs keep no IP**: uvicorn runs without an access log and the `rate_limited` line carries
  8 characters of the client's HMAC.
- **The site sets no cookies of its own**: `document.cookie` and `cookieStore` empty in `/asesor/`,
  and no third-party request on load (Chrome, 2026-12-19).
- **Production does not trace** (checked 2026-12-20): the API and maintenance Lambdas get no
  `LANGFUSE_*` (`infra/api.tf`). Only the evals (`evals.yml`) and local runs trace, with synthetic
  questions. The mask, the deletion in `advisor_cleanup` and `purge_traces` are in place and do
  nothing in production until it gets keys; the eval traces are not purged (owner's decision).

### Checks of step 1 (2026-12-20)

- **Langfuse `mask`.** The installed SDK (`langfuse` 5.2.0) takes `Langfuse(mask=...)`. It runs on
  the input, output and metadata of every observation the SDK creates (`_process_media_and_apply_mask`
  in `langfuse/_client/span.py`), and the LangChain `CallbackHandler` creates them all through
  `start_observation` and `update`, so the advisor's traces go through it. (`mask_otel_spans` is for
  third-party OpenTelemetry spans; the advisor has none.)
- **Cloudflare cookies.** No response of `/`, `/asesor/`, `/terminos/` or `/api/health` in
  production carries a `Set-Cookie` header (`curl -sD -`), so there is no `HttpOnly` cookie of ours
  or of the zone either. The cookies Cloudflare may set in its own challenge or Turnstile frames
  (`__cf_bm`, `cf_clearance`, `_cfuvid`) are strictly necessary by Cloudflare's own description:
  no banner.
- **OpenAI DPA.** Nothing to sign: the DPA in force since 2026-01-01 "supplements and is
  incorporated into" the OpenAI Services Agreement and is accepted by using the Services; the
  organization settings have no DPA control (only the HIPAA BAA, which does not apply). In
  *Data controls → Sharing* the three options (feedback, evaluation and fine-tuning data, inputs and
  outputs) are **Disabled**. Checked in the platform by the owner's browser.

## Views and clicks are not personal data (SPEC 16)

`project_events_daily` holds how many times a project was viewed or clicked in a day. Personal data
is what can be linked to a person (Ley 1581, art. 3), and a total cannot: there is no row per visit,
and no IP, user agent, referrer, cookie or identifier in the table, the request or the logs. So it
needs no permission; the policy tells it all the same (v2, section 2).

- The browser remembers in `sessionStorage` (`sobreplano.eventos.v1`) which pairs of project and kind
  it already sent. It goes when the tab closes and is never sent.
- The IP of the request is treated as in every route: Cloudflare sees it, and its HMAC is kept 2 days
  for the limit. It is never stored next to the event.
- The developers' reports carry only these totals. Pseudonymous analytics (SPEC 21) would be another
  purpose, with its own text.
- A project's WhatsApp number is the sales room's, published by the developer: a business contact.
  The click opens WhatsApp, which then has its own policy; Sobreplano does not see the chat.

## Retention

The policy's section 8. No rule sets these periods: Decreto 1377, art. 11, asks to keep data "for
as long as is reasonable and necessary". The 3 years follow the limitation period of the SIC's
power to sanction (CPACA, art. 52).

| Data | Where | Period | Enforced by |
| --- | --- | --- | --- |
| Subsidy profile | Browser (`sobreplano.perfil.v1`) | Until the person deletes it or withdraws the permission | "Mi perfil" |
| Consent events | Supabase (`consent_events`) | While the permission is in force and 3 years after its withdrawal | Append-only trigger; the purge waits for the lawyer's period (`sobreplano.consent_purge`) |
| Advisor conversations | Supabase | 7 days without messages | `advisor_cleanup`, every night at 3:00 |
| Advisor traces | Langfuse | 7 days without messages, with their conversation | `advisor_cleanup` through the deletion API |
| Conversation list | Browser (`sobreplano.asesor.v1`) | 7 days without use, unless kept | The advisor page |
| IP HMAC (rate limits) | Supabase | 2 days | `prune_rate_limits`, every night at 3:00 |
| HMAC fragment in `rate_limited` lines | CloudWatch | 14 days | Log group retention (`infra/`) |
| Requests to the model | OpenAI | Up to 30 days | OpenAI's terms |
| Tokens and cost per conversation (`llm_usage`) | Supabase | No limit; after the conversation is deleted only its UUID is left | |
| Account: email, name, what Google gives (full name, photo link) | Supabase (`auth.users`, `accounts`) | While the account exists | `DELETE /me` |
| Followed projects, saved searches and what they found | Supabase (`followed_projects`, `saved_searches`, `saved_search_matches`) | Until the person removes them or the account | `/cuenta/`, `DELETE /me` |
| Simulation (income, savings, credit) and subsidy profile, if the person saves them | Supabase (`account_finances`, `account_profiles`) | Until the person deletes them, withdraws `account_sync` or deletes the account | `/cuenta/`, `DELETE /me` |
| Saved answers of the advisor, without the question | Supabase (`advisor_notes`) | Until the person deletes them or the account | `/cuenta/`, `DELETE /me` |
| Alert choices and the day of each email | Supabase (`alert_preferences`, `alert_sends`) | While the account exists; withdrawing the permission stops the emails and keeps the rows, so nothing is sent twice | `DELETE /me` |
| Registration never finished | Supabase (`auth.users`) | 24 hours, until the next night | `unfinished_accounts_deleted`, every night at 3:00 |
| Session | Browser (`sobreplano.sesion.v1`, `sobreplano.cuenta.v1`) and Supabase | Until signing out or deleting the account | "Cerrar sesión" |
| Sign-in logs (email, IP) | Supabase's platform | 24 hours | Supabase's plan; the copy in the database is off (docs/deploy.md) |
| Totals of invitations and accounts | Supabase (`site_events_daily`) | No limit: not personal data | |
| Totals of views and clicks | Supabase (`project_events_daily`), reports in S3 | No limit: not personal data | |
| Request and reply emails | Controller's mailbox | While the request is handled and 3 years after | By hand |

## Rights: queries and claims

Channels: "Mi perfil" in the advisor (see, change, delete, download, withdraw: immediate) and
`datos@viviendasobreplano.com`. Whoever has an account does it alone in `/cuenta/`: see and correct the
name, download everything, withdraw the permission or delete the account, which are the same act and
immediate. A request by email about an account must come from the account's own address; if it does not,
ask for it from there, and never confirm to another address that an account exists. After deleting, the
record is found only with the id the last screen showed.

Without an account the person is anonymous to Sobreplano: a request about a consent record needs the identifier "Mi perfil" shows (the browser's `subject_ref`). The profile itself is
never on our servers, so there is no copy to hand over or delete.

| Kind | Examples | Deadline (Ley 1581, arts. 14 and 15) |
| --- | --- | --- |
| Query (consulta) | What data you have about me, proof of my permission, what use you gave it | 10 business days; if not possible, say why and answer within 5 more |
| Claim (reclamo) | Correct, update, delete, withdraw, or a breach of the law | 15 business days; if not possible, say why and answer within 8 more |

Procedure:

1. Log the request the day it arrives in the private request sheet (outside the repo): date, kind,
   deadline, identifier if any. Never paste personal data into the repo, an issue or a chat with an
   AI.
2. A claim missing information: ask for it within 5 days of receiving it. Two months without an
   answer is a withdrawal of the claim.
3. A claim that cannot be answered within 2 business days: mark it "reclamo en trámite" in the
   sheet until it is resolved.
4. Look up consent events by `subject_ref` only (read-only SQL in Supabase). A withdrawal by email
   is recorded as a `granted=false` event with `channel` = `email`.
5. Answer from `datos@` and keep the thread for 3 years.
6. If the person is not satisfied, they can go to the SIC once they have asked us first.

### Answers

Replies go from `datos@viviendasobreplano.com` through SES (docs/deploy.md, "The rights channel
datos@"), never from the personal inbox. Adapt these; keep them short and in the person's
language.

- **Received.** "Recibimos tu solicitud el {fecha}. Te respondemos a más tardar el {fecha
  límite}. Si es sobre tu autorización del perfil de subsidio, envíanos el identificador que
  muestra «Mi perfil» en el asesor."
- **What we have.** "Tu perfil de subsidio vive en tu navegador: Sobreplano no lo guarda en sus
  servidores, así que no tenemos una copia. Con el identificador {id} encontramos estas
  constancias de autorización: {fecha, versión del aviso, otorgada o retirada}. No guardamos tu
  nombre ni tu IP con ellas."
- **Withdrawal.** "Registramos el retiro de tu autorización el {fecha}. Desde ese momento tu
  perfil no se usa aunque tu navegador lo envíe. Para borrarlo de tu navegador, usa «Borrar
  perfil» en «Mi perfil». La constancia se conserva 3 años después del retiro, como prueba."
- **Without an id.** "Sin el identificador que muestra «Mi perfil» no podemos asociar ninguna
  constancia a ti: no sabemos quién eres. Si borraste los datos del navegador, ya no tenemos
  forma de encontrarla, y tu perfil tampoco existe en nuestros servidores."
- **Conversations.** "Las conversaciones del asesor no están asociadas a ninguna persona y se
  borran a los 7 días sin mensajes; no podemos buscarlas por tu nombre ni tu correo."
- **More information needed** (claims): "Para atender tu reclamo necesitamos {qué}. Si no lo
  recibimos en 2 meses, entendemos que desististe (Ley 1581, art. 15)."

A security incident that affects personal data is reported to the SIC (Registro Nacional de Bases
de Datos, "reporte de incidentes") within 15 business days of detecting it.

## Purposes

`consent_purposes` holds only the purposes in use, one row per code and version. Each purpose is
asked when the feature that uses it is born (Ley 1581, art. 4, specific purposes); a purpose with
no design gets no text.

| Purpose | Code | Spec | Status |
| --- | --- | --- | --- |
| The advisor uses the household's income bracket and caja | `advisor_profile` v2 | 15b, 17b | Active since 2026-12-24, when migration `0020` retired v1: a yes to v1 no longer counts and v2 is asked. With a session it is recorded for the account |
| Create and keep the account | `account` v1 | 17a | Active once accounts are turned on |
| Email the alerts the person chooses | `alerts` v2 | 17b | Seeded (v1 was never asked); asked once `PUBLIC_ALERTS_ENABLED` is on. Not before policy v4 rules (2027-01-08) |
| Keep the subsidy profile and the simulation in the account | `account_sync` v1 | 17b, part B | Seeded; asked once `PUBLIC_ACCOUNT_DATA_ENABLED` is on. Not before policy v5 rules (2027-01-22) |
| Contact a developer named on the button | — | 20 | Future. Sending the form is the unequivocal conduct. The `account` permission does not cover it: its notice says the data is not shared (`docs/backlog.md`) |
| Share the profile with other developers, banks or insurers | — | 20+ | Future. Optional, per category, with a published, versioned list of names |
| Offers sent by Sobreplano without handing over the data | — | 20+ | Future. Ley 2300 de 2023: channel and time slot chosen by the person |
| Lead outcome reported by the developer | — | 20+ | Future. Foreseen in the lead's permission and in the agreement |
| Inferred data and recommendations | — | 18 | Future. Optional; a rejected inference is not recomputed |
| Improve the advisor with anonymized conversations | — | — | Future. To grow the evals with real questions |
| User research, reviews, location | — | — | Future. Each one apart |
| Pseudonymous analytics | — | 21 | Future. HMAC with a rotating salt |

## Sensitive data (designed, off)

Ley 1581, art. 5: health, disability, ethnic origin, victim status, political, religious or
philosophical beliefs, union membership, sex life and biometrics. Today:

- **Not in the profile.** No rule in force for new housing in the corpus depends on them: the
  priorities for special conditions belong to the national programme (closed) or to used housing.
- **In the chat**, the advisor answers with the general rule of the passages and does not ask for
  more (prompt rule 17). After the turn, the sentence that joins a first-person or family marker
  with one of those terms is stored as `[dato sensible]` in the thread and in Langfuse
  (`redact_sensitive_mentions`, event `sensitive_redacted`). The model sees the original, or it
  could not answer.

The design, to switch on only when the corpus has a rule that needs it (for example the rules of
Mi Casa Milagro):

1. A purpose of its own (`advisor_profile_sensitive`), with its own notice and checkbox, apart from
   `advisor_profile`. The notice says that answering is optional (Ley 1581, art. 6) and names the
   rule that uses each field.
2. Only the fields that rule uses, as enum codes with "Prefiero no decir", never free text; kept in
   the browser like the rest of the profile.
3. The same server check before each turn, the same masking in Langfuse, and the deterministic
   check of the evals extended to the new codes.
4. A new policy version listing the sensitive data and its purpose.
