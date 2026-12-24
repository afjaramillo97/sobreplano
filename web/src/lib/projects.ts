/**
 * View model of a project, computed at build time from the API's ProjectOut.
 *
 * All price logic lives here (SPEC 11a §2), so components only format and lay out. Rules:
 * - Whether a unit type or a project is still published comes from the API's status (SPEC 13:
 *   docs/schema.md, publication rule); the site never decides it on its own.
 * - A "not-published" unit type has no current price and does not count for the "desde".
 * - "Desde" is the cheapest current unit type; the project's change is that unit type's.
 * - Without one, a current "Desde" the developer publishes for the whole project shows instead,
 *   always said to be the project's (SPEC 16). A sold or withdrawn project has no current price.
 * - Media are URLs on the developer's own site (SPEC 14): an image whose host is not the one of
 *   the project's source URL is dropped here, whatever the API sent.
 */
import type {
  HousingClass,
  MediaOut,
  Municipality,
  ProjectOut,
  ProjectStatus as ApiProjectStatus,
  PublicationStatus,
  UnitTypeOut,
} from "./api/client";
import { type ImageView, type ProjectMediaView, safeLinkUrl, safeMediaUrl, sourceHosts, youtubeId } from "./media";

export type UnitTypeStatus = "current" | "sold" | "not-published" | "no-price";
/**
 * The API's order: sold out, withdrawn from the developer's listing, then its prices.
 * "price-pending" is ours: a launch without a current price, had it one before or not (SPEC 17b).
 */
export type ProjectStatus =
  | "sold-out"
  | "withdrawn"
  | "current"
  | "price-pending"
  | "not-published"
  | "no-price";

const UNIT_STATUS: Record<PublicationStatus, UnitTypeStatus> = {
  current: "current",
  sold: "sold",
  not_published: "not-published",
  no_price: "no-price",
};

const PROJECT_STATUS: Record<ApiProjectStatus, ProjectStatus> = {
  sold_out: "sold-out",
  withdrawn: "withdrawn",
  current: "current",
  not_published: "not-published",
  no_price: "no-price",
};

/** What a project without a current price says instead of one. */
export function unpricedLabel(status: ProjectStatus | undefined): string {
  if (status === "sold-out") return "Vendido";
  if (status === "withdrawn" || status === "not-published") return "Ya no se publica";
  if (status === "price-pending") return "Lanzamiento · sin precio publicado";
  return "Sin precio publicado";
}

/** The calculator's choice for what the developer declares; null when it declares nothing. */
export function housingOf(housingClass: HousingClass): "vis" | "no-vis" | null {
  if (housingClass === "unknown") return null;
  return housingClass === "no_vis" ? "no-vis" : "vis";
}

/** Whether the developer announces it as social housing: VIS, VIP or both. */
export function isVis(housingClass: HousingClass): boolean {
  return housingOf(housingClass) === "vis";
}

/**
 * Whether the project is on offer: neither sold, nor withdrawn, nor without a price it had,
 * unless it is a launch, which may publish one again.
 */
export function isOffered(status: ProjectStatus): boolean {
  return status === "current" || status === "no-price" || status === "price-pending";
}

/**
 * The view's status of an API status. Throws when it is missing or unknown: the API answering
 * is older than SPEC 13 (a deploy race), and a build that went on would publish retired prices
 * as current, so it must stop instead.
 */
