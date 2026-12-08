/**
 * View model of a project, computed at build time from the API's ProjectOut.
 *
 * All price logic lives here (SPEC 11a §2), so components only format and lay out. Rules:
 * - Whether a unit type or a project is still published comes from the API's status (SPEC 13:
 *   docs/schema.md, publication rule); the site never decides it on its own.
 * - A "not-published" unit type has no current price and does not count for the "desde".
 * - "Desde" is the cheapest current unit type; the project's change is that unit type's.
 * - Media are URLs on the developer's own site (SPEC 14): an image whose host is not the one of
 *   the project's source URL is dropped here, whatever the API sent.
 */
import type { MediaOut, Municipality, ProjectOut, PublicationStatus, UnitTypeOut } from "./api/client";
import { type ImageView, type ProjectMediaView, safeLinkUrl, safeMediaUrl, sourceHosts, youtubeId } from "./media";

export type UnitTypeStatus = "current" | "not-published" | "no-price";
/** A project is current with one current unit type, else not-published with one priced. */
export type ProjectStatus = UnitTypeStatus;

const STATUS: Record<PublicationStatus, UnitTypeStatus> = {
  current: "current",
  not_published: "not-published",
  no_price: "no-price",
};

/**
 * The view's status of an API status. Throws when it is missing or unknown: the API answering
 * is older than SPEC 13 (a deploy race), and a build that went on would publish retired prices
 * as current, so it must stop instead.
 */
function viewStatus(status: PublicationStatus | undefined, what: string): UnitTypeStatus {
  const mapped = status === undefined ? undefined : STATUS[status];
  if (mapped === undefined) {
    throw new Error(`${what} has no known publication status (${String(status)}): is the API older than the site?`);
  }
  return mapped;
}

export type UnitTypeView = {
  id: string;
  name: string;
  bedrooms: number | null;
  bathrooms: number | null;
  /** Private area when known, built area otherwise. */
  areaM2: number;
  areaBasis: "private" | "built";
  /** Both areas as reported, for the comparison, which keeps to one of them (SPEC 11d). */
  privateAreaM2: number | null;
  builtAreaM2: number | null;
  /** Latest price, only while the unit type is current. */
  priceCop: number | null;
  /** The last price seen, whatever the status; null without prices. */
  lastPriceCop: number | null;
  /** Price per m² on areaBasis, only while the unit type is current. */
  pricePerM2Cop: number | null;
  /** ISO day of the last observation. */
  observedOn: string | null;
  firstPrice: { priceCop: number; observedOn: string } | null;
  /** As the API gives it, one decimal; null with a single day of prices. */
  changePct: number | null;
  status: UnitTypeStatus;
  /** The developer's floor plan of this unit type, and its own tour (SPEC 14). */
  floorPlan: ImageView | null;
  tourUrl: string | null;
};

export type ProjectView = {
  slug: string;
  name: string;
  developer: { name: string; slug: string };
  municipality: Municipality;
  neighborhood: string | null;
  location: { lat: number; lon: number } | null;
  sourceUrl: string;
  status: ProjectStatus;
  /** The most recent observation among its unit types. */
  lastObservedOn: string | null;
  /** The cheapest current unit type. */
  from: UnitTypeView | null;
  /** Only when not-published: the cheapest unit type seen on lastObservedOn, its last price. */
  lastSeen: UnitTypeView | null;
  /** Current ones first, by price; then the rest, by name. */
  unitTypes: UnitTypeView[];
  /** The cover's small copy (or the cover), on the developer's site; null without images. */
  coverImageUrl: string | null;
  /** The project's own images, tours and videos (SPEC 14). */
  media: ProjectMediaView;
};

/** Display names of the municipalities (the API sends slugs). */
export const MUNICIPALITY_NAMES: Record<Municipality, string> = {
  medellin: "Medellín",
  bello: "Bello",
  itagui: "Itagüí",
  envigado: "Envigado",
  sabaneta: "Sabaneta",
  la_estrella: "La Estrella",
  caldas: "Caldas",
  copacabana: "Copacabana",
  girardota: "Girardota",
  barbosa: "Barbosa",
};

const byName = (a: { name: string }, b: { name: string }) =>
  a.name.localeCompare(b.name, "es-CO", { numeric: true, sensitivity: "base" });

/** Current first, cheapest first (then by name); the rest by name. */
function compareUnitTypes(a: UnitTypeView, b: UnitTypeView): number {
  const aCurrent = a.priceCop !== null;
  const bCurrent = b.priceCop !== null;
  if (aCurrent !== bCurrent) return aCurrent ? -1 : 1;
  if (a.priceCop !== null && b.priceCop !== null && a.priceCop !== b.priceCop) {
    return a.priceCop - b.priceCop;
  }
  return byName(a, b);
}

