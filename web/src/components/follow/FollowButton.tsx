// The kit's heart (Favorited Properties, SPEC 17b): a 48 px white circle, purple outline when the
// project is not followed and filled red when it is. Its name does not change; aria-pressed says
// the state, so nothing depends on the color. Always beside a card's link, never inside it.
import { cx } from "class-variance-authority";
import { useState } from "react";

import Icon from "@/components/Icon";
import { useFollows } from "./useFollows";

type Props = { slug: string; name: string; className?: string };

export default function FollowButton({ slug, name, className }: Props) {
  const followed = useFollows().has(slug);
  const [busy, setBusy] = useState(false);
  const toggle = async () => {
    if (busy) return;
    setBusy(true);
    try {
      const { followProjects, unfollowProject } = await import("@/lib/account/following");
      await (followed ? unfollowProject({ slug, name }) : followProjects([{ slug, name }]));
    } finally {
      setBusy(false);
    }
  };
  return (
    <button
      type="button"
      aria-pressed={followed}
      aria-label={`Seguir ${name}`}
      title={followed ? "Dejar de seguir" : "Seguir"}
      onClick={(event) => {
        // Safari does not focus a clicked button, and the window gives the focus back to it.
        event.currentTarget.focus();
        void toggle();
      }}
      className={cx(
        "flex size-(--size-control-md) shrink-0 cursor-pointer items-center justify-center rounded-full border-(length:--border-width-default) border-border-input bg-bg-surface outline-hidden transition-colors duration-(--duration-fast) hover:border-action focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-solid focus-visible:outline-ring motion-reduce:transition-none no-js:hidden",
        followed ? "text-follow-on" : "text-action",
        className,
      )}
    >
      <Icon name={followed ? "love-bold" : "love-outline"} size={24} />
    </button>
  );
}
