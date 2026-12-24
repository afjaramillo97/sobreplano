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
  /** In order: the permission, then the age confirmation when the notice asks for it. */
  checkboxes: [string] | [string, string];
};

/**
 * Split a notice into its text and its checkboxes: the lines that start with "- [ ] ".
 *
 * One, the permission, or two, with the age: an account already confirmed it (SPEC 17b). Throws
 * for any other number (legal/README.md, rule 3).
 */
export function parseNotice(text: string): ParsedNotice {
  const lines = normalizeNotice(text).split("\n");
  const boxes = lines.filter((line) => line.startsWith(CHECKBOX)).map((line) => line.slice(CHECKBOX.length));
  const [permission, age] = boxes;
  if (permission === undefined || boxes.length > 2) {
    throw new Error(`a notice needs one or two checkboxes, found ${boxes.length}`);
  }
  const body = lines
    .filter((line) => !line.startsWith(CHECKBOX))
    .join("\n")
    .trim();
  return { body, checkboxes: age === undefined ? [permission] : [permission, age] };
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
  // The day decides which policy the site shows, so any other form stops the build.
  if (!Number.isInteger(version) || version < 1 || !/^\d{4}-\d{2}-\d{2}$/.test(effectiveOn)) {
    throw new Error("the policy's front matter needs version and effective_on, as YYYY-MM-DD");
  }
  return { version, effectiveOn, body: body.trim() };
}

/** Days before a new policy rules in which the footer announces it (SPEC 17a; policy, section 12). */
export const POLICY_NOTICE_DAYS = 3;

/** The day it is in Bogotá, as YYYY-MM-DD: policies start to rule on Colombian dates. */
export function bogotaDay(now: Date = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "America/Bogota" }).format(now);
}

/** The policy that rules on a day: the newest whose date has come. Throws when none has. */
export function policyInForce(policies: readonly Policy[], day: string): Policy {
  const ruling = policies.filter((policy) => policy.effectiveOn <= day).sort((a, b) => b.version - a.version)[0];
  if (!ruling) throw new Error(`no policy rules on ${day}`);
  return ruling;
}

/** The next policy, once it is POLICY_NOTICE_DAYS or fewer from ruling; null otherwise. */
export function policyToAnnounce(policies: readonly Policy[], day: string): Policy | null {
  const limit = new Date(`${day}T00:00:00Z`);
  limit.setUTCDate(limit.getUTCDate() + POLICY_NOTICE_DAYS);
  const until = limit.toISOString().slice(0, 10);
  const next = policies
    .filter((policy) => policy.effectiveOn > day && policy.effectiveOn <= until)
    .sort((a, b) => a.version - b.version)[0];
  return next ?? null;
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
