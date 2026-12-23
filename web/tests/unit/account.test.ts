import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AccountClient, type AccountNotice } from "../../src/lib/account/api";
import { failureOf, firstName } from "../../src/lib/account/auth";
import { isInAppBrowser, makeNonce } from "../../src/lib/account/google";
import { countdown, failureText, signInMethodsText } from "../../src/lib/account/labels";
import {
  ACCOUNT_KEY,
  forgetAccount,
  initialOf,
  isFresh,
  onAccountChange,
  saveAccount,
  savedAccount,
  savedToken,
  SESSION_KEY,
  type Token,
} from "../../src/lib/account/session";
import { loadAccountNotice } from "../../src/lib/privacy-texts";
import { MemoryStorage } from "./memory-storage";

const ID = "0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d";
const ME = {
  id: ID,
  display_name: "Ana",
  email: "ana@ejemplo.com",
  sign_in_methods: ["email"],
  permissions: [],
  created_at: "2026-12-23T15:00:00Z",
};

let storage: MemoryStorage;

beforeEach(() => {
  storage = new MemoryStorage();
  vi.stubGlobal("window", Object.assign(new EventTarget(), { localStorage: storage }));
});
afterEach(() => vi.unstubAllGlobals());

const signIn = (expiresAt = 2_000_000_000) =>
  storage.setItem(SESSION_KEY, JSON.stringify({ access_token: "a.b.c", expires_at: expiresAt }));

describe("the session on this browser", () => {
  it("is an account only with both keys: a session alone never finished the last screen", () => {
    expect(savedAccount()).toBeNull();
    signIn();
    expect(savedToken()).toEqual({ token: "a.b.c", expiresAt: 2_000_000_000 });
    expect(savedAccount()).toBeNull();
    saveAccount({ id: ID, displayName: "Ana" });
    expect(savedAccount()).toEqual({ id: ID, displayName: "Ana" });
    storage.removeItem(SESSION_KEY);
    expect(savedAccount()).toBeNull();
  });

  it("survives broken or foreign values", () => {
    storage.setItem(SESSION_KEY, "{not json");
    storage.setItem(ACCOUNT_KEY, JSON.stringify({ id: 3, displayName: "" }));
    expect(savedToken()).toBeNull();
    expect(savedAccount()).toBeNull();
  });

  it("renews a token that would expire on the way", () => {
    const now = new Date(1_000_000_000);
    expect(isFresh({ token: "t", expiresAt: 1_000_061 }, now)).toBe(true);
    expect(isFresh({ token: "t", expiresAt: 1_000_060 }, now)).toBe(false);
  });

  it("tells the page when the account changes, here or in another tab", () => {
    const heard = vi.fn();
    const stop = onAccountChange(heard);
    saveAccount({ id: ID, displayName: "Ana" });
    forgetAccount();
    expect(storage.length).toBe(0);
    window.dispatchEvent(Object.assign(new Event("storage"), { key: ACCOUNT_KEY }));
    window.dispatchEvent(Object.assign(new Event("storage"), { key: "sobreplano.asesor.v1" }));
    expect(heard).toHaveBeenCalledTimes(3);
    stop();
    forgetAccount();
    expect(heard).toHaveBeenCalledTimes(3);
  });

  it("takes the initial by letter, in capitals", () => {
    expect(initialOf(" ángela")).toBe("Á");
    expect(initialOf("😀 Ana")).toBe("😀");
    expect(initialOf("")).toBe("");
  });
});

describe("AccountClient", () => {
  function clientWith(responses: (Response | Error)[], tokens: Token[] = []) {
    const requests: { url: string; init: RequestInit }[] = [];
    const renewals: boolean[] = [];
    const client = new AccountClient(
      "/api",
      async (renew) => {
        renewals.push(renew);
        return tokens.shift() ?? { ok: true, token: renew ? "renewed" : "stored" };
      },
      (async (url: string, init: RequestInit) => {
        requests.push({ url, init });
        const next = responses.shift();
        if (!next || next instanceof Error) throw next ?? new Error("no more responses");
        return next;
      }) as typeof fetch,
    );
    return { client, requests, renewals };
  }
  const bearer = (init: RequestInit) => (init.headers as Record<string, string>).authorization;

  it("reads the account and remembers its name for the header", async () => {
    signIn();
    const { client, requests } = clientWith([Response.json(ME)]);
    expect(await client.read()).toEqual({ ok: true, data: ME });
    expect(requests[0]?.url).toBe("/api/me");
    expect(bearer(requests[0]!.init)).toBe("Bearer stored");
    expect(savedAccount()).toEqual({ id: ID, displayName: "Ana" });
  });

  it("renews the session once on a 401, and gives up on the second", async () => {
    const refused = () => Response.json({ detail: "invalid token" }, { status: 401 });
    const once = clientWith([refused(), Response.json(ME)]);
    expect((await once.client.read()).ok).toBe(true);
    expect(once.requests.map(({ init }) => bearer(init))).toEqual(["Bearer stored", "Bearer renewed"]);
    const twice = clientWith([refused(), refused()]);
    expect(await twice.client.read()).toEqual({ ok: false, failure: "signed-out" });
    expect(twice.requests).toHaveLength(2);
  });

  it.each([
    [403, "recent-sign-in"],
    [404, "no-account"],
    [422, "invalid"],
    [429, "limit"],
    [503, "unavailable"],
  ])("a %i is %s", async (status, failure) => {
    const { client } = clientWith([Response.json({ detail: "x" }, { status })]);
    expect(await client.delete()).toEqual({ ok: false, failure });
  });

  it("without a session asks nothing; without a connection says so", async () => {
    const out = clientWith([], [{ ok: false, reason: "signed-out" }]);
    expect(await out.client.read()).toEqual({ ok: false, failure: "signed-out" });
    expect(out.requests).toHaveLength(0);
    const down = clientWith([new TypeError("network")]);
    expect(await down.client.read()).toEqual({ ok: false, failure: "unavailable" });
  });

  it("creates the account with the notice as it was shown", async () => {
    const notice: AccountNotice = { version: 1, hash: "f".repeat(64), html: "", checkboxes: ["a", "b"], policyVersion: 3 };
    const { client, requests } = clientWith([Response.json(ME, { status: 201 })]);
    await client.open("Ana", "advisor_quota", notice);
    expect(requests[0]?.init.method).toBe("POST");
    expect(JSON.parse(String(requests[0]?.init.body))).toEqual({
      display_name: "Ana",
      reason: "advisor_quota",
      purpose_version: 1,
      notice_version: 1,
      notice_hash: "f".repeat(64),
      policy_version: 3,
      granted: true,
      age_confirmed: true,
      locale: "es",
    });
  });
});

