// What the account keeps (SPEC 17b, part B): the browser's marks, the two versions in words and what
// "Guardar en mi cuenta" does, with the API and the windows faked.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AnswerStore } from "../../src/lib/account/answers";
import { AccountClient, type Permission, type Result } from "../../src/lib/account/api";
import { type Here, settle, type Thing } from "../../src/lib/account/keeping";
import {
  isSeen,
  type Kept,
  markAdvisorAsked,
  markSeen,
  MARKS_KEY,
  sameSimulation,
  statusOf,
  wasAdvisorAsked,
} from "../../src/lib/account/kept";
import { ACCOUNT_KEY, SESSION_KEY } from "../../src/lib/account/session";
import {
  profileVersions,
  simulationForApi,
  simulationFrom,
  simulationRows,
  simulationVersions,
} from "../../src/lib/account/simulation";
import { linkPolicy, linksIn } from "../../src/lib/advisor/links";
import { EMPTY_FINANCES, type StoredFinances } from "../../src/lib/finances-store";
import type { ReferenceRate } from "../../src/lib/reference-rate";
import { MemoryStorage } from "./memory-storage";

const windows = vi.hoisted(() => ({ showVersions: vi.fn(), showPermission: vi.fn() }));
const messages = vi.hoisted(() => ({ showMessage: vi.fn() }));
const door = vi.hoisted(() => ({ openSignIn: vi.fn() }));
vi.mock("@/components/saved/windows", () => windows);
vi.mock("@/components/follow/windows", () => messages);
vi.mock("../../src/lib/account/open", () => door);
vi.mock("../../src/lib/account/config", async (original) => ({
  ...(await original<typeof import("../../src/lib/account/config")>()),
  accountsConfig: () => ({ apiUrl: "/api" }),
}));

const ID = "0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d";
const REFERENCE = {
  vis: { rateEaPct: 11, loans: 100 },
  noVis: { rateEaPct: 15.45, loans: 100 },
  cutOff: "2026-12-12",
  fetchedOn: "2026-12-24",
  source: "x",
  sourceUrl: "https://x",
} as ReferenceRate;
const HERE: StoredFinances = { ...EMPTY_FINANCES, incomeCop: 8_000_000, savingsCop: 90_000_000 };
const THERE: StoredFinances = { ...EMPTY_FINANCES, incomeCop: 7_200_000, savingsCop: 75_000_000 };
const NOTICE = { version: 1, hash: "a".repeat(64), html: "", checkboxes: ["Autorizo"], policyVersion: 5 };

let storage: MemoryStorage;

const signIn = (id = ID) => {
  storage.setItem(SESSION_KEY, JSON.stringify({ access_token: "a.b.c", expires_at: 2_000_000_000 }));
  storage.setItem(ACCOUNT_KEY, JSON.stringify({ id, displayName: "Ana" }));
};

beforeEach(() => {
  storage = new MemoryStorage();
  vi.stubGlobal("window", Object.assign(new EventTarget(), { localStorage: storage }));
  vi.clearAllMocks();
});
afterEach(() => vi.unstubAllGlobals());

describe("the marks of this browser", () => {
  it("belong to an account and hold dates, never an amount", () => {
    markSeen("simulation", "2026-12-24T15:00:00Z");
    expect(storage.getItem(MARKS_KEY)).toBeNull(); // nobody is signed in
    signIn();
    markSeen("simulation", "2026-12-24T15:00:00Z");
    markAdvisorAsked();
    expect(JSON.parse(storage.getItem(MARKS_KEY)!)).toEqual({
      account: ID,
      simulation: "2026-12-24T15:00:00Z",
      advisorAsked: true,
    });
    expect(isSeen("simulation", "2026-12-24T15:00:00Z")).toBe(true);
    expect(isSeen("simulation", "2026-12-25T15:00:00Z")).toBe(false);
    expect(isSeen("profile", "2026-12-24T15:00:00Z")).toBe(false);
    signIn("99999999-4e5f-4a6b-8c7d-9e0f1a2b3c4d");
    expect(isSeen("simulation", "2026-12-24T15:00:00Z")).toBe(false);
    expect(wasAdvisorAsked()).toBe(false);
  });

  it("tell the three states of the save line", () => {
    const kept: Kept<StoredFinances> = { value: THERE, savedAt: "2026-12-10T15:00:00Z" };
    expect(statusOf(HERE, null, false, sameSimulation)).toBe("unsaved");
    expect(statusOf({ ...THERE, updatedAt: "2026-12-24T15:00:00Z" }, kept, true, sameSimulation)).toBe("saved");
    expect(statusOf(HERE, kept, true, sameSimulation)).toBe("changed");
    expect(statusOf(HERE, kept, false, sameSimulation)).toBe("unsaved"); // two versions, nobody chose
    expect(statusOf(null, kept, true, sameSimulation)).toBe("saved"); // forgotten here
  });
});

