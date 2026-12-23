import { describe, expect, it } from "vitest";
import { type Browser, countEvent, countPrompt, SENT_KEY } from "../../src/lib/events";
import { EVENT_KINDS, parseEvent } from "../../worker/bridge";

/** sessionStorage in a Map; `blocked` makes every call fail. */
function storage(blocked = false): Storage {
  const values = new Map<string, string>();
  const guard = () => {
    if (blocked) throw new Error("blocked");
  };
  return {
    getItem: (key: string) => (guard(), values.get(key) ?? null),
    setItem: (key: string, value: string) => (guard(), void values.set(key, value)),
    removeItem: (key: string) => void values.delete(key),
    clear: () => values.clear(),
    key: () => null,
    length: 0,
  };
}

function browser(changes: Partial<Browser> = {}) {
  const sent: { url: string; body: Blob }[] = [];
  const value: Browser = {
    apiUrl: "/api",
    storage: storage(),
    visible: () => true,
    beacon: (url, body) => {
      sent.push({ url, body });
      return true;
    },
    ...changes,
  };
  return { value, sent };
}

// The page's own memory outlives a test, so each one uses its own project.
describe("countPrompt", () => {
  it("sends the reason once per session, in the form the bridge accepts", async () => {
    const { value, sent } = browser();
    expect(countPrompt("advisor_quota", value)).toBe(true);
    expect(countPrompt("advisor_quota", value)).toBe(false);
    expect(countPrompt("header", value)).toBe(true);
    const body = (await sent[0]?.body.text()) ?? "";
    expect(body).toBe('{"site":"auth_prompt","detail":"advisor_quota"}');
    expect(parseEvent(body)).toBe(body);
    expect(sent).toHaveLength(2);
  });

  it("counts nothing from a hidden tab", () => {
    const { value, sent } = browser({ visible: () => false });
    expect(countPrompt("advisor_budget", value)).toBe(false);
    expect(sent).toEqual([]);
  });
});

describe("countEvent", () => {
  it("sends the project and the kind, and nothing else", async () => {
    const { value, sent } = browser();
    expect(countEvent("uno", "whatsapp", value)).toBe(true);
    expect(sent[0]?.url).toBe("/api/events");
    expect(sent[0]?.body.type).toBe("application/json");
    expect(await sent[0]?.body.text()).toBe('{"project":"uno","kind":"whatsapp"}');
  });

  it("sends each project and kind once per session", () => {
    const { value, sent } = browser();
    expect(countEvent("dos", "site", value)).toBe(true);
    expect(countEvent("dos", "site", value)).toBe(false);
    expect(countEvent("dos", "tour", value)).toBe(true);
    expect(countEvent("dos-b", "site", value)).toBe(true);
    expect(sent).toHaveLength(3);
  });

  it("remembers what another page of the session sent", () => {
    const { value, sent } = browser();
    value.storage?.setItem(SENT_KEY, '["tres:view"]');
    expect(countEvent("tres", "view", value)).toBe(false);
    expect(sent).toEqual([]);
  });

  it("sends nothing from a hidden tab, and may later", () => {
    let visible = false;
    const { value } = browser({ visible: () => visible });
    expect(countEvent("cuatro", "view", value)).toBe(false);
    visible = true;
    expect(countEvent("cuatro", "view", value)).toBe(true);
  });

  it("still counts once when sessionStorage is blocked or broken", () => {
    const { value } = browser({ storage: storage(true) });
    expect(countEvent("cinco", "view", value)).toBe(true);
    expect(countEvent("cinco", "view", value)).toBe(false);
    const broken = browser();
    broken.value.storage?.setItem(SENT_KEY, "{not json");
    expect(countEvent("cinco-b", "view", broken.value)).toBe(true);
  });

  it("forgets an event the browser did not take, and never throws", () => {
    expect(countEvent("seis", "view", browser({ beacon: () => false }).value)).toBe(false);
    const failing = browser({
      beacon: () => {
        throw new Error("no beacon");
      },
    });
    expect(countEvent("seis", "view", failing.value)).toBe(false);
    expect(countEvent("seis", "view", browser().value)).toBe(true);
  });

  it("does nothing without an API", () => {
    expect(countEvent("siete", "view", browser({ apiUrl: undefined }).value)).toBe(false);
  });

  it("knows the kinds the Worker lets through", () => {
    for (const kind of EVENT_KINDS) expect(countEvent("ocho", kind, browser().value)).toBe(true);
  });
});
