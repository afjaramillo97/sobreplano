/**
 * A search as the account keeps it (SPEC 17b): the filters alone, without the order nor the map's
 * zone, and the name the site proposes for it.
 */
import { formatMillionsShort } from "../format";
import { MUNICIPALITY_NAMES } from "../projects";
import { DEFAULT_SEARCH, type SearchState } from "../search";
import type { SearchFilters } from "./api";

/** domain/alerts.py's limit for the name. */
export const NAME_MAX = 60;

export function filtersOf(state: SearchState): SearchFilters {
  return {
    q: state.q.replace(/\s+/g, " ").trim(),
    municipalities: state.municipalities,
    developer: state.developer,
    price_min: state.priceMin,
    price_max: state.priceMax,
    bedrooms_min: state.bedroomsMin,
    bathrooms_min: state.bathroomsMin,
    area_min: state.areaMin,
    area_max: state.areaMax,
    launch: state.launch,
    vis: state.vis,
  };
}

/** The search page's state for a saved search; order and map at their defaults. */
export function stateOf(filters: SearchFilters): SearchState {
  return {
    ...DEFAULT_SEARCH,
    q: filters.q,
    municipalities: filters.municipalities,
    developer: filters.developer ?? null,
    priceMin: filters.price_min ?? null,
    priceMax: filters.price_max ?? null,
    bedroomsMin: filters.bedrooms_min ?? null,
    bathroomsMin: filters.bathrooms_min ?? null,
    areaMin: filters.area_min ?? null,
    areaMax: filters.area_max ?? null,
    launch: filters.launch,
    vis: filters.vis,
  };
}

function range(min: number | null, max: number | null, format: (n: number) => string): string | null {
  if (min !== null && max !== null) return `de ${format(min)} a ${format(max)}`;
  if (min !== null) return `desde ${format(min)}`;
  return max === null ? null : `hasta ${format(max)}`;
}

/**
 * The name the site proposes: "VIS en Bello, hasta $ 250 M". What does not fit in NAME_MAX is
 * left out from the end, whole.
 */
export function searchName(state: SearchState, developers: ReadonlyMap<string, string>): string {
  const what = `${state.launch ? "Lanzamientos" : ""}${state.vis ? " VIS" : ""}`.trim() || "Proyectos";
  const places = state.municipalities.map((m) => MUNICIPALITY_NAMES[m]);
  const where = places.length > 2 ? `${places.length} municipios` : places.join(" y ");
  const developer = state.developer ? (developers.get(state.developer) ?? state.developer) : "";
  const q = state.q.replace(/\s+/g, " ").trim();
  const parts = [
    `${what}${developer && ` de ${developer}`}${where && ` en ${where}`}`.slice(0, NAME_MAX).trim(),
    range(state.priceMin, state.priceMax, formatMillionsShort),
    state.bedroomsMin !== null && `${state.bedroomsMin}+ alcobas`,
    state.bathroomsMin !== null && `${state.bathroomsMin}+ baños`,
    range(state.areaMin, state.areaMax, (n) => `${n} m²`),
    q && `“${q}”`,
  ].filter((part): part is string => Boolean(part));
  return parts.reduce((name, part) => (name.length + part.length + 2 <= NAME_MAX ? `${name}, ${part}` : name));
}