describe("a simulation in the account", () => {
  it("goes and comes back the same, with the API's decimals as text", () => {
    const own: StoredFinances = {
      ...HERE,
      housing: "vis",
      monthsToDelivery: 24,
      rate: { source: "custom", eaPct: 12.35 },
      downPaymentPct: 20.5,
    };
    for (const finances of [HERE, own]) {
      const sent = simulationForApi(finances);
      const back = simulationFrom({
        ...sent,
        rate_ea_pct: sent.rate_ea_pct === null ? null : String(sent.rate_ea_pct),
        down_payment_pct: String(sent.down_payment_pct),
        saved_at: "2026-12-24T15:00:00Z",
      });
      expect(sameSimulation(back.value, finances)).toBe(true);
    }
    expect(simulationForApi(HERE)).not.toHaveProperty("updatedAt");
  });

  it("is shown with what it can buy at today's rate", () => {
    expect(simulationRows(HERE, REFERENCE).map(([label, value]) => `${label}: ${value}`.replaceAll("\u00a0", " "))).toEqual([
      "Ingreso del hogar: $ 8.000.000",
      "Ahorro: $ 90.000.000",
      "Vivienda: No VIS",
      "Crédito: 20 años, 30 % de cuota inicial",
      "Puedes comprar hasta: $ 300.000.000",
    ]);
    expect(simulationRows({ ...HERE, savingsCop: null }, REFERENCE).at(-1)?.[1]).toBe("Sin escribir");
  });

  it("beside the browser's says what differs, what does not and which is newer", () => {
    const kept = { value: THERE, savedAt: "2026-12-10T15:00:00Z" };
    const same = simulationVersions(kept, HERE, "2026-12-24T15:00:00Z", REFERENCE);
    expect([same.account.day, same.account.newest]).toEqual(["10 dic 2026", false]);
    expect([same.browser.day, same.browser.newest]).toEqual(["24 dic 2026", true]);
    expect(same.browser.rows.map(([label]) => label)).toEqual(["Ingreso", "Ahorro", "Puedes comprar hasta"]);
    expect(same.equal?.replaceAll("\u00a0", " ")).toBe("Lo demás es igual: No VIS, 20 años y 30 % de cuota inicial.");

    const other = simulationVersions(kept, { ...HERE, years: 15, monthsToDelivery: 1 }, null, REFERENCE);
    expect(other.browser.rows.map(([label]) => label)).toEqual([
      "Ingreso",
      "Ahorro",
      "Plazo",
      "Entrega",
      "Puedes comprar hasta",
    ]);
    // Without a date here nobody can say which one is newer.
    expect([other.browser.day, other.browser.newest, other.account.newest]).toEqual([null, false, false]);
  });

  it("the profile uses the same window", () => {
    const { account, browser, equal, choose } = profileVersions(
      { value: { incomeBracket: "up_to_2", caja: "comfama" }, savedAt: "2026-12-24T15:00:00Z" },
      { incomeBracket: "over_4", caja: "comfama" },
      "2026-12-10T15:00:00Z",
    );
    expect(account.newest).toBe(true);
    expect(browser.rows).toEqual([
      ["Ingresos del hogar", "Más de 4 salarios mínimos"],
      ["Caja", "Comfama"],
    ]);
    expect([equal, choose]).toEqual([null, "Usar este perfil"]);
  });
});

