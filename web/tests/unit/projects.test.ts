import { describe, expect, it } from "vitest";
import type {
  ProjectDetailOut,
  ProjectOut,
  ProjectStatus,
  PublicationStatus,
  UnitTypeOut,
} from "../../src/lib/api/client";
import {
  isOffered,
  MUNICIPALITY_NAMES,
  toProjectView,
  toUnitTypeView,
  unpricedLabel,
} from "../../src/lib/projects";

let ids = 0;

/**
 * A unit type priced on `latest` (and first priced on `first`), or unpriced without them. Its
 * status is the API's (SPEC 13): current with a price, no_price without, unless given.
 */
function unit(
  name: string,
  prices: {
    latest?: [number, string];
    first?: [number, string];
    change?: number;
    status?: PublicationStatus;
  } = {},
  area: { private?: number; built?: number } = { private: 60 },
): UnitTypeOut {
  ids += 1;
  const { latest, first = latest, change = null } = prices;
  const basis = area.private !== undefined ? "private" : "built";
  const areaM2 = area.private ?? area.built ?? 0;
  return {
    id: `00000000-0000-0000-0000-${String(ids).padStart(12, "0")}`,
    name,
    private_area_m2: area.private ?? null,
    built_area_m2: area.built ?? null,
    bedrooms: 2,
    bathrooms: 2,
    latest_price: latest ? { price_cop: latest[0], observed_on: latest[1], source: "scraper" } : null,
    first_price: first ? { price_cop: first[0], observed_on: first[1], source: "manual" } : null,
    change_since_first_pct: change,
    price_per_m2_cop: latest ? Math.round(latest[0] / areaM2) : null,
    area_basis: basis,
    status: prices.status ?? (latest ? "current" : "no_price"),
    floor_plan: null,
    tour_url: null,
  };
}

/** A retired unit type: the API says its developer stopped publishing it. */
const retired = (name: string, latest: [number, string], extra: { change?: number; first?: [number, string] } = {}) =>
  unit(name, { latest, status: "not_published", ...extra });

/** The project's status by the API's rule, from its unit types. */
function projectStatus(unitTypes: UnitTypeOut[]): ProjectStatus {
  if (unitTypes.some((u) => u.status === "current")) return "current";
  return unitTypes.some((u) => u.status === "not_published") ? "not_published" : "no_price";
}

function project(unitTypes: UnitTypeOut[], extra: Partial<ProjectOut> = {}): ProjectOut {
  return {
    id: "11111111-1111-1111-1111-111111111111",
    slug: "torre-ejemplo",
    name: "Torre Ejemplo",
    developer: { name: "Constructora Ejemplo", slug: "constructora-ejemplo" },
    municipality: "envigado",
    neighborhood: "Las Vegas",
    location: { lat: 6.17, lon: -75.59 },
    source_url: "https://example.com/torre-ejemplo",
    unit_types: unitTypes,
    status: projectStatus(unitTypes),
    sale_status: "unknown",
    housing_class: "unknown",
    from_price: null,
    whatsapp_number: null,
    cover_image_url: null,
    media: [],
    ...extra,
  };
}

const TODAY = "2026-11-02";
const BEFORE = "2026-10-20";

