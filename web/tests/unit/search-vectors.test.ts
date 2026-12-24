// The search rules against the vectors the alerts share: `search_vectors` writes the projects,
// the searches and what each must find, and pytest checks domain/search.py with the same file.
import { describe, expect, it } from "vitest";

import type { ProjectOut } from "../../src/lib/api/client";
import { listed } from "../../src/lib/catalog";
import { toProjectView } from "../../src/lib/projects";
import { DEFAULT_SEARCH, type SearchState, searchResults, toSearchItem } from "../../src/lib/search";
import vectors from "../fixtures/search-vectors.json";

const items = listed((vectors.projects as unknown as ProjectOut[]).map(toProjectView)).map(toSearchItem);

describe("shared search vectors", () => {
  it.each(vectors.cases)("$name", ({ search, expected }) => {
    const state = { ...DEFAULT_SEARCH, ...(search as Partial<SearchState>) };
    expect(searchResults(items, state).map((r) => r.item.slug).sort()).toEqual(expected);
  });
});
