/**
 * What this browser knows of the person's session (SPEC 17a), read without Supabase's library:
 * every page looks here, and only the sign-in, a renewal or signing out load the library.
 *
 * Two keys: the session, written by @supabase/auth-js, and the account's id and name, written
 * once the API has said that the account exists. A session without the second is someone who
 * closed the last screen: the site treats them as not signed in, as the API does.
 */
import { localStorageOrNull, readJson, removeKey, writeJson } from "../browser-storage";

export const SESSION_KEY = "sobreplano.sesion.v1";
export const ACCOUNT_KEY = "sobreplano.cuenta.v1";
/** Dispatched on window when this tab signs in or out, or the name changes. */
export const ACCOUNT_EVENT = "sobreplano:cuenta";
/** A token about to expire is renewed first: it must outlive the request. */
export const EXPIRY_MARGIN_SECONDS = 60;

export type SavedAccount = { id: string; displayName: string };
export type SavedToken = { token: string; expiresAt: number };

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** The stored access token, fresh or not; null without a session. */
export function savedToken(storage: Storage | null = localStorageOrNull()): SavedToken | null {
  const session = readJson(storage, SESSION_KEY);
  if (!isRecord(session) || typeof session.access_token !== "string") return null;
  return {
    token: session.access_token,
    expiresAt: typeof session.expires_at === "number" ? session.expires_at : 0,
  };
}

/** Whether a stored token can still be sent as it is. */
export function isFresh(saved: SavedToken, now: Date = new Date()): boolean {
  return saved.expiresAt - now.getTime() / 1000 > EXPIRY_MARGIN_SECONDS;
}

/** The account signed in here, or null. It needs both keys. */
export function savedAccount(storage: Storage | null = localStorageOrNull()): SavedAccount | null {
  const account = readJson(storage, ACCOUNT_KEY);
  if (!isRecord(account) || typeof account.id !== "string") return null;
  if (typeof account.displayName !== "string" || account.displayName === "") return null;
  if (savedToken(storage) === null) return null;
  return { id: account.id, displayName: account.displayName };
}

function announce() {
  window.dispatchEvent(new Event(ACCOUNT_EVENT));
}

/** Remember the account the API answered with, and tell the page. */
export function saveAccount(account: SavedAccount, storage: Storage | null = localStorageOrNull()) {
  writeJson(storage, ACCOUNT_KEY, account);
  announce();
}

/** Forget the account and the session on this browser, and tell the page. */
export function forgetAccount(storage: Storage | null = localStorageOrNull()) {
  removeKey(storage, ACCOUNT_KEY);
  removeKey(storage, SESSION_KEY);
  announce();
}

/** Calls back when the account changes, in this tab or in another; returns how to stop. */
export function onAccountChange(callback: () => void): () => void {
  const onStorage = (event: StorageEvent) => {
    // key is null when the whole storage was cleared.
    if (event.key === null || event.key === ACCOUNT_KEY || event.key === SESSION_KEY) callback();
  };
  window.addEventListener(ACCOUNT_EVENT, callback);
  window.addEventListener("storage", onStorage);
  return () => {
    window.removeEventListener(ACCOUNT_EVENT, callback);
    window.removeEventListener("storage", onStorage);
  };
}

/** The letter in the circle of the user menu. */
export function initialOf(displayName: string): string {
  // By code point: an emoji or a letter outside the first plane stays whole.
  return ([...displayName.trim()][0] ?? "").toLocaleUpperCase("es-CO");
}

export type Token = { ok: true; token: string } | { ok: false; reason: "signed-out" | "connection" };

/** A token to send now, renewing the stored one when it is about to expire or `renew` says so. */
export async function accessToken(renew = false): Promise<Token> {
  const saved = savedToken();
  if (!saved) return { ok: false, reason: "signed-out" };
  if (!renew && isFresh(saved)) return { ok: true, token: saved.token };
  try {
    const { renewSession } = await import("./auth");
    return await renewSession();
  } catch {
    return { ok: false, reason: "connection" }; // the library did not load
  }
}
