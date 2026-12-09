import { describe, expect, it } from "vitest";

import { allowedHostsFrom, linkPolicy } from "../../src/lib/advisor/links";
import { GENERAL_SUGGESTIONS } from "../../src/lib/advisor/suggestions";
import { createApiClient } from "../../src/lib/api/client";
import { fetchRegulationSources } from "../../src/lib/regulations";

function apiAnswering(status: number, body: unknown) {
  const api = createApiClient("http://api.test");
  api.use({
    onRequest() {
      return new Response(JSON.stringify(body), {
        status,
        headers: { "Content-Type": "application/json" },
      });
    },
  });
  return api;
}

const DOCUMENT = {
  slug: "circular-fonvivienda-0012-2024",
  kind: "circular",
  title: "Circular 0012 de 2024 de Fonvivienda",
  number: "0012",
  issuer: "Fonvivienda",
  issued_on: "2024-12-16",
  status: "in_force",
  source_url: "https://www.minvivienda.gov.co/sites/default/files/normativa/c.pdf",
  reviewed_on: "2026-12-08",
};

describe("fetchRegulationSources", () => {
  it("returns the official link of every document", async () => {
    const api = apiAnswering(200, [DOCUMENT, { ...DOCUMENT, source_url: "https://www.funcionpublica.gov.co/x" }]);
    expect(await fetchRegulationSources(api)).toEqual([
      "https://www.minvivienda.gov.co/sites/default/files/normativa/c.pdf",
      "https://www.funcionpublica.gov.co/x",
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
});

describe("suggested questions", () => {
  it("include the two about regulations, within the 3 to 5 of SPEC 11c", () => {
    expect(GENERAL_SUGGESTIONS).toContain("¿Mi Casa Ya sigue abierto?");
    expect(GENERAL_SUGGESTIONS).toContain("¿Cuál es el tope VIS en Medellín?");
    expect(GENERAL_SUGGESTIONS.length).toBeLessThanOrEqual(5);
  });
});
