/**
 * Supabase Auth from the browser (SPEC 17a): only to sign in, renew the session and sign out.
 * Everything else goes through our API. Loaded with import(), never on a page's first load.
 */
import { AuthClient, type AuthError, type Session } from "@supabase/auth-js";

import { accountsConfig } from "./config";
import { forgetAccount, SESSION_KEY, type Token } from "./session";

/** Why a step of the sign-in failed, by what the window says about it. */
export type AuthFailure =
  | { kind: "wait"; seconds: number }
  | { kind: "turnstile" }
  | { kind: "email" }
  | { kind: "code" }
  | { kind: "connection" };

export type AuthResult = { ok: true; suggestedName: string } | { ok: false; failure: AuthFailure };

let client: InstanceType<typeof AuthClient> | null = null;

function auth() {
  if (client) return client;
  const config = accountsConfig();
  if (!config) throw new Error("accounts are off in this build");
  client = new AuthClient({
    url: `${config.supabaseUrl}/auth/v1`,
    headers: { apikey: config.publishableKey },
    storageKey: SESSION_KEY,
    persistSession: true,
    // Renewed when a request needs it: an open tab must not keep calling Supabase.
    autoRefreshToken: false,
    detectSessionInUrl: false,
  });
  return client;
}

/** The failure of an error of Supabase Auth. An unknown one reads as a connection problem. */
export function failureOf(error: Pick<AuthError, "code" | "status" | "message">): AuthFailure {
  if (error.code === "captcha_failed") return { kind: "turnstile" };
  if (error.status === 429) {
    // "For security purposes, you can only request this after 42 seconds."
    const seconds = Number(/after (\d+) second/.exec(error.message)?.[1] ?? 60);
    return { kind: "wait", seconds: Math.max(1, seconds) };
  }
  if (error.code === "email_address_invalid" || error.code === "validation_failed") return { kind: "email" };
  if (error.code === "otp_expired") return { kind: "code" };
  return { kind: "connection" };
}

/** The first name Google gives, to suggest it; empty when there is none. */
export function firstName(metadata: Record<string, unknown> | undefined): string {
  for (const key of ["given_name", "full_name", "name"]) {
    const value = metadata?.[key];
    if (typeof value === "string" && value.trim()) return (value.trim().split(/\s+/)[0] ?? "").slice(0, 40);
  }
  return "";
}

function signedIn(session: Session | null): AuthResult {
  if (!session) return { ok: false, failure: { kind: "connection" } };
  return { ok: true, suggestedName: firstName(session.user.user_metadata) };
}

/** Send a 6-digit code. The answer is the same whether or not the email has an account. */
export async function sendCode(
  email: string,
  captchaToken: string | null,
): Promise<{ ok: true } | { ok: false; failure: AuthFailure }> {
  const { error } = await auth().signInWithOtp({
    email,
    options: { shouldCreateUser: true, ...(captchaToken ? { captchaToken } : {}) },
  });
  return error ? { ok: false, failure: failureOf(error) } : { ok: true };
}

/** Sign in with the code of the email. */
export async function verifyCode(email: string, code: string): Promise<AuthResult> {
  const { data, error } = await auth().verifyOtp({ type: "email", email, token: code });
  return error ? { ok: false, failure: failureOf(error) } : signedIn(data.session);
}

/** Sign in with Google's ID token. Supabase checks it against the nonce, of which Google got the hash. */
export async function signInWithGoogle(idToken: string, nonce: string): Promise<AuthResult> {
  const { data, error } = await auth().signInWithIdToken({ provider: "google", token: idToken, nonce });
  return error ? { ok: false, failure: failureOf(error) } : signedIn(data.session);
}

/** Renew the stored session. One that Supabase no longer accepts is forgotten. */
export async function renewSession(): Promise<Token> {
  const { data, error } = await auth().refreshSession();
  if (data.session) return { ok: true, token: data.session.access_token };
  // Only a refusal ends the session: a 5xx, a 429 or no network may pass.
  const refused = error?.status !== undefined && error.status >= 400 && error.status < 500 && error.status !== 429;
  if (error && !refused) return { ok: false, reason: "connection" };
  forgetAccount();
  return { ok: false, reason: "signed-out" };
}

/** Close this browser's session. It is forgotten here even when Supabase cannot be told. */
export async function signOut(): Promise<void> {
  try {
    await auth().signOut({ scope: "local" });
  } finally {
    forgetAccount();
  }
}
