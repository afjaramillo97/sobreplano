/**
 * The schema.org data of a project's page (SPEC 16), for search engines: what the project is,
 * where it is, and whose official page is about it. Never an Offer nor a price: the "desde" is
 * the developer's, not an offer of Sobreplano.
 */
import { MUNICIPALITY_NAMES, type ProjectView } from "@/lib/projects";

/** What it reads of a project. */
type Described = Pick<ProjectView, "name" | "developer" | "municipality" | "location" | "sourceUrl" | "status">;

/** The project as an ApartmentComplex. A Place has no field for its developer, so the
    Organization is the publisher of the official page about it. */
export function projectJsonLd(project: Described, pageUrl: string): Record<string, unknown> {
  const { location, sourceUrl } = project;
  // A withdrawn project's page usually leads to the developer's general listing.
  const official = project.status !== "withdrawn";
  return {
    "@context": "https://schema.org",
    "@type": "ApartmentComplex",
    name: project.name,
    url: pageUrl,
    address: {
      "@type": "PostalAddress",
      addressLocality: MUNICIPALITY_NAMES[project.municipality],
      addressRegion: "Antioquia",
      addressCountry: "CO",
    },
    ...(location
      ? { geo: { "@type": "GeoCoordinates", latitude: location.lat, longitude: location.lon } }
      : {}),
    ...(official ? { sameAs: sourceUrl } : {}),
    subjectOf: {
      "@type": "WebPage",
      ...(official ? { url: sourceUrl } : {}),
      publisher: {
        "@type": "Organization",
        name: project.developer.name,
        url: new URL(sourceUrl).origin,
      },
    },
  };
}

/** JSON for a <script> element: the names come from the developers' pages, and "</script>" in
    one would end the element. */
export function scriptJson(data: Record<string, unknown>): string {
  return JSON.stringify(data).replaceAll("<", "\\u003c");
}
