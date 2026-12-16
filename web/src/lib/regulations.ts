/**
 * The documents of the regulations corpus as the build sees them (SPEC 15a): only their
 * official links, whose hosts join the advisor's allowed links. GET /regulations lists
 * metadata, never the text.
 */
import { type ApiClient, buildApiClient } from "./api/client";

/**
 * The source URL of every corpus document.
 *
 * Throws on an API error: an older API without /regulations must fail the build, not ship an
 * advisor whose official links stay as text (docs/deploy.md: the API goes out first).
 */
export async function fetchRegulationSources(api: ApiClient): Promise<string[]> {
  const { data, error, response } = await api.GET("/regulations");
  if (!data) {
    throw new Error(`GET /regulations failed (${response.status}): ${JSON.stringify(error)}`);
  }
  return data.map((document) => document.source_url);
}

let cached: Promise<string[]> | undefined;

/** The corpus links, fetched once per build. */
export function loadRegulationSources(): Promise<string[]> {
  cached ??= fetchRegulationSources(buildApiClient());
  return cached;
}
