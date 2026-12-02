import { describe, expect, it, vi } from "vitest";

import { type TurnstileApi, TurnstileTokens } from "../../src/lib/advisor/turnstile";

type Options = Parameters<TurnstileApi["render"]>[1];

/** A fake window.turnstile; `outcome` says what each execute does. */
function fakeTurnstile(outcome: (options: Options, run: number) => void) {
  let options: Options | null = null;
  let runs = 0;
  const api = {
    render: vi.fn((_container: HTMLElement, given: Options) => {
      options = given;
      return "widget-1";
    }),
    execute: vi.fn(() => {
      runs += 1;
      if (options) outcome(options, runs);
    }),
    reset: vi.fn(),
  };
  return api;
}

const container = {} as HTMLElement;

describe("TurnstileTokens", () => {
  it("renders once in execute mode and hands out a new token per call", async () => {
    const api = fakeTurnstile((options, run) => options.callback(`token-${run}`));
    const tokens = new TurnstileTokens("site-key", () => container, async () => api);
    expect(await tokens.token()).toBe("token-1");
    expect(await tokens.token()).toBe("token-2");
    expect(api.render).toHaveBeenCalledTimes(1);
    const options = api.render.mock.calls[0]?.[1];
    expect(options).toMatchObject({
      sitekey: "site-key",
      execution: "execute",
      appearance: "interaction-only",
      retry: "never",
    });
    // A spent token is reset before the next one is asked for.
    expect(api.reset).toHaveBeenCalledTimes(1);
    expect(api.reset).toHaveBeenCalledWith("widget-1");
    expect(api.execute).toHaveBeenCalledTimes(2);
  });

  it.each([
    ["an error", (options: Options) => options["error-callback"]()],
    ["an expired token", (options: Options) => options["expired-callback"]()],
    ["a challenge that timed out", (options: Options) => options["timeout-callback"]()],
  ])("gives null on %s", async (_, outcome) => {
    const api = fakeTurnstile(outcome);
    const tokens = new TurnstileTokens("site-key", () => container, async () => api);
    expect(await tokens.token()).toBeNull();
  });

  it("tells Turnstile an error was handled", () => {
    const api = fakeTurnstile(() => {});
    const tokens = new TurnstileTokens("site-key", () => container, async () => api, 50);
    void tokens.token();
    return vi.waitFor(() => {
      const options = api.render.mock.calls[0]?.[1];
      expect(options?.["error-callback"]()).toBe(true);
    });
  });

  it("gives null when the script cannot load, and tries again next time", async () => {
    const api = fakeTurnstile((options) => options.callback("token"));
    const load = vi
      .fn<() => Promise<TurnstileApi>>()
      .mockRejectedValueOnce(new Error("blocked"))
      .mockResolvedValue(api);
    const tokens = new TurnstileTokens("site-key", () => container, load);
    expect(await tokens.token()).toBeNull();
    expect(await tokens.token()).toBe("token");
  });

  it("gives null without a container to render in", async () => {
    const api = fakeTurnstile((options) => options.callback("token"));
    const tokens = new TurnstileTokens("site-key", () => null, async () => api);
    expect(await tokens.token()).toBeNull();
    expect(api.render).not.toHaveBeenCalled();
  });

  it("gives null when the challenge never answers", async () => {
    vi.useFakeTimers();
    try {
      const api = fakeTurnstile(() => {});
      const tokens = new TurnstileTokens("site-key", () => container, async () => api, 1000);
      const pending = tokens.token();
      await vi.advanceTimersByTimeAsync(1000);
      expect(await pending).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });
});
