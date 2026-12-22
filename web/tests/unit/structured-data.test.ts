import { describe, expect, it } from "vitest";
import { projectJsonLd, scriptJson } from "../../src/lib/structured-data";

const PAGE = "https://viviendasobreplano.com/proyectos/torre/";
const project = {
  name: "Torre",
  developer: { name: "Ejemplo", slug: "ejemplo" },
  municipality: "itagui",
  location: { lat: 6.17, lon: -75.59 },
  sourceUrl: "https://ejemplo.com/proyectos/torre",
  status: "current",
} as const;

describe("projectJsonLd", () => {
  it("says what it is, where, and whose official page is about it", () => {
    expect(projectJsonLd(project, PAGE)).toEqual({
      "@context": "https://schema.org",
      "@type": "ApartmentComplex",
      name: "Torre",
      url: PAGE,
      address: {
        "@type": "PostalAddress",
        addressLocality: "Itagüí",
        addressRegion: "Antioquia",
        addressCountry: "CO",
      },
      geo: { "@type": "GeoCoordinates", latitude: 6.17, longitude: -75.59 },
      sameAs: "https://ejemplo.com/proyectos/torre",
      subjectOf: {
        "@type": "WebPage",
        url: "https://ejemplo.com/proyectos/torre",
        publisher: { "@type": "Organization", name: "Ejemplo", url: "https://ejemplo.com" },
      },
    });
  });

  it("leaves out what it does not know, and the page a withdrawn project no longer has", () => {
    const data = projectJsonLd({ ...project, location: null, status: "withdrawn" }, PAGE);
    expect(data).not.toHaveProperty("geo");
    expect(data).not.toHaveProperty("sameAs");
    expect(data.subjectOf).not.toHaveProperty("url");
  });
});

describe("scriptJson", () => {
  it("never closes the script it goes in", () => {
    const json = scriptJson({ name: "</script><script>alert(1)</script>" });
    expect(json).not.toContain("<");
    expect(JSON.parse(json)).toEqual({ name: "</script><script>alert(1)</script>" });
  });
});
