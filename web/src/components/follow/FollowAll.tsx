// "Seguir estos 3 proyectos", under an answer of the advisor that names them (SPEC 17b).
import { useEffect, useRef, useState } from "react";

import Icon from "@/components/Icon";
import { Button } from "@/components/ui/button";
import type { FollowedProject } from "@/lib/account/following";
import { useFollows } from "./useFollows";

/** "a Velvet", "estos 3 proyectos". */
function these(projects: readonly FollowedProject[]): string {
  const [only] = projects;
  return projects.length === 1 && only ? `a ${only.name}` : `estos ${projects.length} proyectos`;
}

export function FollowAll({ projects }: { projects: readonly FollowedProject[] }) {
  const followed = useFollows();
  const [busy, setBusy] = useState(false);
  const message = useRef<HTMLParagraphElement>(null);
  const [clicked, setClicked] = useState(false);
  const missing = projects.filter(({ slug }) => !followed.has(slug));
  const all = missing.length === 0;
  // The button goes away with its last project: the focus goes to what happened, which is then read.
  useEffect(() => {
    if (all && clicked && !busy) message.current?.focus();
  }, [all, clicked, busy]);
  if (all) {
    return (
      <p
        ref={message}
        tabIndex={-1}
        className="flex items-center gap-2 text-body-sm font-bold text-text-secondary outline-hidden"
      >
        <Icon name="love-bold" size={20} className="shrink-0 text-follow-on" />
        Sigues {these(projects)}
      </p>
    );
  }
  const follow = async () => {
    if (busy) return; // Not disabled meanwhile: it would lose the focus that the window gives back.
    setBusy(true);
    setClicked(true);
    try {
      const { followProjects } = await import("@/lib/account/following");
      await followProjects(missing);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Button
      type="button"
      size="sm"
      variant="outline"
      aria-disabled={busy}
      onClick={(event) => {
        // Safari does not focus a clicked button, and the window gives the focus back to it.
        event.currentTarget.focus();
        void follow();
      }}
    >
      <Icon name="love-outline" className="text-action" />
      Seguir{" "}
      {missing.length === 1 || missing.length === projects.length ? these(missing) : `los ${missing.length} que faltan`}
    </Button>
  );
}
