// The fictitious catalog (tests/fixtures/catalog.json) keeps covering the cases of SPEC 11a §6,
// SPEC 11b §7 and SPEC 13 (tests/unit/evals/test_fictitious_catalogs.py checks the same rule
// with the API's own code).
// seed_schema.py validates its shape; this checks that the rare cases stay in it.
import { describe, expect, it } from "vitest";
import catalog from "../fixtures/catalog.json";

type Observation = { price_cop: number; observed_at: string; source_url: string };
type Unit = {
  name: string;
  private_area_m2?: number;
  built_area_m2?: number;
  observation?: Observation;
  sold_on?: string;
  history?: Observation[];
};
type Project = (typeof catalog.projects)[number] & {
  neighborhood?: string;
  lat?: number;
  lon?: number;
  sale_status?: string;
  from_price?: Observation;
  unit_types: Unit[];
};

const projects = catalog.projects as Project[];
const day = (o: Observation) => o.observed_at.slice(0, 10);
const prices = (u: Unit) => [...(u.history ?? []), ...(u.observation ? [u.observation] : [])];
const units = projects.flatMap((p) => p.unit_types.map((u) => ({ p, u })));

// SPEC 13: the oldest of the developer's last 3 distinct days with an observation.
const cutoff = (p: Project) => {
  const days = [
    ...new Set(
      projects
        .filter((o) => o.developer.slug === p.developer.slug)
        .flatMap((o) => o.unit_types.flatMap(prices).map(day)),
    ),
  ].sort().reverse();
  return days[Math.min(days.length, 3) - 1]!;
};
const isCurrent = (p: Project, u: Unit) => !!u.observation && day(u.observation) >= cutoff(p);
const isRetired = (p: Project, u: Unit) => !u.sold_on && !!u.observation && day(u.observation) < cutoff(p);

describe("fictitious catalog", () => {
  it("has at least 12 projects, five municipalities and three developers", () => {
    expect(projects.length).toBeGreaterThanOrEqual(12);
    expect(new Set(projects.map((p) => p.municipality)).size).toBeGreaterThanOrEqual(5);
    expect(new Set(projects.map((p) => p.developer.slug)).size).toBe(3);
  });

  it("only links to example.com, the local image server and one YouTube video", () => {
    // SPEC 14: the images come from `python3 -m http.server 4410` (tests/fixtures/media), and the
    // video is played only on a click, which the e2e tests intercept.
    const urls = JSON.stringify(catalog).match(/https?:\/\/[^"]+/g) ?? [];
    expect(urls.length).toBeGreaterThan(0);
    const others = urls.filter((url) => {
      const { hostname, origin } = new URL(url);
      return hostname !== "example.com" && origin !== "http://127.0.0.1:4410";
    });
    expect(others).toEqual(["https://www.youtube.com/watch?v=J1X3F0aH4yI"]);
  });

  it("has a long history: 6 changes or more over 4 months or more, with repeated days", () => {
    const long = units.find(({ u }) => {
      const list = prices(u);
      const changes = list.filter((o, i) => i > 0 && o.price_cop !== list[i - 1]!.price_cop);
      const repeats = list.length - 1 - changes.length;
      const months =
        (Date.parse(day(list.at(-1)!)) - Date.parse(day(list[0]!))) / (30 * 24 * 3600 * 1000);
      return changes.length >= 6 && repeats > 0 && months >= 4;
    });
    expect(long).toBeDefined();
  });

  it("has a price drop, a single observation and a built-area-only unit type", () => {
    expect(units.some(({ u }) => {
      const list = prices(u);
      return list.length > 1 && list.at(-1)!.price_cop < list[0]!.price_cop;
    })).toBe(true);
    expect(units.some(({ u }) => prices(u).length === 1)).toBe(true);
    expect(units.some(({ u }) => u.private_area_m2 === undefined && u.built_area_m2 !== undefined)).toBe(true);
  });

  it("has a unit type that stopped being published, cheaper than its current siblings", () => {
    const stale = units.find(({ p, u }) => isRetired(p, u) && p.unit_types.some((o) => isCurrent(p, o)));
    expect(stale).toBeDefined();
    const current = stale!.p.unit_types.filter((u) => isCurrent(stale!.p, u));
    for (const u of current) expect(stale!.u.observation!.price_cop).toBeLessThan(u.observation!.price_cop);
  });

  it("has exactly one project its developer no longer publishes, with a history", () => {
    const retired = projects.filter(
      (p) =>
        !p.from_price &&
        p.unit_types.some((u) => isRetired(p, u)) && !p.unit_types.some((u) => isCurrent(p, u)),
    );
    expect(retired.map((p) => p.slug)).toEqual(["portal-de-los-sauces"]);
    expect(retired[0]!.unit_types.some((u) => prices(u).length > 1)).toBe(true);
  });

  it("has a project on sale with only its own desde, and a sold one (SPEC 16)", () => {
    const own = projects.filter((p) => p.from_price && !p.unit_types.some((u) => isCurrent(p, u)));
    expect(own.map((p) => [p.slug, p.sale_status])).toEqual([["jardines-de-san-cristobal", "launch"]]);
    const sold = projects.filter((p) => p.sale_status === "sold_out");
    expect(sold.map((p) => p.slug)).toEqual(["colinas-de-barbosa"]);
  });

  it("has unpriced unit types, and a project with no price at all", () => {
    expect(units.some(({ p, u }) => !u.observation && p.unit_types.some((o) => o.observation))).toBe(true);
    expect(projects.some((p) => p.unit_types.every((u) => !u.observation))).toBe(true);
  });

  it("has projects with and without coordinates and neighborhood, and a long name", () => {
    expect(projects.some((p) => p.lat === undefined)).toBe(true);
    expect(projects.some((p) => p.lat !== undefined)).toBe(true);
    expect(projects.some((p) => !p.neighborhood)).toBe(true);
    expect(projects.some((p) => p.neighborhood)).toBe(true);
    expect(projects.some((p) => p.name.length >= 40)).toBe(true);
  });

  it("has two projects under 300 m apart, so the map groups them when zoomed out", () => {
    const located = projects.filter((p) => p.lat !== undefined && p.lon !== undefined);
    const meters = (a: Project, b: Project) => {
      const rad = Math.PI / 180;
      const dLat = ((b.lat as number) - (a.lat as number)) * rad;
      const dLon = ((b.lon as number) - (a.lon as number)) * rad * Math.cos((a.lat as number) * rad);
      return 6_371_000 * Math.hypot(dLat, dLon);
    };
    const close = located.some((a, i) => located.slice(i + 1).some((b) => meters(a, b) < 300));
    expect(close).toBe(true);
  });
});
