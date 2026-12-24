// "Avísame" (SPEC 17b): turns on the news about subsidies or about the year's minimum wage where
// they come up. The email itself is a text the owner reviews; nothing is sent from here.
import { cx } from "class-variance-authority";
import { useEffect, useRef, useState } from "react";

import { buttonVariants } from "@/components/ui/button-variants";
import type { Topic } from "@/lib/account/following";

const TEXTS: Record<Topic, { title: string; text: string; done: string }> = {
  subsidy: {
    title: "Subsidios de vivienda",
    text: "Te escribimos cuando abre o cambia un programa.",
    done: "Listo: te avisaremos cuando abra o cambie un subsidio.",
  },
  wage: {
    title: "Salario mínimo del año",
    text: "Te escribimos cómo cambian el tope VIS y el subsidio de las cajas.",
    done: "Listo: te avisaremos cuando cambie el salario mínimo.",
  },
};

export default function TopicAlert({ topic, className }: { topic: Topic; className?: string }) {
  const [state, setState] = useState<"idle" | "busy" | "on">("idle");
  const { title, text, done } = TEXTS[topic];
  const message = useRef<HTMLParagraphElement>(null);
  // The button goes away once it is on: the focus goes to what happened, which is then read.
  useEffect(() => {
    if (state === "on") message.current?.focus();
  }, [state]);
  const turnOn = async () => {
    if (state === "busy") return; // Not disabled meanwhile: it would lose the focus that the window gives back.
    setState("busy");
    try {
      const { askForTopic } = await import("@/lib/account/following");
      setState((await askForTopic(topic)) ? "on" : "idle");
    } catch {
      setState("idle");
    }
  };
  return (
    <div
      className={cx(
        "flex flex-wrap items-center justify-between gap-x-6 gap-y-3 rounded-md border-(length:--border-width-default) border-border-input bg-bg-surface p-4 no-js:hidden",
        className,
      )}
    >
      <div className="min-w-0">
        <p className="text-label text-text-primary">{title}</p>
        <p ref={message} tabIndex={-1} className="mt-1 text-body-sm text-text-secondary outline-hidden">
          {state === "on" ? done : text}
        </p>
      </div>
      {state !== "on" && (
        <button
          type="button"
          aria-label={`Avísame: ${title}`}
          aria-disabled={state === "busy"}
          onClick={(event) => {
            // Safari does not focus a clicked button, and the window gives the focus back to it.
            event.currentTarget.focus();
            void turnOn();
          }}
          className={cx(buttonVariants({ variant: "outline", size: "sm" }), "cursor-pointer")}
        >
          Avísame
        </button>
      )}
    </div>
  );
}
