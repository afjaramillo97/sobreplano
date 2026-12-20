import { describe, expect, it } from "vitest";

import {
  addRecord,
  clearPrivacy,
  EMPTY_PRIVACY,
  exportData,
  isAuthorized,
  needsNewPermission,
  PRIVACY_KEY,
  readPrivacy,
  type StoredPrivacy,
  withSubject,
  writePrivacy,
} from "../../src/lib/privacy-store";
import { MemoryStorage } from "./memory-storage";

const SUBJECT = "0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d";
const YES = { id: "e1", at: "2026-12-20T15:00:00Z", version: 1, granted: true };
const NO = { id: "e2", at: "2026-12-21T15:00:00Z", version: 1, granted: false };

describe("the privacy store", () => {
  it("round-trips and starts empty", () => {
    const storage = new MemoryStorage();
    expect(readPrivacy(storage)).toEqual(EMPTY_PRIVACY);
    const privacy: StoredPrivacy = { subjectRef: SUBJECT, records: [YES], promptDismissed: false };
    expect(writePrivacy(storage, privacy)).toBe(true);
    expect(readPrivacy(storage)).toEqual(privacy);
    expect(clearPrivacy(storage)).toBe(true);
    expect(storage.getItem(PRIVACY_KEY)).toBeNull();
  });

  it("drops records it cannot read and survives a missing storage", () => {
    const storage = new MemoryStorage();
    storage.setItem(PRIVACY_KEY, JSON.stringify({ subjectRef: SUBJECT, records: [YES, { id: 3 }] }));
    expect(readPrivacy(storage).records).toEqual([YES]);
    expect(readPrivacy(null)).toEqual(EMPTY_PRIVACY);
    expect(writePrivacy(null, EMPTY_PRIVACY)).toBe(false);
  });

  it("creates the subject id only once, at the first permission", () => {
    let calls = 0;
    const newId = () => {
      calls += 1;
      return SUBJECT;
    };
    const first = withSubject(EMPTY_PRIVACY, newId);
    expect(first.subjectRef).toBe(SUBJECT);
    expect(withSubject(first, newId)).toBe(first);
    expect(calls).toBe(1);
  });
});

describe("whether the profile may go", () => {
  const given = addRecord({ ...EMPTY_PRIVACY, subjectRef: SUBJECT }, YES);

  it("needs a yes to this build's notice", () => {
    expect(isAuthorized(given, 1)).toBe(true);
    expect(isAuthorized(EMPTY_PRIVACY, 1)).toBe(false);
    expect(isAuthorized(addRecord(given, NO), 1)).toBe(false);
  });

  it("stops at a new notice version until the person authorizes again (pantalla 5)", () => {
    expect(isAuthorized(given, 2)).toBe(false);
    expect(needsNewPermission(given, 2)).toBe(true);
    expect(needsNewPermission(given, 1)).toBe(false);
    expect(needsNewPermission(addRecord(given, NO), 2)).toBe(false); // a withdrawal asks nothing
  });
});

describe("Descargar mis datos", () => {
  it("has the profile and the local records", () => {
    const privacy = addRecord({ ...EMPTY_PRIVACY, subjectRef: SUBJECT }, YES);
    const data = JSON.parse(exportData(privacy, { incomeBracket: "up_to_2", caja: "comfama" }, new Date("2026-12-22T00:00:00Z")));
    expect(data).toEqual({
      exportedAt: "2026-12-22T00:00:00.000Z",
      subjectRef: SUBJECT,
      profile: { incomeBracket: "up_to_2", caja: "comfama" },
      consentRecords: [YES],
    });
  });
});