/** The latest observation day among the unit types; ISO days compare as text. */
function latestDay(unitTypes: UnitTypeOut[]): string | null {
  let latest: string | null = null;
  for (const unit of unitTypes) {
    const day = unit.latest_price?.observed_on ?? null;
    if (day !== null && (latest === null || day > latest)) latest = day;
  }
  return latest;
}

/**
 * The view of one unit type.
 *
 * Throws if the unit type has no area: the schema requires one (docs/schema.md), so a missing
 * area means the contract broke, and the build should stop rather than show "0 m²".
 */
export function toUnitTypeView(unit: UnitTypeOut, hosts: ReadonlySet<string> = new Set()): UnitTypeView {
  const areaM2 = unit.private_area_m2 ?? unit.built_area_m2;
  if (areaM2 === null) throw new Error(`unit type ${unit.id} (${unit.name}) has no area`);
  const latest = unit.latest_price;
  const status = viewStatus(unit.status, `unit type ${unit.id} (${unit.name})`);
  const current = status === "current";
  return {
    id: unit.id,
    name: unit.name,
    bedrooms: unit.bedrooms,
    bathrooms: unit.bathrooms,
    areaM2,
    areaBasis: unit.area_basis,
    privateAreaM2: unit.private_area_m2,
    builtAreaM2: unit.built_area_m2,
    priceCop: current && latest ? latest.price_cop : null,
    lastPriceCop: latest?.price_cop ?? null,
    pricePerM2Cop: current ? unit.price_per_m2_cop : null,
    observedOn: latest?.observed_on ?? null,
    firstPrice: unit.first_price
      ? { priceCop: unit.first_price.price_cop, observedOn: unit.first_price.observed_on }
      : null,
    changePct: unit.change_since_first_pct,
    status,
    floorPlan: unit.floor_plan ? toImageView(unit.floor_plan, hosts) : null,
    tourUrl: unit.tour_url ? safeLinkUrl(unit.tour_url) : null,
  };
}

/** An image whose URL is on `hosts`; its small copy is kept only if it is there too. */
function toImageView(media: MediaOut, hosts: ReadonlySet<string>): ImageView | null {
  const url = safeMediaUrl(media.url, hosts);
  if (url === null) return null;
  const thumbUrl = media.thumb_url ? safeMediaUrl(media.thumb_url, hosts) : null;
  return {
    url,
    thumbUrl,
    width: media.width,
    thumbWidth: thumbUrl === null ? null : media.thumb_width,
  };
}

/** The project's media, each URL checked; what fails a check is left out. */
function toMediaView(media: readonly MediaOut[], hosts: ReadonlySet<string>): ProjectMediaView {
  const view: ProjectMediaView = { images: [], tours: [], videoIds: [] };
  for (const item of media) {
    if (item.kind === "image") {
      const image = toImageView(item, hosts);
      if (image) view.images.push(image);
    } else if (item.kind === "tour") {
      const tour = safeLinkUrl(item.url);
      if (tour) view.tours.push(tour);
    } else if (item.kind === "video") {
      const id = youtubeId(item.url);
      if (id) view.videoIds.push(id);
    }
  }
  return view;
}

/**
 * The view of a project. Takes a ProjectOut and copies only its fields, so a detail with
 * history passed by mistake still leaves the history out of the static site.
 */
export function toProjectView(project: ProjectOut): ProjectView {
  const lastObservedOn = latestDay(project.unit_types);
  const hosts = sourceHosts(project.source_url);
  const unitTypes = project.unit_types.map((unit) => toUnitTypeView(unit, hosts)).sort(compareUnitTypes);
  const first = unitTypes[0];
  const status = viewStatus(project.status, `project ${project.slug}`);
  return {
    slug: project.slug,
    name: project.name,
    developer: { name: project.developer.name, slug: project.developer.slug },
    municipality: project.municipality,
    neighborhood: project.neighborhood,
    location: project.location ? { lat: project.location.lat, lon: project.location.lon } : null,
    sourceUrl: project.source_url,
    status,
    lastObservedOn,
    // After the sort, a current unit type comes first if there is any.
    from: first?.status === "current" ? first : null,
    lastSeen: status === "not-published" ? cheapestSeenOn(unitTypes, lastObservedOn) : null,
    unitTypes,
    coverImageUrl: project.cover_image_url ? safeMediaUrl(project.cover_image_url, hosts) : null,
    media: toMediaView(project.media, hosts),
  };
}

/** The unit type with the lowest last price among those last seen on `day`. */
function cheapestSeenOn(unitTypes: UnitTypeView[], day: string | null): UnitTypeView | null {
  let cheapest: UnitTypeView | null = null;
  for (const unit of unitTypes) {
    if (unit.observedOn !== day || unit.lastPriceCop === null) continue;
    if (cheapest === null || unit.lastPriceCop < (cheapest.lastPriceCop ?? Infinity)) cheapest = unit;
  }
  return cheapest;
}
