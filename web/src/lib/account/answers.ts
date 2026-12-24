/**
 * Which answers of the advisor the account keeps (SPEC 17b), one list for every bubble of the page.
 * In memory only; the API keeps them. Without a session it is empty and asks nothing.
 */
import { onAccountChange, savedAccount } from "./session";

export type Answer = { text: string; day: string; projects: readonly string[] };
type Keeping = Pick<typeof import("./keeping"), "keepAnswer" | "keptAnswers">;

const NONE: ReadonlySet<string> = new Set();

export class AnswerStore {
  readonly #keeping: () => Promise<Keeping>;
  readonly #listeners = new Set<() => void>();
  #kept = NONE;
  #account: string | null = null;
  #stop: (() => void) | null = null;

  constructor(keeping: () => Promise<Keeping>) {
    this.#keeping = keeping;
  }

  /** The same answer on the same day is one to the API too. */
  readonly keyOf = ({ text, day }: Pick<Answer, "text" | "day">): string => `${day} ${text}`;

  readonly snapshot = (): ReadonlySet<string> => this.#kept;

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

  /** Keeps an answer, signing in first if needed; what failed is said by keeping.ts. */
  async keep(answer: Answer): Promise<void> {
    const kept = await this.#keeping().then(
      (keeping) => keeping.keepAnswer(answer),
      () => false, // its code did not load
    );
    if (kept) this.#put([this.keyOf(answer)]);
  }

  #put(keys: string[]) {
    this.#kept = new Set([...this.#kept, ...keys]);
    for (const listener of this.#listeners) listener();
  }

  #match() {
    const account = savedAccount()?.id ?? null;
    if (account === this.#account) return;
    this.#account = account;
    if (this.#kept.size > 0) {
      this.#kept = NONE;
      for (const listener of this.#listeners) listener();
    }
    if (account) void this.#read(account);
  }

  async #read(account: string) {
    const notes = await this.#keeping().then(
      (keeping) => keeping.keptAnswers(),
      () => [],
    );
    // Added, not replaced: one may have been kept while the list was on its way.
    if (account === this.#account) this.#put(notes.map((note) => this.keyOf({ text: note.text, day: note.answered_on })));
  }
}

/** The page's list; the account's code loads with the first answer of someone signed in. */
export const answers = new AnswerStore(() => import("./keeping"));
