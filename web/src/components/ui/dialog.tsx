// A centered window on the native <dialog>, like ui/sheet: Radix Dialog injects a <style> that
// the CSP blocks. showModal() moves the focus in, makes the page behind inert, closes on Esc and
// gives the focus back to the opener.
//
// Kit measures (SPEC 17a): 448 wide with 48 of padding, 16 radius, shadow-float, over the night
// color at 40 %. With `fullOnPhone` it takes the whole screen below 640 px, under a bar with the
// brand and the close button, as the kit's Login on a phone. A click outside does not close it:
// that would lose what the person typed.
import { type ReactNode, useEffect, useId, useRef } from "react";

import Icon from "@/components/Icon";
import { cn } from "@/lib/utils";

type Props = {
  open: boolean;
  /** Called once closed, by the button, by Esc or by `open` turning false. */
  onClose: () => void;
  title: string;
  children: ReactNode;
  fullOnPhone?: boolean;
  /** 680 wide, for two cards side by side (SPEC 17b). */
  wide?: boolean;
};

function Dialog({ open, onClose, title, children, fullOnPhone = false, wide = false }: Props) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
    if (!open) return;
    document.documentElement.classList.add("overflow-hidden");
    return () => document.documentElement.classList.remove("overflow-hidden");
  }, [open]);

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onClose={(event) => {
        // React also hears the close of a dialog opened inside this one.
        if (event.target === event.currentTarget) onClose();
      }}
      className={cn(
        "m-auto w-[calc(100%-2rem)] max-w-md rounded-lg border-0 bg-bg-surface p-0 text-text-primary shadow-float backdrop:bg-bg-night/40",
        wide && "sm:max-w-170",
        fullOnPhone &&
          "max-sm:m-0 max-sm:h-dvh max-sm:max-h-none max-sm:w-full max-sm:max-w-none max-sm:rounded-none max-sm:shadow-none",
      )}
    >
      {open && (
        <>
          <div
            className={cn(
              "absolute top-3 right-3",
              fullOnPhone &&
                "max-sm:static max-sm:flex max-sm:h-(--size-nav-mobile) max-sm:items-center max-sm:justify-between max-sm:border-b-(length:--border-width-default) max-sm:border-border max-sm:pr-3 max-sm:pl-6",
            )}
          >
            {fullOnPhone && (
              <span aria-hidden="true" className="text-h3 font-extrabold text-text-heading-alt sm:hidden">
                Sobreplano
              </span>
            )}
            <button
              type="button"
              aria-label="Cerrar"
              onClick={() => ref.current?.close()}
              className="flex size-(--size-control-md) items-center justify-center rounded-md text-text-primary outline-hidden hover:bg-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-solid focus-visible:outline-ring"
            >
              <Icon name="close-outline" size={20} />
            </button>
          </div>
          <div className="px-6 pt-12 pb-6 sm:p-12">
            <h2
              id={titleId}
              className={cn("text-h2 text-balance text-text-primary", fullOnPhone && "max-sm:text-center")}
            >
              {title}
            </h2>
            {children}
          </div>
        </>
      )}
    </dialog>
  );
}

export { Dialog };
