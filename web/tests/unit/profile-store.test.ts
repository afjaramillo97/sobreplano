import { describe, expect, it } from "vitest";

import {
  bracketInPesos,
  clearProfile,
  PROFILE_KEY,
  profileForApi,
  profileUpdatedAt,
  readProfile,
  suggestBracket,
  writeProfile,
} from "../../src/lib/profile-store";
import { MemoryStorage } from "./memory-storage";

const WAGE_2026 = 1_750_905;

describe("the profile store", () => {
  it("round-trips two codes and when, and nothing else", () => {
    const storage = new MemoryStorage();
    expect(readProfile(storage)).toBeNull();
    writeProfile(storage, { incomeBracket: "over_2_up_to_4", caja: "none" }, new Date("2026-12-24T15:00:00Z"));
    expect(JSON.parse(storage.getItem(PROFILE_KEY) ?? "")).toEqual({
      incomeBracket: "over_2_up_to_4",
      caja: "none",
      updatedAt: "2026-12-24T15:00:00.000Z",
    });
    expect(profileUpdatedAt(storage)).toBe("2026-12-24T15:00:00.000Z");
    expect(readProfile(storage)).toEqual({ incomeBracket: "over_2_up_to_4", caja: "none" });
    clearProfile(storage);
    expect(readProfile(storage)).toBeNull();
  });

  it("ignores codes it does not know", () => {
    const storage = new MemoryStorage();
    storage.setItem(PROFILE_KEY, JSON.stringify({ incomeBracket: "rich", caja: "comfama" }));
    expect(readProfile(storage)).toBeNull();
  });

  it("speaks the API's names", () => {
    expect(profileForApi({ incomeBracket: "up_to_2", caja: "comfama" })).toEqual({
      income_bracket: "up_to_2",
      caja: "comfama",
    });
  });
});

describe("the calculator's suggestion", () => {
  it.each([
    [3_000_000, "up_to_2"],
    [3_501_810, "up_to_2"],
    [3_501_811, "over_2_up_to_4"],
    [7_003_620, "over_2_up_to_4"],
    [7_003_621, "over_4"],
  ])("places %i in %s, upper limits included", (income, bracket) => {
    expect(suggestBracket(income, WAGE_2026)).toBe(bracket);
  });

  it("shows the brackets in pesos of the year", () => {
    expect(bracketInPesos("up_to_2", WAGE_2026)).toBe("hasta $ 3.501.810 al mes");
    expect(bracketInPesos("over_4", WAGE_2026)).toBe("más de $ 7.003.620 al mes");
    expect(bracketInPesos("undisclosed", WAGE_2026)).toBeNull();
  });
});
