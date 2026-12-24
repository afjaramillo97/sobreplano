// The kit's large project card (352 wide, 200 high image) and, as size="sm", the small card
// of the kit's Message screen (the link card inside a bubble: 48 lavender square, two lines).
// The whole card is one link, with one focus stop. "Desde" always comes with its unit type and
// its date (rule 6). In the listing it may also offer the project's next photos (SPEC 14, step
// 14): arrows on hover beside the link, never inside it, and a swipe on a touch screen.
//
// Astro pages render it without hydrating it; the search island renders it in the browser,
// with the "desde" that passes the filters.
import type * as React from "react";
import { useRef, useState } from "react";
import type { Municipality } from "@/lib/api/client";
import { formatArea, formatChange, formatCount, formatDate, formatMillions } from "@/lib/format";
import {
  MUNICIPALITY_NAMES,
  type ProjectPrice,
  type ProjectStatus,
  unpricedLabel,
} from "@/lib/projects";
import { cn } from "@/lib/utils";
import Icon from "./Icon";
import PriceChangeBadge from "./PriceChangeBadge";
import ProjectImage from "./ProjectImage";

/** The unit type a card shows as its "desde"; a UnitTypeView fits. */
export type CardUnit = {
  name: string;
  bedrooms: number | null;
  bathrooms: number | null;
  areaM2: number;
  areaBasis: "private" | "built";
  priceCop: number | null;
  changePct: number | null;
  /** The day of its price. */
  observedOn: string | null;
};

/** What a card shows of a project; a ProjectView fits. */
export type CardProject = {
  slug: string;
  name: string;
  developer: { name: string };
  municipality: Municipality;
  neighborhood: string | null;
  from?: CardUnit | null;
  /** Without a price the card says why: sold, no longer published, or never priced. */
  status?: ProjectStatus;
  launch?: boolean;
  /** The project's own "desde" (SPEC 16), shown when no unit type has a current price. */
  projectFrom?: ProjectPrice | null;
  /** The last price of a launch that has none now, said with its day (SPEC 17b). */
  lastPrice?: ProjectPrice | null;
  /** The cover's small copy on the developer's site (SPEC 14); our drawing without one. */
  coverImageUrl?: string | null;
};

type Props = Omit<React.ComponentProps<"a">, "href" | "children"> & {
  project: CardProject;
  /** The "desde" to show, when it is not the project's own (a search with unit filters). */
  from?: CardUnit | null;
  /** For the first card on screen: its image is the likely LCP, eager with high priority. */
  priority?: boolean;
  /** The other cards visible on opening load eagerly; the rest wait (the default). */
  loading?: "eager" | "lazy";
  /** Heading level of the project name, so the page outline stays in order. */
  headingLevel?: 2 | 3;
  /** "sm": the small card of the advisor's answers and panel (SPEC 11c). */
  size?: "md" | "sm";
  /** A control over the image's top right corner, such as the search's "Comparar". It is a
      sibling of the link, never inside it: controls do not nest. */
  action?: React.ReactNode;
  /** The heart, at the right of the price (SPEC 17b): a sibling of the link too. Astro pages give
      it as a slot of the same name. */
  follow?: React.ReactNode;
  /** A band at the foot of the card, inside the link: the last change of a followed project. */
  footer?: React.ReactNode;
  /** The listing's photos, cover first (lib/media.ts, cardImages). With more than one, arrows
      and dots; the photos after the cover are fetched on the first hover, focus or swipe. */
  images?: readonly string[] | undefined;
};

function lastPriceLine({ priceCop, observedOn }: ProjectPrice): string {
  return `Último precio: ${formatMillions(priceCop)}, el ${formatDate(observedOn)}`;
}

/** A horizontal move this long, and longer than the vertical one, is a swipe, not a tap. */
const SWIPE_PX = 40;