describe("settle", () => {
  let kept: Kept<StoredFinances> | null;
  let saved: StoredFinances[];
  let permissions: Pick<Permission, "purpose_code" | "granted">[];
  let given: number;

  const here = (value: StoredFinances | null = HERE): (() => Here<StoredFinances>) => () => ({ value, changedAt: null });
  const thing: Thing<StoredFinances> = {
    kind: "simulation",
    question: "¿Guardamos tu simulación en tu cuenta?",
    read: async () => ({ ok: true, data: kept }),
    save: async (value) => {
      if (!permissions.at(-1)?.granted) return { ok: false, failure: "permission" };
      saved.push(value);
      kept = { value, savedAt: "2026-12-24T15:00:00Z" };
      return { ok: true, data: kept };
    },
    same: sameSimulation,
    versions: (now, value, at) => simulationVersions(now, value, at, REFERENCE),
  };

  beforeEach(() => {
    signIn();
    kept = null;
    saved = [];
    permissions = [];
    given = 0;
    vi.spyOn(AccountClient.prototype, "read").mockImplementation(
      async () => ({ ok: true, data: { permissions } }) as unknown as Awaited<ReturnType<AccountClient["read"]>>,
    );
    vi.spyOn(AccountClient.prototype, "givePermission").mockImplementation(async () => {
      given += 1;
      permissions = [...permissions, { purpose_code: "account_sync", granted: true }];
      return { ok: true, data: permissions.at(-1) } as Result<Permission>;
    });
  });
  afterEach(() => vi.restoreAllMocks());

  it("looking or asking saves nothing, even with the permission", async () => {
    permissions = [{ purpose_code: "account_sync", granted: true }];
    expect(await settle(thing, here(), "ask")).toEqual({ kept: null, seen: false });
    expect(await settle(thing, here(null), "look")).toEqual({ kept: null, seen: false });
    expect(saved).toEqual([]);
  });

  it("saving asks for the permission before anything is sent, and “Ahora no” sends nothing", async () => {
    windows.showPermission.mockResolvedValueOnce(false);
    expect(await settle(thing, here(), "save")).toEqual({ kept: null, seen: false });
    expect([saved, given]).toEqual([[], 0]);

    windows.showPermission.mockImplementationOnce(async ({ answer }) => answer(NOTICE));
    expect(await settle(thing, here(), "save")).toMatchObject({ kept: { value: HERE }, seen: true });
    expect([saved, given]).toEqual([[HERE], 1]);
    expect(isSeen("simulation", "2026-12-24T15:00:00Z")).toBe(true);

    // From then on it goes without a question.
    await settle(thing, here({ ...HERE, years: 15 }), "save");
    expect([windows.showPermission.mock.calls.length, saved.length]).toEqual([2, 2]);
    expect(windows.showVersions).not.toHaveBeenCalled(); // it was this browser's own version
  });

  it("a permission withdrawn elsewhere is asked again", async () => {
    permissions = [
      { purpose_code: "account_sync", granted: true },
      { purpose_code: "account_sync", granted: false },
    ];
    windows.showPermission.mockResolvedValueOnce(false);
    await settle(thing, here(), "save");
    expect(windows.showPermission).toHaveBeenCalledOnce();
    expect(saved).toEqual([]);
  });

  it("fills an empty browser with the account's, only to show it", async () => {
    kept = { value: THERE, savedAt: "2026-12-10T15:00:00Z" };
    expect(await settle(thing, here(null), "ask")).toEqual({ kept, seen: true, take: { value: THERE, chosen: false } });
    expect(windows.showVersions).not.toHaveBeenCalled();
  });

  it("with two versions the person chooses, and deciding later changes neither", async () => {
    permissions = [{ purpose_code: "account_sync", granted: true }];
    const account = { value: THERE, savedAt: "2026-12-10T15:00:00Z" };
    kept = account;
    expect(await settle(thing, here(), "look")).toEqual({ kept, seen: false });
    expect(windows.showVersions).not.toHaveBeenCalled();

    for (const mode of ["ask", "save"] as const) {
      windows.showVersions.mockResolvedValueOnce(null);
      expect(await settle(thing, here(), mode)).toEqual({ kept: account, seen: false });
    }
    expect(saved).toEqual([]);
    expect(isSeen("simulation", account.savedAt)).toBe(false);

    windows.showVersions.mockResolvedValueOnce("account");
    expect(await settle(thing, here(), "ask")).toEqual({ kept, seen: true, take: { value: THERE, chosen: true } });
    expect(saved).toEqual([]);

    storage.removeItem(MARKS_KEY);
    windows.showVersions.mockResolvedValueOnce("browser");
    expect(await settle(thing, here(), "ask")).toMatchObject({ kept: { value: HERE }, seen: true });
    expect(saved).toEqual([HERE]);
  });

  it("without a session signs in first, and closing that window does nothing", async () => {
    storage.clear();
    door.openSignIn.mockResolvedValueOnce(null);
    expect(await settle(thing, here(), "save")).toBeNull();
    expect(door.openSignIn).toHaveBeenCalledWith({ reason: "sync" });
    expect([saved, messages.showMessage.mock.calls]).toEqual([[], []]);
  });

  it("says why it could not save, and stays quiet when it was only looking", async () => {
    const down: Thing<StoredFinances> = { ...thing, read: async () => ({ ok: false, failure: "unavailable" }) };
    expect(await settle(down, here(), "look")).toBeNull();
    expect(messages.showMessage).not.toHaveBeenCalled();
    expect(await settle(down, here(), "save")).toBeNull();
    expect(messages.showMessage).toHaveBeenCalledWith(expect.stringContaining("Revisa tu conexión"));
  });
});