function viewStatus<S extends string, V>(known: Record<S, V>, status: S | undefined, what: string): V {
  const mapped: V | undefined = status === undefined ? undefined : known[status];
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

/** The "desde" the developer publishes for the whole project, tied to no unit type (SPEC 16). */
export type ProjectPrice = { priceCop: number; observedOn: string };

/** The last price seen of a project that has none now; name is null for the project's own. */
export type LastSeen = { name: string | null; lastPriceCop: number | null; observedOn: string | null };

export type ProjectView = {
  slug: string;
  name: string;
  developer: { name: string; slug: string };
  municipality: Municipality;
  neighborhood: string | null;
  location: { lat: number; lon: number } | null;
  sourceUrl: string;
  /** The sales room's WhatsApp, digits with the country code; null when not published. */
  whatsappNumber: string | null;
  status: ProjectStatus;
  /** The developer announces it as a launch. */
  launch: boolean;
  /** What the developer declares, never deduced from the price. */
  housingClass: HousingClass;
  /** The most recent observation: of a unit type or, without a current one, of the project. */
  lastObservedOn: string | null;
  /** The cheapest current unit type. */
  from: UnitTypeView | null;
  /** The project's own current "desde", only when no unit type has a current price. */
  projectFrom: ProjectPrice | null;
  /** Only without being on offer: the cheapest price seen on lastObservedOn. */
  lastSeen: LastSeen | null;
  /** Only of a launch without a current price that once had one: the cheapest of its last day. */
  lastPrice: ProjectPrice | null;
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
  const status = viewStatus(UNIT_STATUS, unit.status, `unit type ${unit.id} (${unit.name})`);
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
  const hosts = sourceHosts(project.source_url);
  const launch = project.sale_status === "launch";
  const apiStatus = viewStatus(PROJECT_STATUS, project.status, `project ${project.slug}`);
  const unpriced = apiStatus === "not-published" || apiStatus === "no-price";
  const status = launch && unpriced ? "price-pending" : apiStatus;
  const unitTypes = project.unit_types
    .map((unit) => offMarket(toUnitTypeView(unit, hosts), status))
    .sort(compareUnitTypes);
  // After the sort, a current unit type comes first if there is any.
  const from = unitTypes[0]?.status === "current" ? unitTypes[0] : null;
  const ownPrice = project.from_price;
  const unitDay = latestDay(project.unit_types);
  // With a current unit type the day is its price's; the project's own price may be newer.
  const ownDay = from === null ? (ownPrice?.observed_on ?? null) : null;
  const lastObservedOn = ownDay !== null && (unitDay === null || ownDay > unitDay) ? ownDay : unitDay;
  const seen: LastSeen | null =
    cheapestSeenOn(unitTypes, lastObservedOn) ??
    (ownPrice
      ? { name: null, lastPriceCop: ownPrice.price_cop, observedOn: ownPrice.observed_on }
      : null);
  return {
    slug: project.slug,
    name: project.name,
    developer: { name: project.developer.name, slug: project.developer.slug },
    municipality: project.municipality,
    neighborhood: project.neighborhood,
    location: project.location ? { lat: project.location.lat, lon: project.location.lon } : null,
    sourceUrl: project.source_url,
    whatsappNumber: project.whatsapp_number,
    status,
    launch,
    housingClass: project.housing_class,
    lastObservedOn,
    from,
    projectFrom:
      from === null && status === "current" && ownPrice?.current
        ? { priceCop: ownPrice.price_cop, observedOn: ownPrice.observed_on }
        : null,
    lastSeen: isOffered(status) ? null : seen,
    lastPrice:
      status === "price-pending" && seen?.lastPriceCop != null && seen.observedOn !== null
        ? { priceCop: seen.lastPriceCop, observedOn: seen.observedOn }
        : null,
    unitTypes,
    coverImageUrl: project.cover_image_url ? safeMediaUrl(project.cover_image_url, hosts) : null,
    media: toMediaView(project.media, hosts),
  };
}

/**
 * A unit type of a sold or withdrawn project loses its current price: the API keeps it current
 * for the days left of its publication window, but the project is no longer on offer.
 */
function offMarket(unit: UnitTypeView, project: ProjectStatus): UnitTypeView {
  if (unit.status !== "current" || (project !== "sold-out" && project !== "withdrawn")) return unit;
  const status = project === "sold-out" ? "sold" : "not-published";
  return { ...unit, status, priceCop: null, pricePerM2Cop: null };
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
