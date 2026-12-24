/**
 * The account in our API (SPEC 17a): /me with the session's token, and what it follows and is told
 * (SPEC 17b). A 401 renews the token and tries once more; nothing here rejects.
 */
import type { components } from "../api/schema";
import type { PromptReason } from "../events";
import type { SearchItem } from "../search";
import { accountsConfig } from "./config";
import { accessToken, saveAccount, type Token } from "./session";

export type Me = components["schemas"]["MeOut"];
export type Deleted = components["schemas"]["DeletedOut"];
export type Follow = components["schemas"]["FollowOut"];
export type SavedSearch = components["schemas"]["SearchOut"];
export type SearchFilters = SavedSearch["filters"];
export type Alerts = components["schemas"]["AlertsOut"];
export type AlertChoices = Pick<Alerts, "projects" | "searches" | "subsidy" | "wage" | "frequency">;
type OpenAccountIn = components["schemas"]["OpenAccountIn"];
type SetAlertsIn = components["schemas"]["SetAlertsIn"];

/** Why a call failed, by what the page does about it. */
export type AccountFailure =
  /** No session, or one the API no longer takes. */
  | "signed-out"
  /** Signed in, but the last screen was never finished. */
  | "no-account"
  /** Downloading and deleting ask for a sign-in of the last 15 minutes. */
  | "recent-sign-in"
  /** No room for one more: followed projects or saved searches. */
  | "full"
  | "limit"
  | "invalid"
  | "unavailable";

export type Result<T> = { ok: true; data: T } | { ok: false; failure: AccountFailure };

type Notice<Checkboxes> = {
  version: number;
  hash: string;
  html: string;
  checkboxes: Checkboxes;
  policyVersion: number;
};
/** The notice the person accepted, as /cuenta/aviso.json gives it. */
export type AccountNotice = Notice<[string, string]>;
/** The notice of the emails, as /cuenta/aviso-correos.json gives it (SPEC 17b). */
export type AlertNotice = Notice<[string]>;

const FAILURES = new Map<number, AccountFailure>([
  [401, "signed-out"],
  [403, "recent-sign-in"],
  [404, "no-account"],
  [409, "full"],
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

  async follows(): Promise<Result<Follow[]>> {
    const read = await this.#call<{ follows: Follow[] }>("GET", "/me/follows");
    return read.ok ? { ok: true, data: read.data.follows } : read;
  }

  follow(slug: string): Promise<Result<undefined>> {
    return this.#call("PUT", `/me/follows/${slug}`);
  }

  unfollow(slug: string): Promise<Result<undefined>> {
    return this.#call("DELETE", `/me/follows/${slug}`);
  }

  async searches(): Promise<Result<SavedSearch[]>> {
    const read = await this.#call<{ searches: SavedSearch[] }>("GET", "/me/searches");
    return read.ok ? { ok: true, data: read.data.searches } : read;
  }

  saveSearch(name: string, filters: SearchFilters): Promise<Result<SavedSearch>> {
    return this.#call("POST", "/me/searches", { name, filters });
  }

  deleteSearch(id: string): Promise<Result<undefined>> {
    return this.#call("DELETE", `/me/searches/${id}`);
  }

  alerts(): Promise<Result<Alerts>> {
    return this.#call("GET", "/me/alerts");
  }

  /** The choices and, when they have just answered it, what the person said to the notice. */
  saveAlerts(
    choices: AlertChoices,
    { answer, resume = false }: { answer?: { granted: boolean; notice: AlertNotice }; resume?: boolean } = {},
  ): Promise<Result<Alerts>> {
    const { projects, searches, subsidy, wage, frequency } = choices;
    const body: SetAlertsIn = {
      projects,
      searches,
      subsidy,
      wage,
      frequency,
      resume,
      ...(answer && {
        answer: {
          granted: answer.granted,
          purpose_version: answer.notice.version,
          notice_version: answer.notice.version,
          notice_hash: answer.notice.hash,
          policy_version: answer.notice.policyVersion,
          locale: "es" as const,
        },
      }),
    };
    return this.#call("PUT", "/me/alerts", body);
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
        if (response.ok) {
          return { ok: true, data: (response.status === 204 ? undefined : await response.json()) as T };
        }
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

/** A file of the site, or null when it cannot be read. */
async function fetchJson<T>(path: string): Promise<T | null> {
  try {
    const response = await fetch(path);
    return response.ok ? ((await response.json()) as T) : null;
  } catch {
    return null;
  }
}

/** The notice of the last screen, or null when it cannot be read. */
export const fetchNotice = () => fetchJson<AccountNotice>("/cuenta/aviso.json");

/** The notice of the emails, or null when it cannot be read. */
export const fetchAlertNotice = () => fetchJson<AlertNotice>("/cuenta/aviso-correos.json");

/** Every project of the catalog as a card, retired ones too, by slug; null when it cannot be read. */
export async function fetchCards(): Promise<ReadonlyMap<string, SearchItem> | null> {
  const items = await fetchJson<SearchItem[]>("/cuenta/proyectos.json");
  return items && new Map(items.map((item) => [item.slug, item]));
}