describe("Supabase's errors, as the window says them", () => {
  it("reads the wait from the message, and 60 s without it", () => {
    const message = "For security purposes, you can only request this after 42 seconds.";
    const failure = failureOf({ code: "over_email_send_rate_limit", status: 429, message });
    expect(failureText(failure)).toBe("Pediste varios códigos. Espera 42 segundos y vuelve a intentar.");
    expect(failureOf({ code: "over_email_send_rate_limit", status: 429, message: "" })).toEqual({ kind: "wait", seconds: 60 });
    expect(failureText({ kind: "wait", seconds: 1 })).toContain("Espera 1 segundo y");
  });

  it("tells a bad code, Turnstile and everything else apart", () => {
    const of = (code: string, status: number) => failureText(failureOf({ code, status, message: "" }));
    expect(of("otp_expired", 403)).toBe("El código no es válido o ya venció. Pide uno nuevo.");
    expect(of("captcha_failed", 400)).toBe("No pudimos comprobar que eres una persona. Vuelve a intentar.");
    expect(of("unexpected_failure", 500)).toBe("No pudimos continuar. Revisa tu conexión y vuelve a intentar.");
  });

  it("suggests Google's first name", () => {
    expect(firstName({ given_name: "Ana", full_name: "Ana María Pérez" })).toBe("Ana");
    expect(firstName({ full_name: "Ana María Pérez" })).toBe("Ana");
    expect(firstName({ name: 3 })).toBe("");
    expect(firstName(undefined)).toBe("");
  });
});

describe("Google's button", () => {
  it.each([
    ["Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 Mobile/22B83 Instagram 360.0.0.30.109", true],
    ["Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 Mobile/22B83 [FBAN/FBIOS;FBAV/490.0.0]", true],
    ["Mozilla/5.0 (Linux; Android 15; Pixel 8; wv) AppleWebKit/537.36 Version/4.0 Chrome/131.0 Mobile Safari/537.36", true],
    ["Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) Mobile/22B83 musical_ly_37.3.0 BytedanceWebview/d8a21c6", true],
    ["Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36", false],
    ["Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 Version/18.1 Mobile/15E148 Safari/604.1", false],
  ])("%s → in another app: %s", (agent, inApp) => expect(isInAppBrowser(agent)).toBe(inApp));

  it("gives Google the hash of the nonce that Supabase gets", async () => {
    const { value, hash } = await makeNonce();
    const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
    expect(hash).toBe(Buffer.from(digest).toString("hex"));
    expect((await makeNonce()).value).not.toBe(value);
  });
});

describe("texts", () => {
  it("says how the person signs in, and the countdown", () => {
    expect(signInMethodsText(["email"])).toBe("Con un código que enviamos a tu correo.");
    expect(signInMethodsText(["google"])).toBe("Con Google o con un código que enviamos a tu correo.");
    expect(signInMethodsText(["email", "google"])).toBe("Con Google o con un código que enviamos a tu correo.");
    expect([countdown(59), countdown(5)]).toEqual(["0:59", "0:05"]);
  });

  it("gives the window the notice whose hash the database knows (migration 0017)", async () => {
    const notice = await loadAccountNotice();
    expect(notice).toMatchObject({
      version: 1,
      hash: "76f98214b84ef30f49c3ce1fe533ef9e834e1a0925a43a916205859b8ab86a94",
      policyVersion: 3,
    });
    expect(notice.checkboxes).toHaveLength(2);
    expect(notice.html).not.toContain("[ ]");
  });
});
