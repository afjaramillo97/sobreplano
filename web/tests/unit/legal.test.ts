import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

import {
  latest,
  normalizeNotice,
  noticeHash,
  parseNotice,
  parsePolicy,
  versionOf,
} from "../../src/lib/legal";

const LEGAL = new URL("../../../legal/", import.meta.url);
const read = (path: string) => readFileSync(new URL(path, LEGAL), "utf8");

// The hashes the API pins (tests/unit/test_legal_texts.py and migration 0012): the site and the
// API must reach the same one from the same file, or every permission would be refused.
const API_HASHES = {
  es: "74dbf30eefc2c20a4824e3968b7311f6f6b082858d3e504c0f37a6e6adfc1c2b",
  en: "8d30aa7d282dd41e06d19e291ff32734df7895c8126f87bb61e0ce72fd9c29e2",
};

describe("noticeHash", () => {
  it.each(Object.entries(API_HASHES))("gives the API's hash of the %s notice", async (lang, hash) => {
    expect(await noticeHash(read(`notices/advisor_profile/v1.${lang}.md`))).toBe(hash);
  });

  it("ignores trailing spaces, \\r\\n and the Unicode form, not a word", async () => {
    const text = "Aviso de Itagüí.\n\n- [ ] Sí.\n";
    const same = await noticeHash(text);
    expect(await noticeHash(text.replace(/\n/g, "  \r\n"))).toBe(same);
    expect(await noticeHash(text.normalize("NFD"))).toBe(same);
    expect(await noticeHash(text.replace("Aviso", "Avisos"))).not.toBe(same);
  });

  it("normalizes like the API", () => {
    expect(normalizeNotice("a  b \r\n\r\n c\t\n")).toBe("a  b\n\n c\n");
  });
});

describe("parseNotice", () => {
  it("splits the notice from its two checkboxes, permission first", () => {
    const { body, checkboxes } = parseNotice(read("notices/advisor_profile/v1.es.md"));
    expect(body.startsWith("**Tu perfil de subsidio (opcional)**")).toBe(true);
    expect(body).not.toContain("- [ ]");
    expect(checkboxes[0]).toMatch(/^Autorizo/);
    expect(checkboxes[1]).toBe("Confirmo que soy mayor de 18 años.");
  });

  it("refuses a notice without exactly two checkboxes", () => {
    expect(() => parseNotice("Aviso.\n- [ ] Una.\n")).toThrow(/two checkboxes/);
  });
});

describe("parsePolicy", () => {
  it("reads the version and the day it rules from, without the front matter", () => {
    const policy = parsePolicy(read("policy/v1.es.md"));
    expect(policy.version).toBe(1);
    expect(policy.effectiveOn).toBe("2026-12-20");
    expect(policy.body.startsWith("# Política de tratamiento de datos personales")).toBe(true);
  });

  it.each(["[dirección de correspondencia]", "[teléfono]", "[fecha de publicación]"])(
    "fails the build while %s is left",
    (marker) => {
      const text = `---\nversion: 1\neffective_on: "2026-12-20"\n---\n\nTeléfono: ${marker}\n`;
      expect(() => parsePolicy(text)).toThrow(/still has/);
    },
  );

  it("keeps other brackets, which are text", () => {
    const text = '---\nversion: 2\neffective_on: "2027-01-01"\n---\n\nQueda como "[dato sensible]".\n';
    expect(parsePolicy(text).version).toBe(2);
  });
});

describe("versions", () => {
  it("reads the version of a file and picks the newest", () => {
    expect(versionOf("../../legal/policy/v12.es.md")).toBe(12);
    expect(latest({ "/a/v1.es.md": "uno", "/a/v2.es.md": "dos" })).toEqual({ version: 2, text: "dos" });
    expect(() => versionOf("/a/policy.md")).toThrow();
  });
});