describe("unit type status", () => {
  it("is current when the API says so", () => {
    const view = toUnitTypeView(unit("Tipo A", { latest: [400_000_000, TODAY] }));
    expect(view.status).toBe("current");
    expect(view.priceCop).toBe(400_000_000);
    expect(view.lastPriceCop).toBe(400_000_000);
    expect(view.pricePerM2Cop).toBe(6_666_667);
    expect(view.observedOn).toBe(TODAY);
  });

  it("takes the API's status, not the dates: a price inside the window stays current", () => {
    // The developer's window may reach back past the project's own last day (SPEC 13): a unit
    // type missed by one run is still current, and the site must not flip it.
    const view = toUnitTypeView(unit("Tipo A", { latest: [400_000_000, BEFORE] }));
    expect(view.status).toBe("current");
    expect(view.priceCop).toBe(400_000_000);
  });

  it("keeps both areas as the API reports them", () => {
    const both = toUnitTypeView(unit("A", {}, { private: 58.5, built: 64 }));
    expect(both).toMatchObject({ privateAreaM2: 58.5, builtAreaM2: 64 });
    const builtOnly = toUnitTypeView(unit("B", {}, { built: 64 }));
    expect(builtOnly).toMatchObject({ privateAreaM2: null, builtAreaM2: 64 });
  });

  it("is not-published when the API says so, and loses its current price but not its last one", () => {
    const view = toUnitTypeView(
      retired("Tipo B", [380_000_000, BEFORE], { first: [350_000_000, "2026-09-01"], change: 8.6 }),
    );
    expect(view.status).toBe("not-published");
    expect(view.priceCop).toBeNull();
    expect(view.pricePerM2Cop).toBeNull();
    expect(view.lastPriceCop).toBe(380_000_000);
    expect(view.observedOn).toBe(BEFORE); // "No publicada desde el 20 oct 2026"
    expect(view.changePct).toBe(8.6); // as the API gives it
    expect(view.firstPrice).toEqual({ priceCop: 350_000_000, observedOn: "2026-09-01" });
  });

  it("is no-price when it never had one", () => {
    const view = toUnitTypeView(unit("Tipo C"));
    expect(view.status).toBe("no-price");
    expect(view.priceCop).toBeNull();
    expect(view.lastPriceCop).toBeNull();
    expect(view.observedOn).toBeNull();
    expect(view.firstPrice).toBeNull();
  });
});

describe("areas", () => {
  it("prefers the private area", () => {
    const view = toUnitTypeView(unit("A", {}, { private: 58.5, built: 64 }));
    expect(view).toMatchObject({ areaM2: 58.5, areaBasis: "private" });
  });

  it("falls back to the built area, and says so", () => {
    const view = toUnitTypeView(unit("A", { latest: [300_000_000, TODAY] }, { built: 64 }));
    expect(view).toMatchObject({ areaM2: 64, areaBasis: "built", pricePerM2Cop: 4_687_500 });
  });

  it("refuses a unit type or a project without a known status: the API is older than the site", () => {
    // What deploy-web.yml built on 2026-12-06 while the old API was still answering.
    const old = { ...unit("Tipo A", { latest: [400_000_000, TODAY] }), status: undefined } as unknown as UnitTypeOut;
    expect(() => toUnitTypeView(old)).toThrow(/no known publication status/);
    const odd = { ...unit("Tipo A"), status: "retired" } as unknown as UnitTypeOut;
    expect(() => toUnitTypeView(odd)).toThrow(/no known publication status \(retired\)/);
    const project_ = { ...project([]), status: undefined } as unknown as ProjectOut;
    expect(() => toProjectView(project_)).toThrow(/project torre-ejemplo has no known publication status/);
  });

  it("refuses a unit type without any area", () => {
    expect(() => toUnitTypeView(unit("Sin área", {}, {}))).toThrow(/has no area/);
  });
});

