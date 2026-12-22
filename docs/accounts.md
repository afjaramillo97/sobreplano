# Accounts

Sign-in, `/me` and the advisor quota per account (SPEC 17a). Identity lives in Supabase Auth
(`auth.users`); what Sobreplano adds lives in `accounts`, reached only through FastAPI.

## What was checked before writing code

Checked on 2026-12-22 with the Supabase CLI 2.122.0 (Auth `v2.197.0`) in a throwaway project with
its own ports, an ES256 signing key and "confirm email" on. There was no Google client yet, so the
`id_token` checks used the Keycloak provider with a local OIDC issuer: they exercise Supabase's own
linking and captcha code, not Google. **The checks marked (G) are repeated with the real Google
client before accounts are turned on.**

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
sets its own height and hides what overflows. Their hashes are not added: they change whenever
Google changes the script.

What is left to see with a real client is the finished button, the popup and the sign-in.

### 7. What stays after deleting

`DELETE FROM auth.users` takes `identities`, `sessions`, `refresh_tokens` and `one_time_tokens` with
it, and the refresh token stops working (400). The access token stays valid until it expires, up to
an hour, so the API must answer for a user that no longer exists.

**`auth.audit_log_entries` keeps rows with the email and the IP.** With
`GOTRUE_AUDIT_LOG_DISABLE_POSTGRES=true` Auth writes none; in the cloud it is the switch "Write audit
logs to the database" in Authentication → Audit Logs. It must be off **before the first sign-up**,
because turning it off does not delete earlier rows.

Supabase still keeps the Auth logs of the platform, with emails and IPs, for
[24 hours on the Free plan](https://supabase.com/pricing). The policy v3 must say so: "only the
record of the permission stays" is true of our database, and of the logs only after a day.
