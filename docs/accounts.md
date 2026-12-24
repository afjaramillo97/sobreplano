# Accounts

Sign-in, `/me` and the advisor quota per account (SPEC 17a). Identity lives in Supabase Auth
(`auth.users`); what Sobreplano adds lives in `accounts`, reached only through FastAPI. How to turn
it on: [deploy.md](deploy.md), "Accounts". Texts and rights: [data-protection.md](data-protection.md).

## How it works

```
browser ── code or Google ──> Supabase Auth        only to sign in, renew and sign out
   │
   └─ Authorization: Bearer ──> Worker ──> FastAPI  /me* and /advisor/chat/stream, nothing else
                                             └─ checks the signature with Supabase's JWKS
```

- **One window** (`web/src/components/account/SignInDialog.tsx`) to enter and to sign up, over the
  page the person is on: email or Google, the 6-digit code and, only for a new account, the name with
  the notice of `legal/notices/account/`. It never says whether an email has an account.
- **There is an account only after the last screen.** Until `POST /me` the API treats the token as
  nobody's: `GET /me` is `404` and the advisor counts the IP. `unfinished_accounts_deleted`, at night,
  deletes the registrations of more than 24 hours without an account.
- **The token** is an ES256 JWT of one hour. The API accepts only `ES256`, this project's `iss`,
  `aud: authenticated`, a valid `exp` and a UUID `sub`; it keeps the JWKS 10 minutes. If Supabase
  does not answer when they are due, the keys it has serve for up to 24 hours, and it asks again at
  most every 30 seconds; without keys, with older ones or with an unknown `kid` it is a `503`. A bad
  token is a `401`, never an anonymous visitor in silence: the browser renews it and tries once more.
- **The person always comes from the token.** No route of `/me` takes an id.

| Route | What it does |
| --- | --- |
| `GET /me` | Name, email, how they sign in, permissions. `404` before the last screen |
| `POST /me` | Creates the account and records the permission; clears any password and closes the other sessions (check 5). Idempotent |
| `PATCH /me` | Changes the name |
| `GET /me/export` | Everything Sobreplano keeps of the person, in JSON. Asks for a sign-in of the last 15 minutes (`403`) |
| `DELETE /me` | Records the withdrawal and deletes the user, in one transaction. Same 15 minutes |

Since SPEC 17b (`docs/alerts.md`), all of them `404` before the last screen:

| Route | What it does |
| --- | --- |
| `GET /me/follows` | The followed projects with their last change, never one that was held back |
| `PUT`, `DELETE /me/follows/{slug}` | Follow and stop. `409` past 50; a sold or withdrawn project can be followed too |
| `GET`, `POST /me/searches`, `DELETE /me/searches/{id}` | Saved searches, with how many projects each finds today. `409` past 10 |
| `GET`, `PUT /me/alerts` | What to tell and how often. The `PUT` may carry the answer to the `alerts` notice, and `resume` after a bounce or a complaint |
| `POST /alerts/unsubscribe?token=` | Stops the emails with the signed link of one, without a session or Turnstile. Limit group `consent` |

And what the account keeps (part B, `docs/frontend.md`):

| Route | What it does |
| --- | --- |
| `GET`, `PUT`, `DELETE /me/finances` | The calculator's simulation. The `PUT` is `403` without `account_sync` |
| `GET`, `PUT`, `DELETE /me/profile` | The subsidy profile, as two codes. Same rule. Keeping it does not let the advisor use it |
| `GET`, `POST /me/notes`, `DELETE /me/notes/{id}` | Saved answers, never their question. Saving one twice keeps one; `409` past 50 |
| `PUT`, `DELETE /me/permissions/{purpose}` | Give or withdraw `account_sync` or `advisor_profile`. Withdrawing the first deletes the simulation and the profile |

`GET /me/export` brings them under `saved`, by table; a test fails if a table with a key to `accounts`
is missing there.

**In the browser**, two `localStorage` keys: `sobreplano.sesion.v1`, written by `@supabase/auth-js`,
and `sobreplano.cuenta.v1` with the id and the name, written once the API confirms the account. The
header looks only at them, so a page asks Supabase, Google and Turnstile for nothing until the window
opens. Signing out forgets both even without a network.

**The advisor's quota** (`docs/advisor.md`): 10 questions a day per IP without an account, 30 per
account, and the last 0.08 USD of the day's budget only for accounts.

**Counts.** How many invitations are shown and accounts created, by reason, as daily totals in
`site_events_daily`, with nothing about who. "Ingresar" counts when the window opens (it is on every
page); the advisor's invitation, when it shows. The Monday report has them.

**Two switches:** `ACCOUNTS_ENABLED` in the API decides the quota and `PUBLIC_ACCOUNTS_ENABLED`, when
the site is built, whether there is anything to see. Off, the site is as before. Following and the
alerts have their own switch, `PUBLIC_ALERTS_ENABLED` (`docs/alerts.md`), and so does saving in the
account, `PUBLIC_ACCOUNT_DATA_ENABLED` (`docs/deploy.md`).

## What was checked before writing code

