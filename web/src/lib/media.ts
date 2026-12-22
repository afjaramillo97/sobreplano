/**
 * The developers' images, tours and videos as the site shows them (SPEC 14).
 *
 * Only URLs: the browser loads every file from the developer's own server, and nothing is
 * downloaded, stored or resized by the site (constitution, principle 3). The API already
 * validated each URL; the build checks them again, because a page of the site is no place for
 * a URL it did not expect.
 */

/** An image or floor plan: the large file and the smaller copy the developer publishes. */
export type ImageView = { url: string; thumbUrl: string | null; width: number | null; thumbWidth: number | null };

/** A project's own media: images (cover first), tour URLs and YouTube ids. */
export type ProjectMediaView = { images: ImageView[]; tours: string[]; videoIds: string[] };

export const NO_MEDIA: ProjectMediaView = { images: [], tours: [], videoIds: [] };

/**
 * The fictitious catalog's local file server (SPEC 14, step 9), set only by the test builds
 * through PUBLIC_MEDIA_TEST_ORIGIN. A production build leaves it unset, so http is refused.
 */
export const MEDIA_TEST_ORIGIN: string | null = loopbackOrigin(import.meta.env.PUBLIC_MEDIA_TEST_ORIGIN);

const YOUTUBE_ID = /^[A-Za-z0-9_-]{11}$/;
const YOUTUBE_HOSTS = new Set(["youtube.com", "www.youtube.com", "youtube-nocookie.com", "www.youtube-nocookie.com"]);

/** The host without a leading "www.", lower case, so both spellings of a domain match. */
export function bareHost(hostname: string): string {
  return hostname.toLowerCase().replace(/^www\./, "");
}

/** The bare host of a project's source URL, the only host its images may come from. */
export function sourceHosts(sourceUrl: string): Set<string> {
  try {
    return new Set([bareHost(new URL(sourceUrl).hostname)]);
  } catch {
    return new Set();
  }
}

/**
 * The URL if it is an https image on one of `allowedHosts`, without credentials, port or
 * fragment; or, in a test build, on the local test server. Null otherwise.
 */
export function safeMediaUrl(
  url: string,
  allowedHosts: ReadonlySet<string>,
  testOrigin: string | null = MEDIA_TEST_ORIGIN,
): string | null {
  const parsed = parse(url);
  if (parsed === null || parsed.username || parsed.password || parsed.hash) return null;
  if (testOrigin !== null && parsed.origin === testOrigin) return parsed.href;
  if (parsed.protocol !== "https:" || parsed.port) return null;
  return allowedHosts.has(bareHost(parsed.hostname)) ? parsed.href : null;
}

/** A tour link: any https page without credentials or port (it opens in a new tab). */
export function safeLinkUrl(url: string): string | null {
  const parsed = parse(url);
  if (parsed === null || parsed.protocol !== "https:" || parsed.username || parsed.password || parsed.port) {
    return null;
  }
  return parsed.href;
}

/** The 11-character id of a YouTube watch, embed or youtu.be URL; null for anything else. */
export function youtubeId(url: string): string | null {
  const parsed = parse(url);
  if (parsed === null || parsed.protocol !== "https:") return null;
  const host = parsed.hostname.toLowerCase();
  let id: string | null = null;
  if (YOUTUBE_HOSTS.has(host) && parsed.pathname === "/watch") id = parsed.searchParams.get("v");
  else if (YOUTUBE_HOSTS.has(host) && parsed.pathname.startsWith("/embed/")) id = parsed.pathname.slice(7);
  else if (host === "youtu.be") id = parsed.pathname.slice(1);
  return id !== null && YOUTUBE_ID.test(id) ? id : null;
}

/** What a card shows: the small copy when there is one, so the original is never fetched. */
export function cardUrl(image: ImageView): string {
  return image.thumbUrl ?? image.url;
}

/** How many photos a listing card offers with its arrows (SPEC 14, step 14): the cover and 4. */
export const CARD_IMAGES = 5;

/** The photos a listing card shows, cover first, each its small copy when there is one. */
export function cardImages(images: readonly ImageView[]): string[] {
  return images.slice(0, CARD_IMAGES).map(cardUrl);
}

