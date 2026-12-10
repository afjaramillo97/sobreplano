// A project's image: the developer's own photo or render, loaded from the developer's server
// (SPEC 14), with our drawing behind it for when there is none or it fails. Never a copy: the
// browser asks the developer for the file, and a failure is never retried nor sent elsewhere.
//
// Classes are joined with cx, not cn: the comparison island has a JavaScript budget (SPEC 11d),
// so the caller gives the frame its width and nothing here competes with it.
import { cx } from "class-variance-authority";
import { useEffect, useRef } from "react";
import placeholder from "@/assets/project-placeholder.svg?url";
import { syncPulse } from "@/lib/media-reveal";

type Props = {
  /** The frame's size: its width, an aspect ratio or height (no layout shift), its radius. */
  className?: string;
  /** The developer's image; without one, our drawing. */
  src?: string | null | undefined;
  /** Its description; our drawing is decorative and always has alt="". */
  alt?: string | undefined;
  srcSet?: string | undefined;
  sizes?: string | undefined;
  /** Intrinsic size, for the browser's layout before the file arrives. */
  width?: number | undefined;
  height?: number | undefined;
  /** cover crops to fill the frame (cards); contain shows it whole (floor plans). */
  fit?: "cover" | "contain";
  /** The page's likely largest image: eager and fetchpriority="high". */
  priority?: boolean;
  /** Without priority: eager for what shows on opening, lazy for the rest (the default). */
  loading?: "eager" | "lazy";
  /**
   * Ships the URL in data-defer-src (and data-defer-srcset) instead of src, so the browser does
   * not fetch it: lib/media-gallery.ts sets it when it is wanted. Without JavaScript the drawing
   * shows.
   */
  deferred?: boolean;
};

export default function ProjectImage({
  className,
  src,
  alt = "",
  srcSet,
  sizes,
  width = 704,
  height = 400,
  fit = "cover",
  priority = false,
  loading = "lazy",
  deferred = false,
}: Props) {
  const frame = useRef<HTMLDivElement>(null);
  // An island's frame mounts after the page's: put its pulse in step with the others.
  useEffect(() => {
    if (src && frame.current) syncPulse(frame.current);
  }, [src]);

  if (!src) {
    return (
      <img
        src={placeholder}
        alt=""
        width="704"
        height="400"
        loading={priority ? "eager" : "lazy"}
        decoding="async"
        fetchPriority={priority ? "high" : "auto"}
        className={cx("block bg-bg-selected object-cover", className)}
      />
    );
  }
  return (
    <div ref={frame} data-media-frame="" aria-busy="true" className={cx("media-frame block", className)}>
      <img src={placeholder} alt="" width="704" height="400" decoding="async" className="media-fallback object-cover" />
      {/* Inside <picture>, React does not add a <link rel="preload"> for the image: the spec
          rules out image preloads (with srcset the browser may fetch twice), and the page keeps
          a single fetchpriority="high". */}
      <picture className="contents">
        <img
          data-media=""
          src={deferred ? undefined : src}
          srcSet={deferred ? undefined : srcSet}
          data-defer-src={deferred ? src : undefined}
          data-defer-srcset={deferred ? srcSet : undefined}
          sizes={srcSet ? sizes : undefined}
          alt={alt}
          width={width}
          height={height}
          loading={priority ? "eager" : loading}
          decoding="async"
          fetchPriority={priority ? "high" : "auto"}
          referrerPolicy="strict-origin-when-cross-origin"
          className={cx("media-photo", fit === "contain" ? "object-contain" : "object-cover")}
        />
      </picture>
    </div>
  );
}
