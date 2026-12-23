/**
 * The account in our API (SPEC 17a): /me with the session's token. A 401 renews the token and
 * tries once more; nothing here rejects.
 */
import type { components } from "../api/schema";
import type { PromptReason } from "../events";
import { accountsConfig } from "./config";
import { accessToken, saveAccount, type Token } from "./session";

export type Me = components["schemas"]["MeOut"];
export type Deleted = components["schemas"]["DeletedOut"];
type OpenAccountIn = components["schemas"]["OpenAccountIn"];

/** Why a call failed, by what the page does about it. */
export type AccountFailure =
  /** No session, or one the API no longer takes. */
  | "signed-out"
  /** Signed in, but the last screen was never finished. */
  | "no-account"
  /** Downloading and deleting ask for a sign-in of the last 15 minutes. */
  | "recent-sign-in"
  | "limit"
  | "invalid"
  | "unavailable";

export type Result<T> = { ok: true; data: T } | { ok: false; failure: AccountFailure };

/** The notice the person accepted, as /cuenta/aviso.json gives it. */
export type AccountNotice = {
  version: number;
  hash: string;
  html: string;
  checkboxes: [string, string];
  policyVersion: number;
};

const FAILURES = new Map<number, AccountFailure>([
  [401, "signed-out"],
  [403, "recent-sign-in"],
  [404, "no-account"],
  [422, "invalid"],
  [429, "limit"],
]);

export class AccountClient {
  readonly #baseUrl: string;
  readonly #token: (renew: boolean) => Promise<Token>;
  readonly #fetch: typeof fetch;

  constructor(
    baseUrl: string,
    token: (renew: boolean) => Promise<Token> = accessToken,
    fetchImpl: typeof fetch = (...args) => fetch(...args),
  ) {
    this.#baseUrl = baseUrl;
    this.#token = token;
    this.#fetch = fetchImpl;
  }

  /** The account; its name is remembered for the header. */
  read(): Promise<Result<Me>> {
    return this.#me("GET");
  }

  /** Create the account with the last screen's answers. */
  open(displayName: string, reason: PromptReason, notice: AccountNotice): Promise<Result<Me>> {
    const body: OpenAccountIn = {
      display_name: displayName,
      reason,
      purpose_version: notice.version,
      notice_version: notice.version,
      notice_hash: notice.hash,
      policy_version: notice.policyVersion,
      granted: true,
      age_confirmed: true,
      locale: "es",
    };
    return this.#me("POST", body);
  }

  rename(displayName: string): Promise<Result<Me>> {
    return this.#me("PATCH", { display_name: displayName });
  }

  /** Everything Sobreplano keeps of the person, as the API writes it. */
  export(): Promise<Result<unknown>> {
    return this.#call("GET", "/me/export");
  }

  delete(): Promise<Result<Deleted>> {
    return this.#call<Deleted>("DELETE", "/me");
  }

  async #me(method: string, body?: unknown): Promise<Result<Me>> {
    const result = await this.#call<Me>(method, "/me", body);
    if (result.ok) saveAccount({ id: result.data.id, displayName: result.data.display_name });
    return result;
  }

  async #call<T>(method: string, path: string, body?: unknown): Promise<Result<T>> {
    for (const renew of [false, true]) {
      const token = await this.#token(renew);
      if (!token.ok) return { ok: false, failure: token.reason === "connection" ? "unavailable" : "signed-out" };
      let response: Response;
      try {
        response = await this.#fetch(`${this.#baseUrl}${path}`, {
          method,
          headers: {
            authorization: `Bearer ${token.token}`,
            ...(body === undefined ? {} : { "content-type": "application/json" }),
          },
          body: body === undefined ? null : JSON.stringify(body),
        });
        if (response.status === 401 && !renew) continue;
        if (response.ok) return { ok: true, data: (await response.json()) as T };
      } catch {
        return { ok: false, failure: "unavailable" };
      }
      return { ok: false, failure: FAILURES.get(response.status) ?? "unavailable" };
    }
    return { ok: false, failure: "signed-out" };
  }
}

/** The client of this build; throws with accounts off. */
export function accountClient(): AccountClient {
  const config = accountsConfig();
  if (!config) throw new Error("accounts are off in this build");
  return new AccountClient(config.apiUrl);
}

/** The notice of the last screen, or null when it cannot be read. */
export async function fetchNotice(fetchImpl: typeof fetch = (...args) => fetch(...args)): Promise<AccountNotice | null> {
  try {
    const response = await fetchImpl("/cuenta/aviso.json");
    return response.ok ? ((await response.json()) as AccountNotice) : null;
  } catch {
    return null;
  }
}