describe("desde", () => {
  it("is the cheapest current unit type", () => {
    const view = toProjectView(
      project([
        unit("Tipo 3", { latest: [520_000_000, TODAY], change: 4.2 }),
        unit("Tipo 1", { latest: [445_000_000, TODAY], change: 9.8 }),
        unit("Tipo 2", { latest: [480_000_000, TODAY] }),
      ]),
    );
    expect(view.lastObservedOn).toBe(TODAY);
    expect(view.from?.name).toBe("Tipo 1");
    expect(view.from?.priceCop).toBe(445_000_000);
    expect(view.from?.changePct).toBe(9.8); // the project's change is the desde's, never an average
  });

  it("ignores a cheaper unit type that stopped being published", () => {
    const view = toProjectView(
      project([retired("Agotada", [300_000_000, BEFORE]), unit("Vigente", { latest: [410_000_000, TODAY] })]),
    );
    expect(view.status).toBe("current");
    expect(view.from?.name).toBe("Vigente");
    expect(view.lastSeen).toBeNull();
  });

  it("is null when nothing is current: the card says 'Sin precio publicado'", () => {
    expect(toProjectView(project([unit("Sin precio")])).from).toBeNull();
    expect(toProjectView(project([])).from).toBeNull();
    expect(toProjectView(project([])).lastObservedOn).toBeNull();
    expect(toProjectView(project([])).status).toBe("no-price");
  });

  it("breaks a price tie by name", () => {
    const view = toProjectView(
      project([unit("Tipo B", { latest: [400_000_000, TODAY] }), unit("Tipo A", { latest: [400_000_000, TODAY] })]),
    );
    expect(view.from?.name).toBe("Tipo A");
  });
});

describe("a project the developer no longer publishes", () => {
  it("takes its status from the API and has no desde", () => {
    const view = toProjectView(
      project([retired("Tipo A", [409_000_000, BEFORE]), retired("Tipo B", [512_000_000, BEFORE])]),
    );
    expect(view.status).toBe("not-published");
    expect(view.from).toBeNull();
    expect(view.lastObservedOn).toBe(BEFORE);
  });

  it("shows as its last price the cheapest unit type seen on its last day", () => {
    const view = toProjectView(
      project([
        retired("Tipo B", [512_000_000, BEFORE]),
        retired("Tipo A", [409_000_000, BEFORE]),
        // Cheaper, but seen earlier still: not the project's last price.
        retired("Estudio", [300_000_000, "2026-09-01"]),
        unit("Penthouse"),
      ]),
    );
    expect(view.lastSeen?.name).toBe("Tipo A");
    expect(view.lastSeen?.lastPriceCop).toBe(409_000_000);
    expect(view.lastSeen?.observedOn).toBe(BEFORE);
  });
});

describe("the project's own desde (SPEC 16)", () => {
  const own = (price_cop: number, observed_on: string, current = true) => ({ price_cop, observed_on, current });

  it("shows when no unit type has a current price: Velvet", () => {
    const view = toProjectView(
      project([retired("Tipo A", [610_000_000, BEFORE])], {
        status: "current",
        from_price: own(619_800_000, TODAY),
      }),
    );
    expect(view.from).toBeNull();
    expect(view.projectFrom).toEqual({ priceCop: 619_800_000, observedOn: TODAY });
    expect(view.lastObservedOn).toBe(TODAY);
    expect(view.lastSeen).toBeNull();
  });

  it("gives way to a current unit type, whose day is the one shown", () => {
    const view = toProjectView(
      project([unit("Tipo A", { latest: [400_000_000, BEFORE] })], { from_price: own(390_000_000, TODAY) }),
    );
    expect(view.from?.name).toBe("Tipo A");
    expect(view.projectFrom).toBeNull();
    expect(view.lastObservedOn).toBe(BEFORE);
  });

  it("is only the last price seen once it is old", () => {
    const view = toProjectView(
      project([], { status: "not_published", from_price: own(619_800_000, BEFORE, false) }),
    );
    expect(view.projectFrom).toBeNull();
    expect(view.lastSeen).toEqual({ name: null, lastPriceCop: 619_800_000, observedOn: BEFORE });
  });
});

