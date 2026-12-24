/** The build's account settings (SPEC 17a). All public: they end up in the site's JavaScript. */

export type AccountsConfig = {
  apiUrl: string;
  supabaseUrl: string;
  /** Supabase's publishable key: it opens nothing by itself, the tables have no policies. */
  publishableKey: string;
  /** Without it, or inside another app's browser, there is no Google button. */
  googleClientId: string | null;
  /** The sign-in's own Turnstile widget; without it codes are asked for without a token. */
  turnstileSiteKey: string | null;
};

/** Whether "Ingresar", the invitations and /cuenta/ show in this build. */
export const ACCOUNTS_ENABLED = import.meta.env.PUBLIC_ACCOUNTS_ENABLED === "true";

/**
 * Whether the hearts, the saved searches and the alerts show (SPEC 17b). Apart from the accounts:
 * the site must not promise an email while the alerts still run in shadow (docs/alerts.md).
 */
export const ALERTS_ENABLED = ACCOUNTS_ENABLED && import.meta.env.PUBLIC_ALERTS_ENABLED === "true";

/**
 * Whether the account keeps the simulation, the subsidy profile and the advisor's answers (SPEC
 * 17b, part B). Not before policy v5 rules, on 2027-01-22: until then nothing leaves the browser.
 */
export const ACCOUNT_DATA_ENABLED = ACCOUNTS_ENABLED && import.meta.env.PUBLIC_ACCOUNT_DATA_ENABLED === "true";

/** The settings, or null with accounts off or half configured. */
export function accountsConfig(): AccountsConfig | null {
  const env = import.meta.env;
  const { PUBLIC_API_URL: apiUrl, PUBLIC_SUPABASE_URL: supabaseUrl } = env;
  const publishableKey = env.PUBLIC_SUPABASE_PUBLISHABLE_KEY;
  if (!ACCOUNTS_ENABLED || !apiUrl || !supabaseUrl || !publishableKey) return null;
  return {
    apiUrl: apiUrl.replace(/\/+$/, ""),
    supabaseUrl: supabaseUrl.replace(/\/+$/, ""),
    publishableKey,
    googleClientId: env.PUBLIC_GOOGLE_CLIENT_ID || null,
    turnstileSiteKey: env.PUBLIC_AUTH_TURNSTILE_SITE_KEY || null,
  };
}
