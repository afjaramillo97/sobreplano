import { describe, expect, it } from "vitest";
import { isPlainClick } from "../../src/lib/plan-viewer";

describe("isPlainClick", () => {
  const plain = { button: 0, metaKey: false, ctrlKey: false, shiftKey: false, altKey: false };

  it("opens the viewer on a plain click", () => {
    expect(isPlainClick(plain)).toBe(true);
  });

  it("leaves to the browser the middle button and any modifier: another tab, a window, a download", () => {
    expect(isPlainClick({ ...plain, button: 1 })).toBe(false);
    expect(isPlainClick({ ...plain, metaKey: true })).toBe(false);
    expect(isPlainClick({ ...plain, ctrlKey: true })).toBe(false);
    expect(isPlainClick({ ...plain, shiftKey: true })).toBe(false);
    expect(isPlainClick({ ...plain, altKey: true })).toBe(false);
  });
});