describe("the client", () => {
  const clientWith = (response: Response) => {
    const requests: { url: string; init: RequestInit }[] = [];
    const client = new AccountClient(
      "/api",
      async () => ({ ok: true, token: "t" }),
      (async (url: string, init: RequestInit) => {
        requests.push({ url, init });
        return response;
      }) as typeof fetch,
    );
    return { client, requests };
  };

  it("reads a 403 on what needs the permission as the missing permission", async () => {
    const refused = () => Response.json({ detail: "x" }, { status: 403 });
    expect(await clientWith(refused()).client.saveSimulation(simulationForApi(HERE))).toEqual({
      ok: false,
      failure: "permission",
    });
    expect(await clientWith(refused()).client.saveProfile({ income_bracket: "up_to_2", caja: "none" })).toEqual({
      ok: false,
      failure: "permission",
    });
  });

  it("sends the amounts in the body, never in the address", async () => {
    const { client, requests } = clientWith(Response.json({}));
    await client.saveSimulation(simulationForApi(HERE));
    expect(requests[0]?.url).toBe("/api/me/finances");
    expect(JSON.parse(String(requests[0]?.init.body))).toEqual({
      income_cop: 8_000_000,
      savings_cop: 90_000_000,
      vis: false,
      months_to_delivery: null,
      rate_ea_pct: null,
      years: 20,
      down_payment_pct: 30,
    });
  });
});

describe("the saved answers", () => {
  const answer = { text: "Hay dos proyectos.", day: "2026-12-24", projects: ["velvet"] };

  it("are known by their text and day, asked once per account, and forgotten on leaving", async () => {
    signIn();
    const keptAnswers = vi.fn(async () => [
      { id: "1", text: answer.text, answered_on: answer.day, projects: [], saved_at: "2026-12-24T15:00:00Z" },
    ]);
    const store = new AnswerStore(async () => ({ keptAnswers, keepAnswer: async () => true }));
    const stops = [store.subscribe(() => {}), store.subscribe(() => {})];
    await vi.waitFor(() => expect(store.snapshot().has(store.keyOf(answer))).toBe(true));
    expect(keptAnswers).toHaveBeenCalledOnce();
    expect(store.snapshot().has(store.keyOf({ ...answer, day: "2026-12-25" }))).toBe(false);
    storage.clear();
    window.dispatchEvent(new Event("sobreplano:cuenta"));
    expect(store.snapshot().size).toBe(0);
    stops.forEach((stop) => stop());
  });

  it("stay unsaved when the account did not take them", async () => {
    const store = new AnswerStore(async () => ({ keptAnswers: async () => [], keepAnswer: async () => false }));
    await store.keep(answer);
    expect(store.snapshot().size).toBe(0);
  });
});

describe("linksIn", () => {
  it("finds the official links of an answer, and none the policy refuses", () => {
    const policy = linkPolicy(["minvivienda.gov.co"]);
    const text = "El tope es [este](https://www.minvivienda.gov.co/norma/1) y [no](https://malo.example/) ni [ficha](/proyectos/velvet/).";
    expect(linksIn(text, policy).map((link) => link.href)).toEqual(["https://www.minvivienda.gov.co/norma/1"]);
    expect(linksIn("Sin enlaces.", policy)).toEqual([]);
  });
});
