import { describe, expect, it } from "vitest";

import { allowedHostsFrom, linkPolicy } from "../../src/lib/advisor/links";
import { GENERAL_SUGGESTIONS } from "../../src/lib/advisor/suggestions";
import { createApiClient } from "../../src/lib/api/client";
import { usedRegulations } from "../../src/lib/advisor/labels";
import {
  articles,
  fetchLastReview,
  type PassageValidity,
  type RegulationDocument,
  fetchRegulationSources,
  groupRegulations,
  lastDay,
  regulationLinks,
  rulesOn,
} from "../../src/lib/regulations";

function apiAnswering(status: number, body: unknown, wages: unknown = []) {
  const api = createApiClient("http://api.test");
  api.use({
    onRequest({ request }) {
      const answer = new URL(request.url).pathname === "/minimum-wages" ? wages : body;
      return new Response(JSON.stringify(answer), {
        status,
        headers: { "Content-Type": "application/json" },
      });
    },
  });
  return api;
}

const DOCUMENT: RegulationDocument = {
  slug: "circular-fonvivienda-0012-2024",
  kind: "circular",
  title: "Circular 0012 de 2024 de Fonvivienda",
  number: "0012",
  issuer: "Fonvivienda",
  issued_on: "2024-12-16",
  status: "in_force",
  source_url: "https://www.minvivienda.gov.co/sites/default/files/normativa/c.pdf",
  reviewed_on: "2026-12-08",
  review_by: "2027-03-31",
  sources: [],
  passages: [],
};

const WAGE_2026 = {
  year: 2026,
  amount_cop: 1750905,
  decree: "Decreto 1469 de 2025",
  source_url: "https://www.alcaldiabogota.gov.co/sisjur/normas/Norma1.jsp?i=191925",
};

describe("fetchRegulationSources", () => {
  it("returns the official link of every document and of the wage decrees", async () => {
    const api = apiAnswering(
      200,
      [DOCUMENT, { ...DOCUMENT, source_url: "https://www.funcionpublica.gov.co/x" }],
      [WAGE_2026],
    );
    expect(await fetchRegulationSources(api)).toEqual([
      "https://www.minvivienda.gov.co/sites/default/files/normativa/c.pdf",
      "https://www.funcionpublica.gov.co/x",
      "https://www.alcaldiabogota.gov.co/sisjur/normas/Norma1.jsp?i=191925",
    ]);
  });

  it("fails the build when the API has no /regulations", async () => {
    await expect(fetchRegulationSources(apiAnswering(404, { detail: "Not Found" }))).rejects.toThrow(
      "GET /regulations failed (404)",
    );
  });
});

describe("official links in the advisor", () => {
  const policy = linkPolicy(
    allowedHostsFrom(["https://www.londonogomez.com/p", DOCUMENT.source_url]),
  );

  it("keeps a link to an official source of the corpus", () => {
    expect(policy("https://minvivienda.gov.co/sites/default/files/normativa/c.pdf")?.external).toBe(true);
  });

  it("still refuses a host that is neither a developer nor a source", () => {
    expect(policy("https://www.larepublica.co/economia/x")).toBeNull();
  });

  it("keeps the minimum wage decree as a link (the backlog point of 2026-12-10)", () => {
    const withWage = linkPolicy(allowedHostsFrom(regulationLinks([DOCUMENT], [WAGE_2026])));
    expect(withWage(WAGE_2026.source_url)?.external).toBe(true);
  });
});

describe("/normas/", () => {
  const VERSION_1: PassageValidity = {
    heading: "Artículo 2.1.9.1",
    version: 1,
    valid_from: "2022-08-05",
    valid_to: "2025-05-30",
    amended_by: "Decreto 1607 de 2022, art. 1",
    source_url: "https://minvivienda.gov.co/1607.pdf",
  };
  const VERSION_2: PassageValidity = {
    ...VERSION_1,
    version: 2,
    valid_from: "2025-05-30",
    valid_to: null,
    amended_by: "Decreto 0584 de 2025, art. 1",
    source_url: "https://minvivienda.gov.co/0584.pdf",
  };

  it("groups norms, drafts and announcements, and fichas", () => {
    const groups = groupRegulations([
      DOCUMENT,
      { ...DOCUMENT, slug: "proyecto", kind: "draft", status: "draft" },
      { ...DOCUMENT, slug: "milagro", kind: "announcement", status: "announced" },
      { ...DOCUMENT, slug: "ficha", kind: "ficha" },
    ]);
    expect(groups.norms.map((d) => d.slug)).toEqual(["circular-fonvivienda-0012-2024"]);
    expect(groups.pending.map((d) => d.slug)).toEqual(["proyecto", "milagro"]);
    expect(groups.fichas.map((d) => d.slug)).toEqual(["ficha"]);
  });

  it("lists each article with its versions in order and their last day", () => {
    const [article] = articles([VERSION_2, VERSION_1]);
    expect(article?.versions.map((v) => v.version)).toEqual([1, 2]);
    expect(lastDay(VERSION_1)).toBe("2025-05-29");
    expect(lastDay(VERSION_2)).toBeNull();
    expect(rulesOn(VERSION_2, "2026-12-20")).toBe(true);
    expect(rulesOn(VERSION_1, "2026-12-20")).toBe(false);
  });

  it("reads the day of the watch's last run, and nothing when it cannot", async () => {
    const answering = (status: number, body: string) => async () =>
      new Response(body, { status, headers: { "Content-Type": "application/json" } });
    expect(await fetchLastReview(answering(200, '{"last_run": "2026-12-21"}'))).toBe("2026-12-21");
    expect(await fetchLastReview(answering(404, "Not Found"))).toBeNull();
    expect(await fetchLastReview(answering(200, '{"last_run": "<b>x</b>"}'))).toBeNull();
    const failing = async (): Promise<Response> => {
      throw new TypeError("network down");
    };
    expect(await fetchLastReview(failing)).toBeNull();
  });

  it("links an answer that used the regulations", () => {
    expect(usedRegulations(["search_projects", "search_regulations"])).toBe(true);
    expect(usedRegulations(["smmlv_to_cop"])).toBe(true);
    expect(usedRegulations(["search_projects"])).toBe(false);
  });
});

describe("suggested questions", () => {
  it("include the two about regulations, within the 3 to 5 of SPEC 11c", () => {
    expect(GENERAL_SUGGESTIONS).toContain("¿Mi Casa Ya sigue abierto?");
    expect(GENERAL_SUGGESTIONS).toContain("¿Cuál es el tope VIS en Medellín?");
    expect(GENERAL_SUGGESTIONS.length).toBeLessThanOrEqual(5);
  });
});