/**
 * "thumb 350w, url 1000w" when both widths are known, so the browser picks the small copy on a
 * phone and the original only where it is needed; undefined otherwise (src alone).
 */
export function imageSrcSet(image: ImageView): string | undefined {
  if (image.thumbUrl === null || image.width === null || image.thumbWidth === null) return undefined;
  return `${image.thumbUrl} ${image.thumbWidth}w, ${image.url} ${image.width}w`;
}

/**
 * The origins (scheme and host) the given projects' images come from, sorted, for the CSP's
 * img-src: covers, card photos, gallery images and floor plans, small copies included.
 */
export function mediaHostsFrom(
  projects: readonly {
    coverImageUrl: string | null;
    images?: readonly string[];
    media?: ProjectMediaView;
    unitTypes?: readonly { floorPlan: ImageView | null }[];
  }[],
): string[] {
  const origins = new Set<string>();
  const add = (url: string | null) => {
    const parsed = url === null ? null : parse(url);
    if (parsed !== null) origins.add(parsed.origin);
  };
  for (const project of projects) {
    add(project.coverImageUrl);
    for (const url of project.images ?? []) add(url);
    const plans = (project.unitTypes ?? []).flatMap((unit) => (unit.floorPlan ? [unit.floorPlan] : []));
    for (const image of [...(project.media?.images ?? []), ...plans]) {
      add(image.url);
      add(image.thumbUrl);
    }
  }
  return [...origins].sort();
}

/** At most this many preconnects: each one opens a connection, used or not (SPEC 14). */
export const MAX_PRECONNECTS = 4;

/**
 * The origins to preconnect to, in the order the page shows their images: the first covers
 * first. Duplicates and URLs that do not parse are skipped.
 */
export function preconnectOrigins(urls: readonly (string | null)[], max = MAX_PRECONNECTS): string[] {
  const origins: string[] = [];
  for (const url of urls) {
    const parsed = url === null ? null : parse(url);
    if (parsed !== null && !origins.includes(parsed.origin)) origins.push(parsed.origin);
    if (origins.length === max) break;
  }
  return origins;
}

/**
 * A link to the developer's site from a project's page, tagged so the developer's own analytics
 * says the visit came from here, about which project and from which kind of link.
 */
export function referralUrl(target: string, slug: string, kind: "site" | "tour" | "plan"): string {
  const url = new URL(target);
  url.searchParams.set("utm_source", "sobreplano");
  url.searchParams.set("utm_medium", "referral");
  url.searchParams.set("utm_campaign", slug);
  url.searchParams.set("utm_content", kind);
  return url.href;
}

/**
 * The chat with the developer's sales room (SPEC 16), with a first message that says where the
 * person saw the project: it is how the developer knows the contact comes from Sobreplano.
 */
export function whatsappUrl(number: string, projectName: string): string {
  const text = `Hola, vi el proyecto ${projectName} en Sobreplano (viviendasobreplano.com) y quiero más información.`;
  return `https://wa.me/${number}?text=${encodeURIComponent(text)}`;
}

function parse(url: string): URL | null {
  if (/[\s"'<>]/.test(url)) return null;
  try {
    return new URL(url);
  } catch {
    return null;
  }
}

/** The origin of an http loopback address, or null: anything else is never a test server. */
/** The origin PUBLIC_MEDIA_TEST_ORIGIN names, if it is http on 127.0.0.1; null otherwise or unset. */
export function loopbackOrigin(value: string | undefined): string | null {
  if (!value) return null;
  const parsed = parse(value);
  return parsed !== null && parsed.protocol === "http:" && parsed.hostname === "127.0.0.1" ? parsed.origin : null;
}

/** The ficha's video player, the only frame the site loads (SPEC 14), and only on a click. */
export const YOUTUBE_FRAME_ORIGIN = "https://www.youtube-nocookie.com";

/**
 * The img-src directive a page adds for these image origins, or null without any. Astro merges
 * it with the config's img-src ('self' data: blob:), so the page allows only the catalog's hosts.
 */
export function imgSrcDirective(origins: readonly string[]): `img-src ${string}` | null {
  return origins.length > 0 ? `img-src ${origins.join(" ")}` : null;
}
