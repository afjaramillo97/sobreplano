/**
 * The legal texts of legal/ as the site reads them (SPEC 15b): the data protection policy, the
 * subsidy profile's notice with its two checkboxes, and the line under the advisor's box.
 *
 * The notice is hashed exactly as the API hashes it (domain/consent.py, normalize_notice):
 * Unicode NFC, \n line endings, no trailing spaces per line, SHA-256 in lowercase hex. Every
 * consent event carries that hash; the API refuses any other.
 */

/** The policy's fields left to fill before publishing it; the build fails while one is left. */
export const POLICY_PLACEHOLDERS = [
  "[dirección de correspondencia]",
  "[teléfono]",
  "[fecha de publicación]",
] as const;

const CHECKBOX = "- [ ] ";

/** The notice text as it is hashed. */
export function normalizeNotice(text: string): string {
  return text
    .normalize("NFC")
    .replace(/\r\n?/g, "\n")
    .replace(/[ \t]+$/gm, "");
}

/** SHA-256, lowercase hex, of the normalized notice: the same as the API's notice_hash. */
export async function noticeHash(text: string): Promise<string> {
  const bytes = new TextEncoder().encode(normalizeNotice(text));
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

export type ParsedNotice = {
  /** The notice above the checkboxes, as Markdown. */
  body: string;
  /** In order: the permission, then the age confirmation. */
  checkboxes: [string, string];
};

/**
 * Split a notice into its text and its checkboxes: the lines that start with "- [ ] ".
 *
 * Throws when there are not exactly two, the permission and the age (legal/README.md, rule 3).
 */
export function parseNotice(text: string): ParsedNotice {
  const lines = normalizeNotice(text).split("\n");
  const boxes = lines.filter((line) => line.startsWith(CHECKBOX)).map((line) => line.slice(CHECKBOX.length));
  if (boxes.length !== 2) throw new Error(`a notice needs two checkboxes, found ${boxes.length}`);
  const body = lines
    .filter((line) => !line.startsWith(CHECKBOX))
    .join("\n")
    .trim();
  return { body, checkboxes: [boxes[0] as string, boxes[1] as string] };
}

export type Policy = { version: number; effectiveOn: string; body: string };

/**
 * The policy without its front matter, with its version and the day it rules from.
 *
 * Throws when a placeholder is left or the front matter is missing: an unfinished policy
 * never ships (legal/README.md, rule 5).
 */
export function parsePolicy(text: string): Policy {
  const left = POLICY_PLACEHOLDERS.filter((marker) => text.includes(marker));
  if (left.length > 0) throw new Error(`the policy still has ${left.join(", ")}`);
  const match = /^---\n([\s\S]*?)\n---\n([\s\S]*)$/.exec(normalizeNotice(text));
  if (!match) throw new Error("the policy has no front matter");
  const [, front = "", body = ""] = match;
  const version = Number(/^version:\s*(\d+)\s*$/m.exec(front)?.[1]);
  const effectiveOn = /^effective_on:\s*"?([^"\n]+)"?\s*$/m.exec(front)?.[1] ?? "";
  if (!Number.isInteger(version) || version < 1 || !effectiveOn) {
    throw new Error("the policy's front matter needs version and effective_on");
  }
  return { version, effectiveOn, body: body.trim() };
}

/** The version in a legal file's name: ".../v3.es.md" -> 3. */
export function versionOf(path: string): number {
  const version = Number(/\/v(\d+)\.[a-z]{2}\.md$/.exec(path)?.[1]);
  if (!Number.isInteger(version) || version < 1) throw new Error(`no version in ${path}`);
  return version;
}

/** The newest version of a set of files read by import.meta.glob: path -> text. */
export function latest(files: Record<string, string>): { version: number; text: string } {
  const versions = Object.entries(files).map(([path, text]) => ({ version: versionOf(path), text }));
  const newest = versions.sort((a, b) => b.version - a.version)[0];
  if (!newest) throw new Error("no legal file found");
  return newest;
}
