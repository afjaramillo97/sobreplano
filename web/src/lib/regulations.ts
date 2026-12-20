/**
 * The regulations corpus as the build sees it (SPEC 15a, 15c): the documents with their
 * official links and the versions of the articles the advisor uses, the minimum wages with
 * their decrees, and the day the watch last read the sources. GET /regulations lists metadata,
 * never the text. The hosts of every official link join the advisor's allowed links.
 */
import { type ApiClient, buildApiClient } from "./api/client";
import type { components } from "./api/schema";

export type RegulationDocument = components["schemas"]["RegulationDocumentOut"];
export type PassageValidity = components["schemas"]["PassageValidityOut"];
export type MinimumWage = components["schemas"]["MinimumWageOut"];
export type DocumentKind = components["schemas"]["DocumentKind"];
export type DocumentStatus = components["schemas"]["DocumentStatus"];

/** state.json of the watch, on its own branch of the public repo (SPEC 15c). */
export const WATCH_STATE_URL =
  "https://raw.githubusercontent.com/afjaramillo97/sobreplano/regulation-watch/state.json";

/**
 * Every corpus document.
 *
 * Throws on an API error: an older API without /regulations must fail the build, not ship an
 * advisor whose official links stay as text (docs/deploy.md: the API goes out first).
 */
export async function fetchRegulations(api: ApiClient): Promise<RegulationDocument[]> {
  const { data, error, response } = await api.GET("/regulations");
  if (!data) {
    throw new Error(`GET /regulations failed (${response.status}): ${JSON.stringify(error)}`);
  }
  return data;
}

/** The loaded minimum wages, oldest year first. Throws on an API error, like /regulations. */
export async function fetchMinimumWages(api: ApiClient): Promise<MinimumWage[]> {
  const { data, error, response } = await api.GET("/minimum-wages");
  if (!data) {
    throw new Error(`GET /minimum-wages failed (${response.status}): ${JSON.stringify(error)}`);
  }
  return data;
}

/** Every official link the advisor may cite: documents, amending norms and wage decrees. */
export function regulationLinks(
  documents: readonly RegulationDocument[],
  wages: readonly MinimumWage[],
): string[] {
  return [
    ...documents.map((document) => document.source_url),
    ...documents.flatMap((document) =>
      document.passages.flatMap((passage) => (passage.source_url ? [passage.source_url] : [])),
    ),
    ...wages.map((wage) => wage.source_url),
  ];
}

/**
 * The official links, for the advisor's allowed hosts (SPEC 15a). Since SPEC 15c it includes
 * the minimum wages' decrees, so the decree an answer cites is a link.
 */
export async function fetchRegulationSources(api: ApiClient): Promise<string[]> {
  const [documents, wages] = await Promise.all([fetchRegulations(api), fetchMinimumWages(api)]);
  return regulationLinks(documents, wages);
}

/**
 * The day the watch last ran, from its state.json, or null if it cannot be read: the page
 * then says nothing rather than fail the build. The state is plain data of this repository.
 */
export async function fetchLastReview(
  fetchImpl: typeof fetch = fetch,
  url: string = WATCH_STATE_URL,
): Promise<string | null> {
  try {
    const response = await fetchImpl(url);
    if (!response.ok) return null;
    const state: unknown = await response.json();
    if (typeof state !== "object" || state === null) return null;
    const lastRun = (state as { last_run?: unknown }).last_run;
    return typeof lastRun === "string" && /^\d{4}-\d{2}-\d{2}$/.test(lastRun) ? lastRun : null;
  } catch {
    return null;
  }
}

/** The groups of /normas/: norms in force or repealed, drafts and announcements, fichas. */
export type RegulationGroups = {
  norms: RegulationDocument[];
  pending: RegulationDocument[];
  fichas: RegulationDocument[];
};

/** Splits the documents into the page's groups, keeping the API's order (newest first). */
export function groupRegulations(documents: readonly RegulationDocument[]): RegulationGroups {
  const groups: RegulationGroups = { norms: [], pending: [], fichas: [] };
  for (const document of documents) {
    if (document.status === "draft" || document.status === "announced") {
      groups.pending.push(document);
    } else if (document.kind === "ficha") {
      groups.fichas.push(document);
    } else {
      groups.norms.push(document);
    }
  }
  return groups;
}

const KIND_LABELS: Record<DocumentKind, string> = {
  law: "Ley",
  decree: "Decreto",
  resolution: "Resolución",
  circular: "Circular",
  draft: "Proyecto",
  announcement: "Anuncio",
  ficha: "Ficha de Sobreplano",
};

const STATUS_LABELS: Record<DocumentStatus, string> = {
  in_force: "Vigente",
  repealed: "Derogada",
  draft: "Proyecto, no es ley",
  announced: "Anuncio, sin reglamento",
};

/** "Decreto", "Circular", "Ficha de Sobreplano"… */
export function kindLabel(kind: DocumentKind): string {
  return KIND_LABELS[kind];
}

/** "Vigente", "Proyecto, no es ley"… */
export function statusLabel(status: DocumentStatus): string {
  return STATUS_LABELS[status];
}

/** An article with its versions, oldest first. */
export type ArticleVersions = { heading: string; versions: PassageValidity[] };

/** The document's passages by article, in the API's order. */
export function articles(passages: readonly PassageValidity[]): ArticleVersions[] {
  const byHeading = new Map<string, PassageValidity[]>();
  for (const passage of passages) {
    const versions = byHeading.get(passage.heading) ?? [];
    versions.push(passage);
    byHeading.set(passage.heading, versions);
  }
  return [...byHeading].map(([heading, versions]) => ({
    heading,
    versions: [...versions].sort((a, b) => a.version - b.version),
  }));
}

/** The last day a version rules: the day before its exclusive valid_to, or null if open. */
export function lastDay(passage: PassageValidity): string | null {
  if (!passage.valid_to) return null;
  const day = new Date(`${passage.valid_to}T00:00:00Z`);
  day.setUTCDate(day.getUTCDate() - 1);
  return day.toISOString().slice(0, 10);
}

/** Whether a version rules on a day (YYYY-MM-DD). */
export function rulesOn(passage: PassageValidity, day: string): boolean {
  return passage.valid_from <= day && (!passage.valid_to || day < passage.valid_to);
}

let cachedSources: Promise<string[]> | undefined;
let cachedDocuments: Promise<RegulationDocument[]> | undefined;
let cachedWages: Promise<MinimumWage[]> | undefined;

/** The corpus links, fetched once per build. */
export function loadRegulationSources(): Promise<string[]> {
  cachedSources ??= Promise.all([loadRegulations(), loadMinimumWages()]).then(
    ([documents, wages]) => regulationLinks(documents, wages),
  );
  return cachedSources;
}

/** The corpus documents, fetched once per build. */
export function loadRegulations(): Promise<RegulationDocument[]> {
  cachedDocuments ??= fetchRegulations(buildApiClient());
  return cachedDocuments;
}

/** The minimum wages, fetched once per build. */
export function loadMinimumWages(): Promise<MinimumWage[]> {
  cachedWages ??= fetchMinimumWages(buildApiClient());
  return cachedWages;
}