describe("a project no longer on offer (SPEC 16)", () => {
  it("sold out: no current price, even inside its publication window", () => {
    const view = toProjectView(
      project([unit("Tipo A", { latest: [400_000_000, TODAY] })], { status: "sold_out", sale_status: "sold_out" }),
    );
    expect(view).toMatchObject({ status: "sold-out", from: null, projectFrom: null });
    expect(view.unitTypes[0]).toMatchObject({ status: "sold", priceCop: null, pricePerM2Cop: null });
    expect(view.lastSeen).toMatchObject({ name: "Tipo A", lastPriceCop: 400_000_000, observedOn: TODAY });
    expect(unpricedLabel(view.status)).toBe("Vendido");
  });

  it("withdrawn: kept, without a price", () => {
    const view = toProjectView(project([unit("Tipo A")], { status: "withdrawn" }));
    expect(view).toMatchObject({ status: "withdrawn", from: null, lastSeen: null });
    expect(unpricedLabel(view.status)).toBe("Ya no se publica");
  });

  it("a sold unit type of a project on sale is not its desde", () => {
    const view = toProjectView(
      project([
        unit("Tipo A", { latest: [300_000_000, TODAY], status: "sold" }),
        unit("Tipo B", { latest: [400_000_000, TODAY] }),
      ]),
    );
    expect(view.from?.name).toBe("Tipo B");
    expect(view.unitTypes[1]).toMatchObject({ name: "Tipo A", status: "sold", priceCop: null });
  });

  it("knows a launch", () => {
    expect(toProjectView(project([], { sale_status: "launch" })).launch).toBe(true);
    expect(toProjectView(project([], { sale_status: "selling" })).launch).toBe(false);
  });
});

describe("a launch without a current price (SPEC 17b)", () => {
  const launch = { sale_status: "launch" as const };

  it("is on offer, had it a price before or not: Reserva de los Bosques", () => {
    const never = toProjectView(project([], { ...launch, status: "no_price" }));
    const before = toProjectView(
      project([retired("Tipo A", [2_905_200_000, BEFORE])], { ...launch, status: "not_published" }),
    );
    for (const view of [never, before]) {
      expect(view).toMatchObject({ status: "price-pending", from: null, lastSeen: null });
      expect(isOffered(view.status)).toBe(true);
      expect(unpricedLabel(view.status)).toBe("Lanzamiento · sin precio publicado");
    }
  });

  it("remembers its last price, the cheapest of that day, or its own", () => {
    const pending = { ...launch, status: "not_published" as const };
    const day = "2026-12-03";
    const units = [
      retired("Tipo A", [2_905_200_000, day]),
      retired("Tipo B", [3_100_000_000, day]),
      retired("Tipo C", [2_000_000_000, "2026-11-01"]),
    ];
    const lastPrice = { priceCop: 2_905_200_000, observedOn: day };
    expect(toProjectView(project(units, pending)).lastPrice).toEqual(lastPrice);
    const own = { price_cop: 2_905_200_000, observed_on: day, current: false };
    expect(toProjectView(project([], { ...pending, from_price: own })).lastPrice).toEqual(lastPrice);
    expect(toProjectView(project([], { ...launch, status: "no_price" })).lastPrice).toBeNull();
    // Any other project without a price keeps saying it in lastSeen.
    expect(toProjectView(project(units, { status: "not_published" })).lastPrice).toBeNull();
  });

  it("is any other launch once it has a price, and never a sold one", () => {
    expect(toProjectView(project([unit("Tipo A", { latest: [300_000_000, "2026-12-24"] })], launch)).status).toBe("current");
    expect(toProjectView(project([], { ...launch, status: "withdrawn" })).status).toBe("withdrawn");
  });
});

describe("unit type order", () => {
  it("puts current ones first by price, then the rest by name", () => {
    const view = toProjectView(
      project([
        unit("Tipo 10"),
        unit("Penthouse", { latest: [900_000_000, TODAY] }),
        retired("Tipo 2", [250_000_000, BEFORE]),
        unit("Estudio", { latest: [310_000_000, TODAY] }),
        unit("Tipo 1"),
      ]),
    );
    expect(view.unitTypes.map((u) => [u.name, u.status])).toEqual([
      ["Estudio", "current"],
      ["Penthouse", "current"],
      ["Tipo 1", "no-price"],
      ["Tipo 2", "not-published"],
      ["Tipo 10", "no-price"], // numeric order: 2 before 10
    ]);
  });
});

