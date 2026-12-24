/**
 * Which links of an advisor answer stay links (SPEC 11c): project pages of this site and https
 * pages of the developers in the catalog. Anything else stays as text.
 *
 * An answer is untrusted input: a scraped page could have slipped a link into what the model
 * says (docs/security.md, prompt injection), so the allow list comes from the catalog of the
 * build, never from the answer.
 */

import { referralUrl } from "@/lib/media";

/** A link that may be rendered, whether it leaves the site, and the project it is about, if any. */
export type SafeLink = { href: string; external: boolean; project?: string | undefined };

/** Decides, for one href of an answer, the link to render or null for plain text. */
export type LinkPolicy = (href: string) => SafeLink | null;

const PROJECT_PATH = /^\/proyectos\/[a-z0-9]+(?:-[a-z0-9]+)*\/?$/;
// Any origin works as the base: it only resolves relative paths, and a path that escapes it
// (//host, /\host) ends with another origin and is refused.
const BASE = "https://sobreplano.invalid";

/** The host without a leading "www.", lower case, so both spellings of a domain match. */
function bareHost(hostname: string): string {
  return hostname.toLowerCase().replace(/^www\./, "");
}

/** The hosts of the catalog's https source URLs; other schemes and bad URLs are skipped. */
export function allowedHostsFrom(sourceUrls: readonly string[]): string[] {
  const hosts = new Set<string>();
  for (const url of sourceUrls) {
    try {
      const parsed = new URL(url);
      if (parsed.protocol === "https:") hosts.add(bareHost(parsed.hostname));
    } catch {
      // A catalog URL that does not parse adds no host.
    }
  }
  return [...hosts].sort();
}

/** What tells a project's page on its developer's site: host and path, however it is written. */
function pageKey(url: URL): string {
  return `${bareHost(url.hostname)}${url.pathname.replace(/\/+$/, "")}`;
}

/** The developer's page of each project, for the links of an answer to name it (SPEC 16). */
export function projectPages(projects: readonly { slug: string; sourceUrl: string }[]): Record<string, string> {
  return Object.fromEntries(projects.map(({ slug, sourceUrl }) => [pageKey(new URL(sourceUrl)), slug]));
}

/**
 * The policy for these developer hosts: /proyectos/{slug}/ inside the site, and https URLs on
 * those hosts, without credentials or a port. Everything else, javascript: and data: included,
 * is refused. A link to a project's own page (pages, from projectPages) gets the UTM tags.
 */
export function linkPolicy(allowedHosts: readonly string[], pages: Record<string, string> = {}): LinkPolicy {
  const hosts = new Set(allowedHosts.map(bareHost));
  return (href) => {
    const trimmed = href.trim();
    if (trimmed.startsWith("/")) return projectLink(trimmed);
    let url: URL;
    try {
      url = new URL(trimmed);
    } catch {
      return null;
    }
    if (url.protocol !== "https:" || url.username || url.password || url.port) return null;
    if (!hosts.has(bareHost(url.hostname))) return null;
    const key = pageKey(url);
    if (!Object.hasOwn(pages, key)) return { href: url.href, external: true };
    const project = pages[key] as string;
    return { href: referralUrl(url.href, project, "site"), external: true, project };
  };
}

/** The links of an answer's Markdown that leave the site and the policy lets through, in order. */
export function linksIn(markdown: string, policy: LinkPolicy): SafeLink[] {
  return [...markdown.matchAll(/\]\(\s*<?(https:[^\s)>]+)/g)].flatMap(([, href = ""]) => {
    const link = policy(href);
    return link?.external ? [link] : [];
  });
}

function projectLink(path: string): SafeLink | null {
  let url: URL;
  try {
    url = new URL(path, BASE);
  } catch {
    return null;
  }
  if (url.origin !== BASE || !PROJECT_PATH.test(url.pathname)) return null;
  const pathname = url.pathname.endsWith("/") ? url.pathname : `${url.pathname}/`;
  return { href: pathname, external: false, project: pathname.split("/")[2] };
}
