/**
 * Marks each developer image as loaded or failed, for the pulse and the fade (SPEC 14).
 *
 * One listener for the whole page, in the capture phase (load and error do not bubble), on every
 * img[data-media]: it works the same for the static gallery and for images React islands render
 * later. It sets data-state="loaded" | "failed" on the image and drops aria-busy from its frame.
 * No inline styles (the CSP has no 'unsafe-inline'): only attributes, read by global.css.
 */

export type MediaState = "loaded" | "failed";

/** What the reveal reads of an image: the DOM's HTMLImageElement, or a test double. */
export type ImageLike = {
  readonly complete: boolean;
  readonly naturalWidth: number;
  readonly dataset: DOMStringMap;
  closest(selector: string): { removeAttribute(name: string): void } | null;
};

const SELECTOR = "img[data-media]";
const FRAME = "[data-media-frame]";
const PULSE = "media-pulse";

/** The state of an image that may have finished before the script ran (from the cache). */
export function settledState(image: Pick<ImageLike, "complete" | "naturalWidth">): MediaState | null {
  if (!image.complete) return null;
  return image.naturalWidth > 0 ? "loaded" : "failed";
}

/** Marks one image and stops its frame's pulse. Never retries nor changes the URL. */
export function markImage(image: ImageLike, state: MediaState): void {
  image.dataset.state = state;
  image.closest(FRAME)?.removeAttribute("aria-busy");
}

/**
 * Puts every pulse under `root` on the document's clock, so all frames beat together whether
 * they came with the page or with an island mounted later. Uses the Web Animations API, not a
 * style: a CSS animation keeps running from its new start time.
 */
export function syncPulse(root: { getAnimations(options?: GetAnimationsOptions): Animation[] }): void {
  // A Document ignores the option and returns them all; an Element needs it for its subtree.
  for (const animation of root.getAnimations({ subtree: true })) {
    if ("animationName" in animation && animation.animationName === PULSE) animation.startTime = 0;
  }
}

/** Starts the reveal on a page: listens for every image and marks those already settled. */
export function startMediaReveal(doc: Document = document): void {
  const onSettle = (event: Event) => {
    const target = event.target;
    if (target instanceof HTMLImageElement && target.matches(SELECTOR)) {
      markImage(target, event.type === "load" ? "loaded" : "failed");
    }
  };
  doc.addEventListener("load", onSettle, true);
  doc.addEventListener("error", onSettle, true);
  // A deferred image (no src yet) counts as complete with no width: it has not failed, it waits.
  for (const image of doc.querySelectorAll<HTMLImageElement>(`${SELECTOR}:not([data-defer-src])`)) {
    const state = settledState(image);
    if (state !== null) markImage(image, state);
  }
  syncPulse(doc);
}