describe("project fields", () => {
  it("copies the project, without coordinates when there are none", () => {
    const view = toProjectView(project([], { location: null, neighborhood: null }));
    expect(view).toMatchObject({
      slug: "torre-ejemplo",
      developer: { name: "Constructora Ejemplo", slug: "constructora-ejemplo" },
      municipality: "envigado",
      neighborhood: null,
      location: null,
      sourceUrl: "https://example.com/torre-ejemplo",
    });
  });

  it("never carries the price history into the view", () => {
    const withHistory = unit("Tipo A", { latest: [400_000_000, TODAY] });
    const detail: ProjectDetailOut = project([]) as ProjectDetailOut;
    detail.unit_types = [{ ...withHistory, history: [withHistory.latest_price!] }];
    const view = toProjectView(detail);
    expect(JSON.stringify(view)).not.toContain('"history"');
  });

  it("names every municipality", () => {
    expect(MUNICIPALITY_NAMES.itagui).toBe("Itagüí");
    expect(MUNICIPALITY_NAMES.la_estrella).toBe("La Estrella");
    expect(Object.keys(MUNICIPALITY_NAMES)).toHaveLength(10);
  });
});

describe("media (SPEC 14)", () => {
  const capital = "https://www.constructoracapital.com/proyecto/1/medellin-y-alrededores/envigado/262/axis";
  const datas = "https://www.constructoracapital.com/web_datas";

  it("keeps the cover, images, tours, videos and plans on the developer's own site", () => {
    const plan = { kind: "floor_plan" as const, url: `${datas}/p.webp`, thumb_url: `${datas}/p_mini.webp`, width: null, thumb_width: null };
    const view = toProjectView(
      project([{ ...unit("Tipo A", { latest: [400_000_000, TODAY] }), floor_plan: plan, tour_url: "https://my.matterport.com/show/?m=iqH19cR3bgj" }], {
        source_url: capital,
        cover_image_url: `${datas}/a_mini.webp`,
        media: [
          { kind: "image", url: `${datas}/a.webp`, thumb_url: `${datas}/a_mini.webp`, width: 1000, thumb_width: 350 },
          { kind: "image", url: "https://cdn.example.com/b.webp", thumb_url: null, width: null, thumb_width: null },
          { kind: "tour", url: "https://visualid-arq.com/x/", thumb_url: null, width: null, thumb_width: null },
          { kind: "video", url: "https://www.youtube.com/watch?v=J1X3F0aH4yI", thumb_url: null, width: null, thumb_width: null },
          { kind: "video", url: "https://vimeo.com/1", thumb_url: null, width: null, thumb_width: null },
        ],
      }),
    );
    expect(view.coverImageUrl).toBe(`${datas}/a_mini.webp`);
    expect(view.media).toEqual({
      images: [{ url: `${datas}/a.webp`, thumbUrl: `${datas}/a_mini.webp`, width: 1000, thumbWidth: 350 }],
      tours: ["https://visualid-arq.com/x/"],
      videoIds: ["J1X3F0aH4yI"],
    });
    const [tipoA] = view.unitTypes;
    expect(tipoA?.floorPlan).toEqual({ url: `${datas}/p.webp`, thumbUrl: `${datas}/p_mini.webp`, width: null, thumbWidth: null });
    expect(tipoA?.tourUrl).toBe("https://my.matterport.com/show/?m=iqH19cR3bgj");
  });

  it("drops a cover or a small copy from another host", () => {
    const view = toProjectView(
      project([unit("Tipo A", { latest: [400_000_000, TODAY] })], {
        source_url: capital,
        cover_image_url: "https://cdn.example.com/a.webp",
        media: [{ kind: "image", url: `${datas}/a.webp`, thumb_url: "https://cdn.example.com/m.webp", width: 1000, thumb_width: 350 }],
      }),
    );
    expect(view.coverImageUrl).toBeNull();
    expect(view.media.images).toEqual([{ url: `${datas}/a.webp`, thumbUrl: null, width: 1000, thumbWidth: null }]);
  });
});
