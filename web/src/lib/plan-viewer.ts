/**
 * The project page's floor plan viewer (SPEC 14, step 16), without hydrating anything.
 *
 * "Ver planta" is a link to the plan on the developer's site, so without JavaScript, or with
 * Cmd, Ctrl, Shift or the middle button, it opens in another tab as before. A plain click opens
 * the page's one <dialog> instead (UnitTypesTable.astro): the plan whole over a dark backdrop,
 * beating while it loads (media-reveal.ts marks it), with the credit and the reference notice.
 * If the plan fails, its frame hides and the dialog keeps the link to the developer's site.
 */
import { markImage, settledState } from "@/lib/media-reveal";

/** What a plain click is: the main button, no modifier keys. */
export type ClickLike = {
  button: number;
  metaKey: boolean;
  ctrlKey: boolean;
  shiftKey: boolean;
  altKey: boolean;
};

/** Whether a click should open the viewer rather than follow the link (another tab, a download). */
export function isPlainClick(event: ClickLike): boolean {
  return event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;
}

/** Wires the page's plan links to its dialog. Safe to call once per page. */
export function initPlanViewer(doc: Document = document): void {
  const dialog = doc.querySelector<HTMLDialogElement>("[data-plan-dialog]");
  const title = dialog?.querySelector<HTMLElement>("[data-plan-title]");
  const frame = dialog?.querySelector<HTMLElement>("[data-plan-frame]");
  const image = dialog?.querySelector<HTMLImageElement>("[data-plan-image]");
  if (!dialog || !title || !frame || !image) return;
  let opener: HTMLElement | null = null;

  doc.addEventListener("click", (event) => {
    const link = event.target instanceof Element ? event.target.closest<HTMLAnchorElement>("a[data-plan]") : null;
    if (!link || !isPlainClick(event)) return;
    event.preventDefault();
    opener = link;
    title.textContent = `Planta ${link.dataset.plan ?? ""}`;
    image.alt = link.dataset.planAlt ?? "";
    frame.hidden = false;
    delete image.dataset.state;
    frame.setAttribute("aria-busy", "true");
    // Without the link's UTM tags: an image request is not a visit.
    image.src = link.dataset.planSrc ?? link.href;
    // The same plan again is already loaded: no load event will come.
    const state = settledState(image);
    if (state !== null) markImage(image, state);
    if (state === "failed") frame.hidden = true;
    dialog.showModal();
    doc.documentElement.classList.add("overflow-hidden");
  });
  image.addEventListener("error", () => {
    frame.hidden = true;
  });
  dialog.querySelector("[data-plan-close]")?.addEventListener("click", () => dialog.close());
  // A click on the backdrop lands on the dialog itself; its content covers the rest.
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
  dialog.addEventListener("close", () => {
    doc.documentElement.classList.remove("overflow-hidden");
    opener?.focus();
  });
}
