interface ImportMetaEnv {
  /** API the build reads the catalog from (server side only), e.g. http://localhost:8000. */
  readonly SOBREPLANO_API_URL?: string;
  /** API the browser asks (history, advisor): absolute, or a path on the site such as /api. */
  readonly PUBLIC_API_URL?: string;
  /** Turnstile site key of the advisor (SPEC 12); without it no token is asked for. */
  readonly PUBLIC_TURNSTILE_SITE_KEY?: string;
  /** "live" makes the build read the bank rate from datos.gov.co (SPEC 11d). */
  readonly REFERENCE_RATE?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
