import { beforeEach, describe, expect, it, vi } from "vitest";

import { AccountClient, type AlertNotice, type Follow, type SavedSearch } from "../../src/lib/account/api";
import { arrangeFollowed, changeText, countFollowed, type Followed } from "../../src/lib/account/changes";
import { FollowStore } from "../../src/lib/account/follow-store";
import { filtersOf, NAME_MAX, searchName, stateOf } from "../../src/lib/account/saved-search";
import { forgetAccount, saveAccount, SESSION_KEY } from "../../src/lib/account/session";
import { isWageSeason } from "../../src/lib/account/topics";
import { isAboutSubsidies } from "../../src/lib/advisor/labels";
import { DEFAULT_SEARCH, parseSearch, type SearchItem, serializeSearch } from "../../src/lib/search";
import { loadAlertNotice } from "../../src/lib/privacy-texts";
import { MemoryStorage } from "./memory-storage";

const plain = (text: string) => text.replaceAll("\u00a0", " ");

let storage: MemoryStorage;
beforeEach(() => {
  storage = new MemoryStorage();
  vi.stubGlobal("window", Object.assign(new EventTarget(), { localStorage: storage }));
  return () => vi.unstubAllGlobals();
});
const signIn = (id: string) => {
  storage.setItem(SESSION_KEY, JSON.stringify({ access_token: "a.b.c", expires_at: 2_000_000_000 }));
  saveAccount({ id, displayName: "Ana" });
};

const followOf = (slug: string, last_change: Follow["last_change"] = null, followed_at = "2026-12-20T15:00:00Z"): Follow => ({
  slug,
  followed_at,
  last_change,
});
const ok = { ok: true, data: undefined } as const;

describe("the hearts of a page", () => {
  const fake = (slugs: string[]) => ({
    follows: vi.fn(async () => ({ ok: true as const, data: slugs.map((slug) => followOf(slug)) })),
    follow: vi.fn(async () => ok as Awaited<ReturnType<AccountClient["follow"]>>),
    unfollow: vi.fn(async () => ok as Awaited<ReturnType<AccountClient["unfollow"]>>),
  });

  it("asks nothing without a session, once with one, and forgets on the way out", async () => {
    const api = fake(["velvet"]);
    const store = new FollowStore(async () => api);
    const heard = vi.fn();
    store.subscribe(heard);
    store.subscribe(vi.fn());
    expect(api.follows).not.toHaveBeenCalled();
    signIn("ana");
    await vi.waitFor(() => expect([...store.snapshot()]).toEqual(["velvet"]));
    saveAccount({ id: "ana", displayName: "Ana María" }); // only the name
    expect(api.follows).toHaveBeenCalledTimes(1);
    forgetAccount();
    expect(store.snapshot().size).toBe(0);
    expect(heard).toHaveBeenCalled();
  });

  it("changes at once, and goes back when the API says no", async () => {
    signIn("ana");
    const api = fake([]);
    const store = new FollowStore(async () => api);
    store.subscribe(vi.fn());
    await vi.waitFor(() => expect(api.follows).toHaveResolved());
    api.follow.mockResolvedValueOnce({ ok: false, failure: "full" });
    const following = store.set("velvet", true);
    expect(store.snapshot().has("velvet")).toBe(true);
    expect(await following).toEqual({ ok: false, failure: "full" });
    expect(store.snapshot().has("velvet")).toBe(false);
  });

  it("keeps what was followed right after signing in, though the list read then is older", async () => {
    const api = fake(["old"]);
    let answer = () => {};
    api.follows.mockImplementationOnce(
      () => new Promise((resolve) => (answer = () => resolve({ ok: true, data: [followOf("old"), followOf("gone")] }))),
    );
    const store = new FollowStore(async () => api);
    store.subscribe(vi.fn());
    signIn("ana");
    await store.set("velvet", true);
    await store.set("gone", false);
    answer();
    await vi.waitFor(() => expect([...store.snapshot()].sort()).toEqual(["old", "velvet"]));
  });

  it("does not give one account the list of another", async () => {
    const api = fake(["of-luis"]);
    let answer = () => {};
    api.follows.mockImplementationOnce(
      () => new Promise((resolve) => (answer = () => resolve({ ok: true, data: [followOf("of-ana")] }))),
    );
    const store = new FollowStore(async () => api);
    store.subscribe(vi.fn());
    signIn("ana");
    signIn("luis");
    answer();
    await vi.waitFor(() => expect([...store.snapshot()]).toEqual(["of-luis"]));
  });
});

