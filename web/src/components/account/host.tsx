// Draws a window on a page that may have no React of its own (SPEC 17a, 17b), one at a time in
// each host. The caller gets a promise of what the person answered.
import type { ReactNode } from "react";
import { flushSync } from "react-dom";
import { createRoot, type Root } from "react-dom/client";

export type Show = <T>(draw: (done: (answer: T) => void) => ReactNode) => Promise<T>;

/** A place of its own at the end of the page; `draw` gets the callback that closes it. */
export function windowHost(): Show {
  let root: Root | null = null;
  return (draw) => {
    if (!root) {
      const container = document.createElement("div");
      document.body.append(container);
      root = createRoot(container);
    }
    const host = root;
    return new Promise((resolve) => {
      host.render(
        draw((answer) => {
          // Out of the page before the caller goes on: whoever asked may then move the focus.
          flushSync(() => host.render(null));
          resolve(answer);
        }),
      );
    });
  };
}