Checked on 2026-12-22 with the Supabase CLI 2.122.0 (Auth `v2.197.0`) in a throwaway project with
its own ports, an ES256 signing key and "confirm email" on. There was no Google client yet, so the
`id_token` checks used the Keycloak provider with a local OIDC issuer: they exercise Supabase's own
linking and captcha code, not Google. **The checks marked (G) were repeated in production with the
real Google client on 2026-12-23**, right after accounts were turned on: the client only accepts that
origin.

### 1. `auth.users` in CI, and who may delete there

`supabase db start` starts only Postgres, but it also runs the migrations of Auth: `auth.users` and
its 26 sibling tables exist with all their columns. `postgres`, the role of `DATABASE_URL`, does not
own them but may `SELECT`, `UPDATE`, `DELETE` and `REFERENCES`.

The cloud was checked with a read-only transaction: same role and same privileges on `auth.users`,
and `DELETE` on `auth.sessions` and `auth.audit_log_entries`. It had 0 users and 0 audit rows.

### 2. A real token

| Part | Value |
| --- | --- |
| Header | `alg: ES256`, `kid`, `typ: JWT` |
| `iss` | `{project URL}/auth/v1` |
| `aud` | `authenticated` |
| `exp` | one hour after `iat` |
| `amr` | `[{"method": "otp", "timestamp": ...}]` with a code, `"oauth"` with an `id_token` |
| Others | `sub`, `session_id`, `email`, `role`, `app_metadata`, `user_metadata` |

A refresh keeps the `timestamp` of `amr`, so it says when the person signed in, not when the token
was renewed: it serves for "signed in within the last 15 minutes". The JWKS is at
`{iss}/.well-known/jwks.json`.

### 3. What Turnstile protects

With captcha on, and Cloudflare's always-pass and always-fail test secrets:

| Call | Asks for Turnstile |
| --- | --- |
| `POST /otp` | Yes |
| `POST /signup`, `POST /token?grant_type=password` | Yes |
| `POST /verify`, `POST /token?grant_type=refresh_token` | No |
| `POST /token?grant_type=id_token` | **No**: it reaches the provider check with no captcha token |

So the Google sign-in sends no captcha token. What protects it is Google: without an ID token signed
for our client there is no user.

### 4. Google and then a code to the same email, and the other way round (G)

One account both times: the same `auth.users.id`, with the provider that came first in the session's
`identities`. It needs the provider to say `email_verified: true`, which Google does.

In production, 2026-12-23, one `auth.users` row and one `accounts` row in both orders:

- **Google, then a code:** `identities` keeps only `google`. The code always works, so "Cómo ingresas"
  names both ways.
- **A code, then Google:** `identities` has `email` and `google`.

### 5. Taking an account before its owner arrives

Someone calls Supabase directly and registers another person's email with a password:

| Owner comes in with | The attacker's password afterwards |
| --- | --- |
| A code | **Works**: 200 and a session on the owner's account |
| Google (`id_token`) | Refused: Supabase clears the password when it links the identity |

Before the owner confirms the email the password is refused (`email_not_confirmed`), **only because
"confirm email" is on**. With it off, the sign-up gives a session at once.

Two rules follow:

- `POST /me` clears `encrypted_password` and deletes every other session of the user.
- "Confirm email" stays on in the cloud and in `supabase/config.toml`.

### 6. Google's button under the site's CSP (G)

The origins of the SPEC's table are enough: the script, its style sheet and the button's iframe load.
Google's script also writes inline styles, which the CSP blocks. They only draw a placeholder until
the iframe arrives, and without them its icon grows to the width of the page. The container therefore
sets its own height, hides what overflows and keeps the placeholder invisible. Their hashes are not added: they change whenever
Google changes the script.

In production, 2026-12-23: the finished button, the popup and the sign-in work. The script is asked
for only when the window opens, so the button takes a moment; a still block holds its place until the
iframe loads.

**Safari is different.** There Google lays a transparent `div[role=button]` over the iframe, and that
layer takes the tap. Our rule for the placeholder hid it too, so on an iPhone the button showed and did
nothing (found that day on a real one). The rule now skips what follows an iframe. Playwright runs only
Chromium: after touching this button, try it in WebKit too.

### 7. What stays after deleting

`DELETE FROM auth.users` takes `identities`, `sessions`, `refresh_tokens` and `one_time_tokens` with
it, and the refresh token stops working (400). The access token stays valid until it expires, up to
an hour, so the API must answer for a user that no longer exists.

**`auth.audit_log_entries` keeps rows with the email and the IP.** With
`GOTRUE_AUDIT_LOG_DISABLE_POSTGRES=true` Auth writes none; in the cloud it is the switch "Write audit
logs to the database" in Authentication → Audit Logs. It must be off **before the first sign-up**,
because turning it off does not delete earlier rows.

Supabase still keeps the Auth logs of the platform, with emails and IPs, for
[24 hours on the Free plan](https://supabase.com/pricing). The policy v3 says so: "only the record of
the permission stays" is true of our database, and of the logs only after a day.
