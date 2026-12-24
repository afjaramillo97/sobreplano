/**
 * Which projects the account follows, one list for every heart of the page (SPEC 17b): the islands
 * share this module, so a heart in a card and the one in the advisor's panel agree. It lives in
 * memory only; the API keeps it. Without a session it is empty and asks nothing.
 */
import type { AccountClient, Result } from "./api";
import { onAccountChange, savedAccount } from "./session";

type FollowClient = Pick<AccountClient, "follows" | "follow" | "unfollow">;

export const NOTHING_FOLLOWED: ReadonlySet<string> = new Set();

export class FollowStore {
  readonly #client: () => Promise<FollowClient>;
  readonly #listeners = new Set<() => void>();
  #slugs = NOTHING_FOLLOWED;
  #account: string | null = null;
  #stop: (() => void) | null = null;
  /** What changed while the list was on its way: the answer may be older than it. */
  #touched: Map<string, boolean> | null = null;

  constructor(client: () => Promise<FollowClient>) {
    this.#client = client;
  }

  readonly snapshot = (): ReadonlySet<string> => this.#slugs;

  readonly subscribe = (listener: () => void): (() => void) => {
    this.#listeners.add(listener);
    this.#stop ??= onAccountChange(() => this.#match());
    this.#match();
    return () => {
      this.#listeners.delete(listener);
      if (this.#listeners.size > 0) return;
      this.#stop?.();
      this.#stop = null;
    };
  };

  /** Follow or stop following. The heart changes at once and goes back if the API says no. */
  async set(slug: string, followed: boolean): Promise<Result<undefined>> {
    this.#match();
    const account = this.#account;
    const before = this.#slugs.has(slug);
    this.#put(slug, followed);
    const saved = await this.#save(slug, followed);
    // Whoever signed out meanwhile has another list, where this one says nothing.
    if (!saved.ok && account === this.#account) this.#put(slug, before);
    return saved;
  }

  async #save(slug: string, followed: boolean): Promise<Result<undefined>> {
    try {
      const client = await this.#client();
      return await (followed ? client.follow(slug) : client.unfollow(slug));
    } catch {
      return { ok: false, failure: "unavailable" }; // the client's code did not load
    }
  }

  #put(slug: string, followed: boolean) {
    this.#touched?.set(slug, followed);
    const slugs = new Set(this.#slugs);
    if (followed) slugs.add(slug);
    else slugs.delete(slug);
    this.#show(slugs);
  }

  #show(slugs: ReadonlySet<string>) {
    this.#slugs = slugs;
    for (const listener of this.#listeners) listener();
  }

  /** Reads the list of whoever is signed in now; the same account is not read twice. */
  #match() {
    const account = savedAccount()?.id ?? null;
    if (account === this.#account) return;
    this.#account = account;
    this.#touched = account === null ? null : new Map();
    if (this.#slugs.size > 0) this.#show(NOTHING_FOLLOWED);
    if (account !== null) void this.#read(account);
  }

  async #read(account: string) {
    const read = await this.#client().then(
      (client) => client.follows(),
      () => null, // the client's code did not load: the hearts stay as they are
    );
    if (account !== this.#account) return;
    const touched = this.#touched ?? new Map<string, boolean>();
    this.#touched = null;
    if (!read?.ok) return;
    const slugs = new Set(read.data.map((follow) => follow.slug));
    for (const [slug, followed] of touched) {
      if (followed) slugs.add(slug);
      else slugs.delete(slug);
    }
    this.#show(slugs);
  }
}