describe("the account's client", () => {
  it("takes an empty answer, a full account, and sends the answer to the notice whole", async () => {
    const replies = [
      new Response(null, { status: 204 }),
      new Response("{}", { status: 409 }),
      Response.json({ permission: "refused" }),
    ];
    const asked: Request[] = [];
    const client = new AccountClient("https://api.test", async () => ({ ok: true, token: "t" }), async (url, init) => {
      asked.push(new Request(url as string, init));
      return replies.shift() as Response;
    });
    expect(await client.follow("velvet")).toEqual({ ok: true, data: undefined });
    expect(await client.follow("otro")).toEqual({ ok: false, failure: "full" });
    const notice = (await loadAlertNotice()) as AlertNotice;
    const choices = { projects: true, searches: true, subsidy: false, wage: false, frequency: "weekly" as const };
    await client.saveAlerts({ ...choices, permission: "none", paused_reason: null } as typeof choices, {
      answer: { granted: false, notice },
    });
    expect(asked.map((request) => `${request.method} ${new URL(request.url).pathname}`)).toEqual([
      "PUT /me/follows/velvet",
      "PUT /me/follows/otro",
      "PUT /me/alerts",
    ]);
    expect(await asked[2]?.json()).toEqual({
      ...choices,
      resume: false,
      answer: {
        granted: false,
        purpose_version: 2,
        notice_version: 2,
        notice_hash: notice.hash,
        policy_version: notice.policyVersion,
        locale: "es",
      },
    });
  });
});

const item = (slug: string, changes: Partial<SearchItem> = {}): SearchItem => ({
  slug,
  name: slug,
  developer: { name: "Constructora Ejemplo", slug: "ejemplo" },
  municipality: "envigado",
  neighborhood: null,
  location: null,
  status: "current",
  launch: false,
  vis: false,
  lastObservedOn: "2026-12-18",
  coverImageUrl: null,
  units: [],
  projectFrom: { priceCop: 300_000_000, observedOn: "2026-12-18" },
  lastPrice: null,
  searchText: slug,
  ...changes,
});
type LastChange = NonNullable<Follow["last_change"]>;
const change = (kind: LastChange["kind"], changes: Partial<LastChange> = {}): LastChange => ({
  day: "2026-12-18",
  kind,
  unit: "Tipo A",
  area_m2: "56.16",
  old_price_cop: null,
  new_price_cop: null,
  ...changes,
});
const said = (last: Follow["last_change"], changes: Partial<SearchItem> = {}) => {
  const { title, detail } = changeText({ follow: followOf("velvet", last), item: item("velvet", changes) });
  return plain(`${title} | ${detail}`);
};

