// public/_headers (SPEC 12 §5) against the <meta> policy of astro.config.mjs: the header may
// only add what a <meta> cannot carry, so the two policies never contradict each other.
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import config from "../../astro.config.mjs";

const HEADERS = readFileSync(new URL("../../public/_headers", import.meta.url), "utf8");
// Directives a browser ignores in a <meta> policy (CSP Level 3, §3.3).
const HEADER_ONLY = new Set(["frame-ancestors", "report-uri", "report-to", "sandbox"]);

/** The rules of a _headers file: path pattern -> header name (lower case) -> value. */
function parseHeaders(text: string): Map<string, Map<string, string>> {
  const rules = new Map<string, Map<string, string>>();
  let current: Map<string, string> | null = null;
  for (const line of text.split("\n")) {
    if (line.trim() === "" || line.trimStart().startsWith("#")) continue;
    if (!/^\s/.test(line)) {
      current = new Map();
      rules.set(line.trim(), current);
      continue;
    }
    const separator = line.indexOf(":");
    if (current === null || separator === -1) throw new Error(`bad _headers line: ${line}`);
    current.set(line.slice(0, separator).trim().toLowerCase(), line.slice(separator + 1).trim());
  }
  return rules;
}

function directiveNames(policy: string): string[] {
  return policy
    .split(";")
    .map((directive) => directive.trim().split(/\s+/)[0] ?? "")
    .filter((name) => name !== "");
}

const rules = parseHeaders(HEADERS);
const all = rules.get("/*");
const metaDirectives = (config.security?.csp as { directives: string[] }).directives;

describe("public/_headers", () => {
  it("has one rule, for every static file", () => {
    expect([...rules.keys()]).toEqual(["/*"]);
  });

  it("sends the security headers of SPEC 12", () => {
    expect(all?.get("referrer-policy")).toBe("strict-origin-when-cross-origin");
    expect(all?.get("x-content-type-options")).toBe("nosniff");
    expect(all?.get("permissions-policy")).toBe("camera=(), microphone=(), geolocation=()");
  });

  it("forbids framing the site, without reporting (no endpoint yet)", () => {
    const policy = all?.get("content-security-policy") ?? "";
    expect(policy).toBe("frame-ancestors 'none'");
    expect(directiveNames(policy)).not.toContain("report-to");
  });

  it("only uses directives a <meta> cannot carry, so it never narrows the <meta> policy", () => {
    const names = directiveNames(all?.get("content-security-policy") ?? "");
    expect(names.every((name) => HEADER_ONLY.has(name))).toBe(true);
  });

  it("and the <meta> policy carries none of them: each policy has its own directives", () => {
    const names = metaDirectives.flatMap(directiveNames);
    expect(names.length).toBeGreaterThan(0);
    expect(names.filter((name) => HEADER_ONLY.has(name))).toEqual([]);
  });
});
