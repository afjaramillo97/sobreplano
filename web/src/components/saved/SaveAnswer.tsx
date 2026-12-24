// "Guardar esta respuesta" (SPEC 17b), under an answer of the advisor: the answer alone, never the
// question. The page asks the account once which ones it already has.
import { useEffect, useRef, useState, useSyncExternalStore } from "react";

import Icon from "@/components/Icon";
import { Button } from "@/components/ui/button";
import { answers } from "@/lib/account/answers";
import type { StoredMessage } from "@/lib/advisor/store";
import { bogotaDay } from "@/lib/legal";

const NONE: ReadonlySet<string> = new Set();

export function SaveAnswer({ message }: { message: StoredMessage & { role: "advisor" } }) {
  const kept = useSyncExternalStore(answers.subscribe, answers.snapshot, () => NONE);
  const answer = { text: message.text, day: bogotaDay(new Date(message.at)), projects: message.projects };
  const saved = kept.has(answers.keyOf(answer));
  const [busy, setBusy] = useState(false);
  const [clicked, setClicked] = useState(false);
  const status = useRef<HTMLParagraphElement>(null);
  // The button goes away once saved: the focus goes to what happened, which is then read.
  useEffect(() => {
    if (saved && clicked && !busy) status.current?.focus();
  }, [saved, clicked, busy]);
  if (saved) {
    return (
      <p
        ref={status}
        tabIndex={-1}
        className="flex min-h-(--size-control-sm) items-center gap-2 text-body-sm font-bold text-text-primary outline-hidden"
      >
        <Icon name="bookmark-bold" size={20} className="shrink-0 text-action" />
        <span>
          Respuesta guardada.{" "}
          <a
            href="/cuenta/#guardado"
            className="text-action-soft-text underline underline-offset-4 hover:text-action"
          >
            Ver<span className="sr-only"> lo guardado en tu cuenta</span>
          </a>
        </span>
      </p>
    );
  }
  const save = async () => {
    if (busy) return; // Not disabled meanwhile: it would lose the focus that the window gives back.
    setBusy(true);
    setClicked(true);
    await answers.keep(answer);
    setBusy(false);
  };
  return (
    <Button
      type="button"
      size="sm"
      variant="outline"
      aria-disabled={busy}
      onClick={(event) => {
        event.currentTarget.focus(); // Safari does not focus a clicked button
        void save();
      }}
    >
      <Icon name="bookmark-outline" className="text-action" />
      Guardar esta respuesta
    </Button>
  );
}