export default function ProjectCard({
  project,
  from: fromProp,
  priority = false,
  loading = "lazy",
  headingLevel = 2,
  size = "md",
  action,
  follow,
  footer,
  images,
  className,
  ...linkProps
}: Props) {
  const [shown, setShown] = useState(0);
  const [armed, setArmed] = useState(false);
  const touch = useRef<{ x: number; y: number } | null>(null);
  const swiped = useRef(false);
  const from = fromProp === undefined ? (project.from ?? null) : fromProp;
  const Heading = headingLevel === 3 ? "h3" : "h2";
  const place = [MUNICIPALITY_NAMES[project.municipality], project.neighborhood]
    .filter(Boolean)
    .join(", ");
  if (size === "sm") {
    return <SmallCard project={project} from={from} place={place} className={className} {...linkProps} />;
  }
  const photos = images && images.length > 1 ? images : null;
  const arm = () => setArmed(true);
  const step = (by: number) => {
    if (!photos) return;
    arm();
    setShown((index) => (index + by + photos.length) % photos.length);
  };
  const card = (
    <a
      href={`/proyectos/${project.slug}/`}
      className={cn(
        "group relative flex h-full flex-col rounded-md border-(length:--border-width-default) border-border bg-bg-surface transition-colors duration-(--duration-fast) ease-out hover:border-border-input",
        className,
      )}
      {...linkProps}
    >
      <div className="relative">
        {photos ? (
          // The photos are stacked and fade into each other. A swipe changes the photo instead
          // of following the link; vertical moves still scroll the page (touch-action: pan-y).
          <div
            data-card-photos=""
            className="relative aspect-[352/200] w-full touch-pan-y overflow-hidden rounded-t-md"
            onPointerDown={(event) => {
              swiped.current = false;
              if (event.pointerType === "mouse") return;
              arm();
              touch.current = { x: event.clientX, y: event.clientY };
            }}
            onPointerUp={(event) => {
              const start = touch.current;
              touch.current = null;
              if (!start) return;
              const dx = event.clientX - start.x;
              if (Math.abs(dx) >= SWIPE_PX && Math.abs(dx) > Math.abs(event.clientY - start.y)) {
                swiped.current = true;
                step(dx < 0 ? 1 : -1);
              }
            }}
            onPointerCancel={() => {
              touch.current = null;
            }}
            onClickCapture={(event) => {
              if (swiped.current) event.preventDefault();
              swiped.current = false;
            }}
          >
            {photos.map((url, index) => (
              <ProjectImage
                key={url}
                className={cn(
                  "absolute inset-0 size-full transition-opacity duration-(--duration-base) ease-out motion-reduce:transition-none",
                  index === shown ? "opacity-100" : "opacity-0",
                )}
                src={url}
                width={352}
                height={200}
                priority={priority && index === 0}
                loading={index === 0 ? loading : "lazy"}
                deferred={index > 0 && !armed}
              />
            ))}
          </div>
        ) : (
          <ProjectImage
            className="aspect-[352/200] w-full rounded-t-md"
            src={project.coverImageUrl}
            width={352}
            height={200}
            priority={priority}
            loading={loading}
          />
        )}
        {/* In the flow below the image, nudged 12 down and 8 left past the card's edge: the
            layout of the approved SPEC 11a captures (the badge is position: relative). */}
        {from?.changePct != null && (
          <PriceChangeBadge changePct={from.changePct} ribbon className="-bottom-3 -left-2" />
        )}
      </div>
      <div className="flex flex-1 flex-col gap-2 p-6">
        {/* "Desde" over the price: with the heart beside it, a long price keeps its one line. */}
        {from?.priceCop != null ? (
          <div className={cn("flex flex-col", follow && "pr-14")}>
            <p className="flex flex-col">
              <span className="text-body-sm text-text-muted">Desde</span>
              <span className="text-price-lg text-text-price">{formatMillions(from.priceCop)}</span>
            </p>
            <p className="text-body-sm text-text-muted">
              {from.name} · precio del {from.observedOn && formatDate(from.observedOn)}
            </p>
          </div>
        ) : project.projectFrom ? (
          <div className={cn("flex flex-col", follow && "pr-14")}>
            <p className="flex flex-col">
              <span className="text-body-sm text-text-muted">Desde</span>
              <span className="text-price-lg text-text-price">
                {formatMillions(project.projectFrom.priceCop)}
              </span>
            </p>
            <p className="text-body-sm text-text-muted">
              precio del proyecto, del {formatDate(project.projectFrom.observedOn)}; las tipologías
              no publican precio
            </p>
          </div>
        ) : (
          <div className={cn("flex flex-col", follow && "min-h-(--size-control-md) justify-center pr-14")}>
            <p className="text-label text-text-secondary">{unpricedLabel(project.status)}</p>
            {project.lastPrice && (
              <p className="text-body-sm text-text-muted">{lastPriceLine(project.lastPrice)}</p>
            )}
          </div>
        )}
        {project.launch && project.status !== "price-pending" && (
          <p className="self-start rounded-sm bg-action-soft px-2 text-caption font-bold text-action-soft-text">
            Lanzamiento
          </p>
        )}
        <Heading className="text-h3 text-text-primary">{project.name}</Heading>
        <p className="text-body font-medium text-text-muted">
          {project.developer.name} · {place}
        </p>
        {from && (
          <div className="mt-auto pt-4">
            <hr className="mb-4 border-t-(length:--border-width-default) border-border" />
            <ul className="flex flex-wrap items-center gap-x-4 gap-y-3 text-body-sm text-text-secondary">
              {from.bedrooms != null && (
                <li className="inline-flex items-center gap-2">
                  <Icon name="bed-outline" size={20} className="text-action" />
                  {formatCount(from.bedrooms, "alcoba", "alcobas")}
                </li>
              )}
              {from.bathrooms != null && (
                <li className="inline-flex items-center gap-2">
                  <Icon name="bath-outline" size={20} className="text-action" />
                  {formatCount(from.bathrooms, "baño", "baños")}
                </li>
              )}
              <li className="inline-flex items-center gap-2">
                <Icon name="square-meters-outline" size={20} className="text-action" />
                {formatArea(from.areaM2)}
                <span className="sr-only">
                  {from.areaBasis === "private" ? "de área privada" : "de área construida"}
                </span>
              </li>
            </ul>
          </div>
        )}
      </div>
      {footer && (
        <div className="rounded-b-md border-t-(length:--border-width-default) border-border bg-bg-subtle px-6 py-4">
          {footer}
        </div>
      )}
    </a>
  );
  if (!action && !photos && !follow) return card;
  return (
    <div className="group/card relative h-full" onPointerEnter={photos ? arm : undefined}>
      {card}
      {photos && (
        // Over the image, beside the link. Without JavaScript they could not work: hidden.
        <div className="pointer-events-none absolute inset-x-0 top-0 aspect-[352/200] no-js:hidden">
          <PhotoArrow side="left" label={`Foto anterior de ${project.name}`} onFocus={arm} onClick={() => step(-1)} />
          <PhotoArrow side="right" label={`Foto siguiente de ${project.name}`} onFocus={arm} onClick={() => step(1)} />
          <div aria-hidden="true" className="absolute bottom-3 left-1/2 flex -translate-x-1/2 gap-1.5">
            {photos.map((url, index) => (
              <span
                key={url}
                className={cn(
                  "size-1.5 rounded-full bg-bg-surface shadow-sm transition-opacity duration-(--duration-base) motion-reduce:transition-none",
                  index === shown ? "opacity-100" : "opacity-60",
                )}
              />
            ))}
          </div>
        </div>
      )}
      {action && <div className="absolute top-3 right-3">{action}</div>}
      {follow && (
        // Hung from the bottom of the image, whose height follows the card's width.
        <div className="pointer-events-none absolute inset-x-0 top-0 aspect-[352/200]">
          <div className="pointer-events-auto absolute top-full right-6 mt-6">{follow}</div>
        </div>
      )}
    </div>
  );
}

