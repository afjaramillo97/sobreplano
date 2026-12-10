/**
 * The project page's photo collage and its dialog (SPEC 14), without hydrating anything.
 *
 * The gallery is static HTML (ProjectGallery.astro); this module only lays it out and wires its
 * buttons. From 1024 px a collage after Airbnb's: one large image and four small ones, 440 high.
 * Below, one image at a time with horizontal scroll-snap and a "1 / N" counter. Every cell and
 * "Mostrar más" open a native <dialog> with all the images, whole, in one column. Only the first
 * image comes with its URL: the rest get theirs at once in the collage, and on the strip's first
 * swipe on a phone, so they do not compete with the first one for the bandwidth.
 */

/** From this width the strip is the collage, with five images on screen (Tailwind's lg). */
const COLLAGE_QUERY = "(min-width: 1024px)";

/** How many images the collage shows; the dialog shows them all. */
export const COLLAGE_CELLS = 5;

export type CollageLayout = {
  /** Classes of the list from 1024 px: its grid. */
  grid: string;
  /** Classes of each item by index: the first one's span, and hidden past the collage. */
  cell: (index: number) => string;
  /** The `sizes` of each item's image: its width in the collage, the full width below. */
  sizes: (index: number) => string;
};

// Literal class names, so Tailwind finds them in this file.
const GRIDS: Record<number, { grid: string; first: string; firstWidth: string; restWidth: string }> = {
  1: { grid: "lg:grid-cols-1", first: "", firstWidth: "1120px", restWidth: "1120px" },
  2: { grid: "lg:grid-cols-2", first: "", firstWidth: "556px", restWidth: "556px" },
  3: { grid: "lg:grid-cols-2 lg:grid-rows-2", first: "lg:row-span-2", firstWidth: "556px", restWidth: "556px" },
  4: { grid: "lg:grid-cols-2 lg:grid-rows-3", first: "lg:row-span-3", firstWidth: "556px", restWidth: "556px" },
  5: {
    grid: "lg:grid-cols-4 lg:grid-rows-2",
    first: "lg:col-span-2 lg:row-span-2",
    firstWidth: "556px",
    restWidth: "274px",
  },
};

/**
 * The collage for `count` images: 1, the whole width; 2, two halves; 3 or 4, the large one at
 * the left and the rest stacked at the right; 5 or more, the large one over two columns and two
 * rows and four cells beside it.
 */
export function collageLayout(count: number): CollageLayout {
  const shape = GRIDS[Math.min(Math.max(count, 1), COLLAGE_CELLS)] ?? GRIDS[COLLAGE_CELLS];
  if (!shape) throw new Error("the collage has no layout");
  return {
    grid: shape.grid,
    cell: (index) => (index === 0 ? shape.first : index >= COLLAGE_CELLS ? "lg:hidden" : ""),
    sizes: (index) => `(min-width: 1024px) ${index === 0 ? shape.firstWidth : shape.restWidth}, 100vw`,
  };
}

/** "Mostrar más" shows with more images than cells, or when a cell crops its image. */
export function offersAll(count: number, cropped: boolean): boolean {
  return count > COLLAGE_CELLS || cropped;
}

/** Whether an image drawn with object-cover in `box` loses part of it (2 % tolerance). */
export function isCropped(natural: { width: number; height: number }, box: { width: number; height: number }): boolean {
  if (natural.width <= 0 || natural.height <= 0 || box.width <= 0 || box.height <= 0) return false;
  const ratio = natural.width / natural.height / (box.width / box.height);
  return Math.abs(ratio - 1) > 0.02;
}

/** The slide on screen in the phone's strip, from 1, for the "1 / N" counter. */
export function slideNumber(scrollLeft: number, slideWidth: number, count: number): number {
  if (slideWidth <= 0 || count <= 0) return 1;
  return Math.min(Math.max(Math.round(scrollLeft / slideWidth) + 1, 1), count);
}

/** What releasing reads and writes of an image: the DOM's HTMLImageElement, or a test double. */
export type DeferredImage = { dataset: DOMStringMap; srcset: string; src: string };

/** Gives a deferred image (ProjectImage's `deferred`) its URL, once; any other is left alone. */
export function releaseImage(image: DeferredImage): void {
  const { deferSrc, deferSrcset } = image.dataset;
  if (deferSrc === undefined) return;
  if (deferSrcset) image.srcset = deferSrcset;
  image.src = deferSrc;
  delete image.dataset.deferSrc;
  delete image.dataset.deferSrcset;
}

/** Wires every gallery on the page. Safe to call once per page. */
export function initGalleries(doc: Document = document): void {
  for (const gallery of doc.querySelectorAll<HTMLElement>("[data-gallery]")) wireGallery(gallery, doc);
}

function wireGallery(gallery: HTMLElement, doc: Document): void {
  const dialog = gallery.querySelector<HTMLDialogElement>("[data-gallery-dialog]");
  const strip = gallery.querySelector<HTMLElement>("[data-gallery-strip]");
  const counter = gallery.querySelector<HTMLElement>("[data-gallery-counter]");
  const showAll = gallery.querySelector<HTMLButtonElement>("[data-gallery-all]");
  const count = Number(gallery.dataset.count ?? "0");
  if (!dialog || !strip) return;
  let opener: HTMLElement | null = null;

  const release = () => {
    for (const image of strip.querySelectorAll<HTMLImageElement>("img[data-defer-src]")) releaseImage(image);
  };
  const collage = window.matchMedia(COLLAGE_QUERY);
  if (collage.matches) release();
  else {
    collage.addEventListener("change", release, { once: true });
    strip.addEventListener("scroll", release, { once: true, passive: true });
    strip.addEventListener("pointerdown", release, { once: true, passive: true });
  }

  const open = (index: number, from: HTMLElement) => {
    opener = from;
    dialog.showModal();
    doc.documentElement.classList.add("overflow-hidden");
    dialog.querySelector<HTMLElement>(`[data-gallery-item="${index}"]`)?.scrollIntoView({ block: "start" });
  };
  dialog.addEventListener("close", () => {
    doc.documentElement.classList.remove("overflow-hidden");
    opener?.focus();
  });
  dialog.querySelector("[data-gallery-close]")?.addEventListener("click", () => dialog.close());
  for (const cell of gallery.querySelectorAll<HTMLButtonElement>("[data-gallery-open]")) {
    cell.addEventListener("click", () => open(Number(cell.dataset.galleryOpen), cell));
  }
  showAll?.addEventListener("click", () => open(0, showAll));

  // "Mostrar más" without JavaScript would open nothing, so the HTML ships it hidden.
  const revealShowAll = () => {
    if (!showAll || !showAll.hidden) return;
    const cropped = [...strip.querySelectorAll<HTMLImageElement>("img[data-media]")].some(
      (image) =>
        image.complete &&
        image.offsetParent !== null &&
        isCropped({ width: image.naturalWidth, height: image.naturalHeight }, { width: image.clientWidth, height: image.clientHeight }),
    );
    if (offersAll(count, cropped)) showAll.hidden = false;
  };
  strip.addEventListener("load", revealShowAll, true);
  revealShowAll();

  if (counter) {
    let pending = false;
    strip.addEventListener("scroll", () => {
      if (pending) return;
      pending = true;
      requestAnimationFrame(() => {
        pending = false;
        counter.textContent = `${slideNumber(strip.scrollLeft, strip.clientWidth, count)} / ${count}`;
      });
    });
  }
}