describe("what Siguiendo says of a project", () => {
  it("words each change with its day", () => {
    const up = change("price_up", { old_price_cop: 581_800_000, new_price_cop: 612_600_000 });
    expect(said(up)).toBe("Subió 5,3 % el 18 dic 2026 | El apartamento de 56,16 m² pasó de $ 581.800.000 a $ 612.600.000.");
    const own = change("price_down", { unit: null, area_m2: null, old_price_cop: 200_000_000, new_price_cop: 190_000_000 });
    expect(said(own)).toBe("Bajó 5,0 % el 18 dic 2026 | El precio desde pasó de $ 200.000.000 a $ 190.000.000.");
    expect(said(change("first_price", { unit: null, new_price_cop: 280_000_000 }))).toBe(
      "Publicó su precio el 18 dic 2026 | Desde $ 280.000.000.",
    );
    expect(said(change("unit_sold"))).toBe("Se vendió una tipología el 18 dic 2026 | La de 56,16 m².");
    expect(said(change("back"))).toBe("Volvió al catálogo el 18 dic 2026 | ");
  });

  it("says that a sold or withdrawn one no longer tells, whatever its last change", () => {
    const gone = "Ya no recibirás avisos, salvo que vuelva al catálogo.";
    expect(said(change("sold_out"), { status: "sold-out" })).toBe(`Vendido | ${gone}`);
    expect(said(null, { status: "withdrawn" })).toContain(gone);
  });

  it("says what one without a price waits for, and since when the others are followed", () => {
    const unpriced = { status: "price-pending", projectFrom: null } as const;
    const lastPrice = { priceCop: 1, observedOn: "2026-12-03" };
    expect(said(null, { ...unpriced, lastPrice })).toBe("Sin cambios | Te avisamos cuando vuelva a tener precio.");
    expect(said(null, unpriced)).toBe("Sin cambios | Te avisamos cuando tenga precio.");
    expect(said(null)).toBe("Sin cambios | Lo sigues desde el 20 dic 2026.");
  });

  it("filters, counts and orders", () => {
    const list: Followed[] = [
      { follow: followOf("b", null, "2026-12-22T15:00:00Z"), item: item("b", { projectFrom: null }) },
      { follow: followOf("a", null, "2026-12-01T15:00:00Z"), item: item("a") },
      { follow: followOf("c", change("sold_out")), item: item("c", { status: "sold-out", projectFrom: null }) },
    ];
    const slugs = (...how: ["todos" | "cambios" | "fuera", "cambio" | "precio" | "nombre"]) =>
      arrangeFollowed(list, ...how).map(({ item }) => item.slug);
    expect(countFollowed(list)).toEqual({ todos: 3, cambios: 1, fuera: 1 });
    expect(slugs("todos", "cambio")).toEqual(["c", "b", "a"]);
    expect(slugs("todos", "precio")).toEqual(["a", "b", "c"]);
    expect(slugs("fuera", "nombre")).toEqual(["c"]);
  });
});

describe("a saved search", () => {
  const state = parseSearch(
    new URLSearchParams("municipio=bello&precio_max=250000000&vis=1&orden=nombre&mapa=6.3,-75.5,12&mover=0"),
  );

  it("keeps the filters, and neither the order nor the map", () => {
    const back = stateOf(filtersOf(state) as SavedSearch["filters"]);
    expect(serializeSearch(back)).toBe("municipio=bello&precio_max=250000000&vis=1");
    expect(filtersOf(state)).not.toHaveProperty("sort");
  });

  it("gets a name that fits, from what it filters", () => {
    const named = (changes: Partial<typeof state>) => plain(searchName({ ...DEFAULT_SEARCH, ...changes }, new Map([["x", "Equis"]])));
    expect(plain(searchName(state, new Map()))).toBe("VIS en Bello, hasta $ 250 M");
    expect(named({ municipalities: ["bello", "itagui"], bedroomsMin: 3 })).toBe("Proyectos en Bello y Itagüí, 3+ alcobas");
    expect(named({ municipalities: ["bello", "itagui", "envigado"], launch: true })).toBe("Lanzamientos en 3 municipios");
    expect(named({ developer: "x", q: "poblado" })).toBe("Proyectos de Equis, “poblado”");
    const full = named({ developer: "x", q: "y".repeat(80), priceMin: 1e8, priceMax: 2e8, areaMin: 40, bathroomsMin: 2 });
    expect(full.length).toBeLessThanOrEqual(NAME_MAX);
    expect(full).not.toContain("yyy");
  });
});

describe("the news", () => {
  it("about the wage are offered in December and January, by the clock of Bogotá", () => {
    expect(isWageSeason(new Date("2026-12-01T04:59:00Z"))).toBe(false);
    expect(isWageSeason(new Date("2026-12-01T05:00:00Z"))).toBe(true);
    expect(isWageSeason(new Date("2027-02-01T04:59:00Z"))).toBe(true);
    expect(isWageSeason(new Date("2027-02-01T05:00:00Z"))).toBe(false);
  });

  it("about subsidies go with the answers that talk about them", () => {
    expect(isAboutSubsidies("Por tu rango…", ["caja_subsidy_bracket"])).toBe(true);
    expect(isAboutSubsidies("El subsidio de Mi Casa Ya…", ["search_regulations"])).toBe(true);
    expect(isAboutSubsidies("El tope VIS es…", ["search_regulations"])).toBe(false);
    expect(isAboutSubsidies("No sé de subsidios.", [])).toBe(false);
  });
});
