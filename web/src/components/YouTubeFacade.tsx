// A developer's YouTube video behind our own button (SPEC 14). Nothing goes to Google before the
// click: no iframe, no YouTube thumbnail. The click mounts youtube-nocookie's player, which the
// project page's CSP allows in frame-src. Imports button-variants, not button.tsx, and joins no
// classes, so the island stays small.
import { useState } from "react";
import Icon from "@/components/Icon";
import { buttonVariants } from "@/components/ui/button-variants";

type Props = {
  /** The 11-character YouTube id, already checked by lib/media.ts. */
  videoId: string;
  projectName: string;
  /** "Ver video (2 de 2)" when the project has several. It may be a render or construction
      progress: nothing tells them apart, so the label does not say (SPEC 14, step 15). */
  index?: number;
  total?: number;
};

export default function YouTubeFacade({ videoId, projectName, index = 1, total = 1 }: Props) {
  const [playing, setPlaying] = useState(false);
  const which = total > 1 ? ` (${index} de ${total})` : "";

  if (!playing) {
    return (
      <button type="button" data-event="video" onClick={() => setPlaying(true)} className={buttonVariants({ variant: "soft" })}>
        <Icon name="video-virtual-outline" />
        Ver video{which}
      </button>
    );
  }
  return (
    <div className="aspect-video w-full self-stretch overflow-hidden rounded-lg bg-bg-selected">
      <iframe
        src={`https://www.youtube-nocookie.com/embed/${videoId}?autoplay=1`}
        title={`Video de ${projectName}${which}`}
        referrerPolicy="strict-origin-when-cross-origin"
        allow="autoplay; encrypted-media; picture-in-picture; fullscreen"
        allowFullScreen
        className="block size-full border-0"
      />
    </div>
  );
}
