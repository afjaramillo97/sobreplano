interface ImportMetaEnv {
  /** API the build reads the catalog from (server side only), e.g. http://localhost:8000. */
  readonly SOBREPLANO_API_URL?: string;
  /** API the browser asks (history, advisor): absolute, or a path on the site such as /api. */
  readonly PUBLIC_API_URL?: string;
  /** Turnstile site key of the advisor (SPEC 12); without it no token is asked for. */
  readonly PUBLIC_TURNSTILE_SITE_KEY?: string;
  /** Origin of the fictitious catalog's local image server, http://127.0.0.1:4410, in test
   *  builds only (SPEC 14); production leaves it unset, so no http image is accepted. */
  readonly PUBLIC_MEDIA_TEST_ORIGIN?: string;
  /** "true" shows "Ingresar" and the invitations, and opens the CSP to them (SPEC 17a). */
  readonly PUBLIC_ACCOUNTS_ENABLED?: string;
  /** "true" shows the hearts, "Guardar esta búsqueda" and the alerts (SPEC 17b); needs accounts. */
  readonly PUBLIC_ALERTS_ENABLED?: string;
  /** "true" lets the account keep the simulation, the subsidy profile and the advisor's answers
   *  (SPEC 17b, part B); needs accounts. Not before 2027-01-22, when policy v5 rules. */
  readonly PUBLIC_ACCOUNT_DATA_ENABLED?: string;
  /** The Supabase project the sign-in talks to; required with accounts on. */
  readonly PUBLIC_SUPABASE_URL?: string;
  /** Its publishable key; required with accounts on. */
  readonly PUBLIC_SUPABASE_PUBLISHABLE_KEY?: string;
  /** Google's OAuth web client; without it only the code by email shows. */
  readonly PUBLIC_GOOGLE_CLIENT_ID?: string;
  /** Turnstile site key of the sign-in, whose secret Supabase keeps. Not the advisor's. */
  readonly PUBLIC_AUTH_TURNSTILE_SITE_KEY?: string;
  /** "live" makes the build read the bank rate from datos.gov.co (SPEC 11d). */
  readonly REFERENCE_RATE?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
