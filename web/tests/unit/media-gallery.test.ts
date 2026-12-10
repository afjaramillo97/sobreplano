import { describe, expect, it } from "vitest";
import {
  COLLAGE_CELLS,
  collageLayout,
  type DeferredImage,
  isCropped,
  offersAll,
  releaseImage,
  slideNumber,
} from "../../src/lib/media-gallery";

describe("collageLayout", () => {
  it("one image takes the whole width", () => {
    const layout = collageLayout(1);
    expect(layout.grid).toBe("lg:grid-cols-1");
    expect(layout.cell(0)).toBe("");
    expect(layout.sizes(0)).toBe("(min-width: 1024px) 1120px, 100vw");
  });

  it("two images are two halves", () => {
    const layout = collageLayout(2);
    expect(layout.grid).toBe("lg:grid-cols-2");
    expect([layout.cell(0), layout.cell(1)]).toEqual(["", ""]);
  });

  it("three or four put the large one at the left and stack the rest", () => {
    expect(collageLayout(3).grid).toBe("lg:grid-cols-2 lg:grid-rows-2");
    expect(collageLayout(3).cell(0)).toBe("lg:row-span-2");
    expect(collageLayout(4).grid).toBe("lg:grid-cols-2 lg:grid-rows-3");
    expect(collageLayout(4).cell(0)).toBe("lg:row-span-3");
  });

  it("five or more: the large one over two by two, four cells, the rest only in the strip", () => {
    const layout = collageLayout(8);
    expect(layout.grid).toBe("lg:grid-cols-4 lg:grid-rows-2");
    expect(layout.cell(0)).toBe("lg:col-span-2 lg:row-span-2");
    expect([1, 2, 3, 4].map(layout.cell)).toEqual(["", "", "", ""]);
    expect([5, 6, 7].map(layout.cell)).toEqual(["lg:hidden", "lg:hidden", "lg:hidden"]);
    expect(layout.sizes(0)).toBe("(min-width: 1024px) 556px, 100vw");
    expect(layout.sizes(1)).toBe("(min-width: 1024px) 274px, 100vw");
  });
});

describe("offersAll", () => {
  it("shows the button with more images than cells, or when a cell crops", () => {
    expect(offersAll(COLLAGE_CELLS + 1, false)).toBe(true);
    expect(offersAll(COLLAGE_CELLS, false)).toBe(false);
    expect(offersAll(2, true)).toBe(true);
  });
});

describe("isCropped", () => {
  it("is true when the image's shape differs from the cell's", () => {
    expect(isCropped({ width: 1000, height: 750 }, { width: 556, height: 440 })).toBe(true);
    expect(isCropped({ width: 1000, height: 750 }, { width: 400, height: 300 })).toBe(false);
  });

  it("is false before the image has a size", () => {
    expect(isCropped({ width: 0, height: 0 }, { width: 400, height: 300 })).toBe(false);
  });
});

describe("slideNumber", () => {
  it("counts from 1 and never past the last slide", () => {
    expect(slideNumber(0, 390, 8)).toBe(1);
    expect(slideNumber(390 * 2 + 10, 390, 8)).toBe(3);
    expect(slideNumber(390 * 20, 390, 8)).toBe(8);
    expect(slideNumber(0, 0, 8)).toBe(1);
  });
});

describe("releaseImage", () => {
  const deferred = (dataset: Record<string, string>): DeferredImage => ({ dataset: { ...dataset }, srcset: "", src: "" });

  it("moves the deferred URL and srcset into the image, once", () => {
    const image = deferred({ deferSrc: "https://a.test/big.webp", deferSrcset: "https://a.test/s.webp 420w, https://a.test/big.webp 3072w" });
    releaseImage(image);
    expect(image.src).toBe("https://a.test/big.webp");
    expect(image.srcset).toBe("https://a.test/s.webp 420w, https://a.test/big.webp 3072w");
    expect(image.dataset).toEqual({});
  });

  it("without a srcset sets only the URL", () => {
    const image = deferred({ deferSrc: "https://a.test/big.webp" });
    releaseImage(image);
    expect([image.src, image.srcset]).toEqual(["https://a.test/big.webp", ""]);
  });

  it("leaves an image that was not deferred alone", () => {
    const image: DeferredImage = { dataset: {}, srcset: "", src: "https://a.test/first.webp" };
    releaseImage(image);
    expect(image.src).toBe("https://a.test/first.webp");
  });
});
