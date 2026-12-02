/**
 * Turnstile tokens for the advisor (SPEC 12 §4): one fresh token for every message.
 *
 * The widget runs in invisible mode with `execution: "execute"`: nothing shows and nothing
 * runs until a message is sent. Tokens are single use and expire after 300 s, so each send
 * resets the widget and asks again. The Worker checks the token before the API sees the
 * message (worker/bridge.ts).
 */

export const TURNSTILE_SCRIPT = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
// Long enough for a challenge the person has to click (a managed widget), short enough that a
// stuck one does not keep the send button busy forever.
export const TOKEN_TIMEOUT_MS = 30_000;

type RenderOptions = {
  sitekey: string;
  execution: "execute";
  appearance: "interaction-only";
  // The page asks again on the next message; Turnstile's own retries would only add waits.
  retry: "never";
  callback: (token: string) => void;
  // Returning true tells Turnstile the error was handled, so it does not log it as well.
  "error-callback": () => boolean;
  "expired-callback": () => void;
  "timeout-callback": () => void;
};

/** The part of Cloudflare's window.turnstile this page uses. */
export type TurnstileApi = {
  render(container: HTMLElement, options: RenderOptions): string | null | undefined;
  execute(widgetId: string): void;
  reset(widgetId: string): void;
};

declare global {
  interface Window {
    turnstile?: TurnstileApi;
  }
}

let loading: Promise<TurnstileApi> | null = null;

/** Load Cloudflare's script once per page; rejects when it cannot load. */
export function loadTurnstile(): Promise<TurnstileApi> {
  if (window.turnstile) return Promise.resolve(window.turnstile);
  loading ??= new Promise<TurnstileApi>((resolve, reject) => {
    const script = document.createElement("script");
    script.src = TURNSTILE_SCRIPT;
    script.async = true;
    script.onload = () => (window.turnstile ? resolve(window.turnstile) : reject(new Error("no turnstile")));
    script.onerror = () => reject(new Error("turnstile did not load"));
    document.head.append(script);
  }).catch((error: unknown) => {
    loading = null; // the next message tries to load it again
    throw error;
  });
  return loading;
}

/** Hands out one fresh token per call, from a widget rendered once in `container`. */
export class TurnstileTokens {
  readonly #siteKey: string;
  readonly #container: () => HTMLElement | null;
  readonly #load: () => Promise<TurnstileApi>;
  readonly #timeoutMs: number;
  #widgetId: string | null = null;
  #settle: ((token: string | null) => void) | null = null;

  constructor(
    siteKey: string,
    container: () => HTMLElement | null,
    load: () => Promise<TurnstileApi> = loadTurnstile,
    timeoutMs = TOKEN_TIMEOUT_MS,
  ) {
    this.#siteKey = siteKey;
    this.#container = container;
    this.#load = load;
    this.#timeoutMs = timeoutMs;
  }

  /** A new token, or null when Turnstile fails, cannot load or takes too long. Never rejects. */
  async token(): Promise<string | null> {
    let api: TurnstileApi;
    try {
      api = await this.#load();
    } catch {
      return null;
    }
    return new Promise<string | null>((resolve) => {
      const timer = setTimeout(() => this.#finish(null), this.#timeoutMs);
      this.#settle = (token) => {
        clearTimeout(timer);
        resolve(token);
      };
      try {
        if (this.#widgetId === null) {
          const container = this.#container();
          if (!container) return this.#finish(null);
          const id = api.render(container, this.#options());
          if (!id) return this.#finish(null);
          this.#widgetId = id;
        } else {
          // The last token was spent (or expired): a reset makes room for a new one.
          api.reset(this.#widgetId);
        }
        api.execute(this.#widgetId);
      } catch {
        this.#finish(null);
      }
    });
  }

  #options(): RenderOptions {
    return {
      sitekey: this.#siteKey,
      execution: "execute",
      appearance: "interaction-only",
      retry: "never",
      callback: (token) => this.#finish(token),
      "error-callback": () => {
        this.#finish(null);
        return true;
      },
      "expired-callback": () => this.#finish(null),
      "timeout-callback": () => this.#finish(null),
    };
  }

  #finish(token: string | null) {
    const settle = this.#settle;
    this.#settle = null;
    settle?.(token);
  }
}
