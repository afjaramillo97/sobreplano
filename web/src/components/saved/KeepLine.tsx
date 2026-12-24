// The save line (SPEC 17b), under the calculator and in "Mi perfil": only here, saved in the account,
// or changed since. Each change goes up with a tap. "Olvidar mis datos" clears this browser alone.
//
// It joins classes with cx and loads its icon apart: the calculator has a JavaScript budget
// (docs/frontend.md), and the check only shows to someone signed in.
import { cx } from "class-variance-authority";
import { lazy, Suspense, useEffect, useRef, useState } from "react";

import { buttonVariants } from "@/components/ui/button-variants";
import { formatDate } from "@/lib/format";
import { bogotaDay } from "@/lib/legal";
import type { KeptState } from "./useKept";

const Icon = lazy(() => import("@/components/Icon"));

const TEXTS = {
  simulation: {
    unsaved:
      "Tu simulación está solo en este navegador. Si la guardas en tu cuenta, la tienes en todos tus dispositivos.",
    saved: (day: string) => `Guardada en tu cuenta el ${day}`,
    changed: (day: string) =>
      `Cambiaste tu simulación después de guardarla. Tu cuenta todavía tiene la del ${day}.`,
  },
  profile: {
    unsaved: "Tu perfil está solo en este navegador. Si lo guardas en tu cuenta, lo tienes en todos tus dispositivos.",
    saved: (day: string) => `Guardado en tu cuenta el ${day}`,
    changed: (day: string) => `Cambiaste tu perfil después de guardarlo. Tu cuenta todavía tiene el del ${day}.`,
  },
};

type Props = {
  kind: keyof typeof TEXTS;
  state: KeptState;
  /** Off while there is nothing to save, or a field is wrong. */
  canSave: boolean;
  /** The browser keeps nothing: what is typed is lost on leaving. */
  memoryOnly?: boolean;
  onForget: () => void;
};

export function KeepLine({ kind, state, canSave, memoryOnly = false, onForget }: Props) {
  const { status, savedAt, loading, busy } = state;
  const texts = TEXTS[kind];
  const day = savedAt ? formatDate(bogotaDay(new Date(savedAt))) : "";
  const saved = status === "saved";
  const message = useRef<HTMLParagraphElement>(null);
  const [clicked, setClicked] = useState(false);
  // The button goes away once saved: the focus goes to what happened, which is then read.
  useEffect(() => {
    if (!clicked || busy) return;
    setClicked(false);
    if (saved) message.current?.focus();
  }, [clicked, busy, saved]);

  return (
    <div className={cx("flex flex-col items-start gap-3", loading && "invisible")}>
      {saved ? (
        <div className="flex flex-col gap-2">
          <p
            ref={message}
            tabIndex={-1}
            className="flex items-center gap-2 text-body-sm font-bold text-text-primary outline-hidden"
          >
            <span aria-hidden="true" className="flex size-5 shrink-0 text-action">
              <Suspense fallback={null}>
                <Icon name="check-circle-outline" size={20} />
              </Suspense>
            </span>
            {texts.saved(day)}
          </p>
          <p className="text-body-sm text-text-secondary">
            “Olvidar mis datos” borra solo la copia de este navegador. La de tu cuenta se borra en{" "}
            <a
              href="/cuenta/#guardado"
              className="font-bold text-action-soft-text underline underline-offset-4 hover:text-action"
            >
              Guardado
            </a>
            .
          </p>
        </div>
      ) : (
        <p className="text-body-sm text-text-secondary">
          {status === "changed"
            ? texts.changed(day)
            : memoryOnly
              ? "Este navegador no deja guardar datos: se pierden al salir de la página. Si los guardas en tu cuenta, los tienes en todos tus dispositivos."
              : texts.unsaved}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        {!saved && (
          <button
            type="button"
            disabled={!canSave}
            // Not disabled while it waits: it would lose the focus that the windows give back.
            aria-disabled={busy}
            onClick={(event) => {
              event.currentTarget.focus(); // Safari does not focus a clicked button
              setClicked(true);
              void state.save();
            }}
            className={cx(buttonVariants({ variant: "outline", size: "sm" }), "cursor-pointer")}
          >
            {status === "changed" ? "Actualizar en mi cuenta" : "Guardar en mi cuenta"}
          </button>
        )}
        <button
          type="button"
          onClick={onForget}
          className={cx(buttonVariants({ variant: "ghost", size: "sm" }), "cursor-pointer")}
        >
          Olvidar mis datos
        </button>
      </div>
    </div>
  );
}
