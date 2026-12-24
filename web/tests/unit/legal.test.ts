import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

import {
  bogotaDay,
  latest,
  normalizeNotice,
  noticeHash,
  parseNotice,
  parsePolicy,
  type Policy,
  policyInForce,
  policyToAnnounce,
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

// Migration 0020 (SPEC 17b, part B).
const PART_B_HASHES = {
  "account_sync/v1.es": "49140bcfbadeefcfdaf1dbcf4238e8dd5660e73e5f696deff2f106958eea80fb",
  "advisor_profile/v2.es": "a2f4e56ea248488fdcff14bf281dad6a217c8af8362be717210f2c2f54284cd9",
  "alerts/v2.es": "010e3b339386ea6b045ec04560982e0ea67f126fac80462931381f9f14176d94",
};

const ACCOUNT_HASHES = {
  es: "76f98214b84ef30f49c3ce1fe533ef9e834e1a0925a43a916205859b8ab86a94",
  en: "944ec9d8ef58f8c990c509ae3c60396439acedee40cc7f74b59ee9021f8ecddc",
};

describe("noticeHash", () => {
  it.each(Object.entries(ACCOUNT_HASHES))("gives the API's hash of the account's %s notice", async (lang, hash) => {
    expect(await noticeHash(read(`notices/account/v1.${lang}.md`))).toBe(hash);
  });

  it.each(Object.entries(PART_B_HASHES))("gives the API's hash of %s", async (name, hash) => {
    expect(await noticeHash(read(`notices/${name}.md`))).toBe(hash);
  });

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

  it("takes a notice with the permission alone, for someone whose account confirmed the age", () => {
    const { checkboxes } = parseNotice(read("notices/alerts/v1.es.md"));
    expect(checkboxes).toHaveLength(1);
    expect(checkboxes[0]).toMatch(/^Autorizo que Sobreplano me envíe por correo/);
  });

  it("refuses a notice with no checkbox or with three", () => {
    expect(() => parseNotice("Aviso.\n")).toThrow(/one or two checkboxes/);
    expect(() => parseNotice("Aviso.\n- [ ] Una.\n- [ ] Dos.\n- [ ] Tres.\n")).toThrow(/one or two checkboxes/);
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

describe("which policy rules", () => {
  const policy = (version: number, effectiveOn: string): Policy => ({ version, effectiveOn, body: "" });
  const policies = [policy(3, "2027-01-10"), policy(2, "2026-12-22"), policy(1, "2026-12-20")];

  it.each([
    ["2026-12-21", 1],
    ["2027-01-09", 2],
    ["2027-01-10", 3],
  ])("on %s, version %i", (day, version) => {
    expect(policyInForce(policies, day).version).toBe(version);
  });

  it("fails the build when none does yet", () => {
    expect(() => policyInForce(policies, "2026-12-19")).toThrow(/no policy rules/);
  });

  it.each([
    ["2027-01-06", null],
    ["2027-01-07", 3],
    ["2027-01-09", 3],
    ["2027-01-10", null],
    ["2026-12-31", null],
  ])("on %s announces %s", (day, version) => {
    expect(policyToAnnounce(policies, day)?.version ?? null).toBe(version);
  });

  it("announces version 4, the one of the alerts, three days before it rules", () => {
    const real = [1, 2, 3, 4].map((version) => parsePolicy(read(`policy/v${version}.es.md`)));
    expect(policyInForce(real, "2027-01-07").version).toBe(3);
    expect(policyToAnnounce(real, "2027-01-04")).toBeNull();
    expect(policyToAnnounce(real, "2027-01-05")?.version).toBe(4);
    expect(policyInForce(real, "2027-01-08").version).toBe(4);
  });

  it("announces version 5, the one of what an account keeps, once version 4 rules", () => {
    const real = [1, 2, 3, 4, 5].map((version) => parsePolicy(read(`policy/v${version}.es.md`)));
    expect(policyToAnnounce(real, "2027-01-05")?.version).toBe(4);
    expect(policyInForce(real, "2027-01-18").version).toBe(4);
    expect(policyToAnnounce(real, "2027-01-18")).toBeNull();
    expect(policyToAnnounce(real, "2027-01-19")?.version).toBe(5);
    expect(policyInForce(real, "2027-01-22").version).toBe(5);
  });

  it.each([1, 2, 3, 4, 5])("version %i says the same in both languages: number, date and sections", (version) => {
    const [es, en] = ["es", "en"].map((lang) => parsePolicy(read(`policy/v${version}.${lang}.md`)));
    expect([en?.version, en?.effectiveOn]).toEqual([es?.version, es?.effectiveOn]);
    const shape = (body = "") => body.split("\n").map((line) => /^(#+ \d*|\||- |\d+\.|\*\*)/.exec(line)?.[1] ?? "");
    expect(shape(en?.body)).toEqual(shape(es?.body));
  });

  it("counts the days in Bogotá", () => {
    expect(bogotaDay(new Date("2027-01-10T04:59:00Z"))).toBe("2027-01-09");
    expect(bogotaDay(new Date("2027-01-10T05:00:00Z"))).toBe("2027-01-10");
  });

  it("refuses a date it could not compare", () => {
    expect(() => parsePolicy('---\nversion: 3\neffective_on: "10 de enero"\n---\n\nTexto.\n')).toThrow(/YYYY-MM-DD/);
  });
});

describe("versions", () => {
  it("reads the version of a file and picks the newest", () => {
    expect(versionOf("../../legal/policy/v12.es.md")).toBe(12);
    expect(latest({ "/a/v1.es.md": "uno", "/a/v2.es.md": "dos" })).toEqual({ version: 2, text: "dos" });
    expect(() => versionOf("/a/policy.md")).toThrow();
  });
});