/** One of the card's photo arrows: shown on hover or keyboard focus, never on a touch screen. */
function PhotoArrow({
  side,
  label,
  onClick,
  onFocus,
}: {
  side: "left" | "right";
  label: string;
  onClick: () => void;
  onFocus: () => void;
}) {
  return (
    <button
      type="button"
      aria-label={label}
      onClick={onClick}
      onFocus={onFocus}
      className={cn(
        "pointer-events-auto absolute top-1/2 flex size-8 -translate-y-1/2 items-center justify-center rounded-full border-(length:--border-width-default) border-border bg-bg-surface text-text-primary shadow-sm opacity-0 outline-hidden transition-opacity duration-(--duration-fast) ease-out group-hover/card:opacity-100 focus-visible:opacity-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-solid focus-visible:outline-ring motion-reduce:transition-none pointer-coarse:hidden",
        side === "left" ? "left-3" : "right-3",
      )}
    >
      <Icon name="chevron-left-outline" size={16} className={side === "right" ? "rotate-180" : ""} />
    </button>
  );
}

type SmallCardProps = Omit<React.ComponentProps<"a">, "href" | "children"> & {
  project: CardProject;
  from: CardUnit | null;
  place: string;
};

/** The small card: name, "desde" with its change, and the unit type and day of that price. */
function SmallCard({ project, from, place, className, ...linkProps }: SmallCardProps) {
  return (
    <a
      href={`/proyectos/${project.slug}/`}
      className={cn(
        "flex items-start gap-4 rounded-md border-(length:--border-width-default) border-border bg-bg-surface p-2 pr-4 text-left transition-colors duration-(--duration-fast) ease-out outline-hidden hover:border-border-input focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-solid focus-visible:outline-ring motion-reduce:transition-none",
        className,
      )}
      {...linkProps}
    >
      <span className="flex size-12 shrink-0 items-center justify-center rounded-md bg-bg-selected text-action">
        <Icon name="properties-outline" size={24} />
      </span>
      <span className="flex min-w-0 flex-col gap-0.5 py-1">
        <span className="text-body-sm font-bold text-text-primary">{project.name}</span>
        {from?.priceCop != null ? (
          <>
            <span className="text-body-sm text-text-secondary">
              desde <span className="font-bold text-text-price">{formatMillions(from.priceCop)}</span>
              {from.changePct != null && <> · {formatChange(from.changePct)}</>}
            </span>
            <span className="text-body-sm text-text-muted">
              {from.name} · precio del {from.observedOn && formatDate(from.observedOn)}
            </span>
          </>
        ) : project.projectFrom ? (
          <>
            <span className="text-body-sm text-text-secondary">
              desde{" "}
              <span className="font-bold text-text-price">
                {formatMillions(project.projectFrom.priceCop)}
              </span>
            </span>
            <span className="text-body-sm text-text-muted">
              precio del proyecto · {formatDate(project.projectFrom.observedOn)}
            </span>
          </>
        ) : (
          <>
            <span className="text-body-sm text-text-muted">{unpricedLabel(project.status)}</span>
            {project.lastPrice && (
              <span className="text-body-sm text-text-muted">{lastPriceLine(project.lastPrice)}</span>
            )}
          </>
        )}
        <span className="text-body-sm text-text-muted">{place}</span>
      </span>
    </a>
  );
}
