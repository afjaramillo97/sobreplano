// "Siguiendo" (SPEC 17b), after the kit's Favorited Properties: a bar with a filter and an order
// over the cards, each with its last change at the foot. A heart turned off here leaves its card
// until the page is opened again, so a slip is undone with another click.
import { useState } from "react";

import ProjectCard from "@/components/ProjectCard";
import { buttonVariants } from "@/components/ui/button";
import { Select } from "@/components/ui/select";
import { cardProject } from "@/lib/advisor/view";
import { type AccountClient, fetchCards } from "@/lib/account/api";
import {
  arrangeFollowed,
  changeText,
  countFollowed,
  type Followed,
  type FollowedFilter,
  type FollowedOrder,
} from "@/lib/account/changes";
import { cn } from "@/lib/utils";
import FollowButton from "./FollowButton";
import { TabFailed, TabHeading, TabLoading } from "./TabParts";
import { useFollows } from "./useFollows";
import { useLoaded } from "./useLoaded";

// 16 px on a phone: Safari zooms the page into a smaller field.
const BAR_SELECT = "field-sizing-content h-(--size-control-sm) truncate border-(length:--border-width-default) bg-bg-surface pr-10 pl-3 sm:text-body-sm";

export function FollowingTab({ api }: { api: AccountClient }) {
  const [loaded, retry] = useLoaded<Followed[]>(async () => {
    const [follows, cards] = await Promise.all([api.follows(), fetchCards()]);
    if (!follows.ok || !cards) return null;
    return follows.data.flatMap((follow) => {
      const item = cards.get(follow.slug);
      return item ? [{ follow, item }] : [];
    });
  });
  const followed = useFollows();
  const [filter, setFilter] = useState<FollowedFilter>("todos");
  const [order, setOrder] = useState<FollowedOrder>("cambio");

  if (loaded.state === "loading") return <TabLoading label="Cargando lo que sigues…" />;
  if (loaded.state === "failed") return <TabFailed onRetry={retry} />;
  const list = loaded.data;
  if (list.length === 0) {
    return (
      <div className="flex flex-col items-start gap-6">
        <TabHeading title="Siguiendo">
          Todavía no sigues proyectos. Toca el corazón de los que te interesan y aquí verás sus cambios.
        </TabHeading>
        <a href="/proyectos/" className={buttonVariants({ variant: "outline" })}>
          Ver proyectos
        </a>
      </div>
    );
  }
  const counts = countFollowed(list);
  // The hearts know the count from the first click; the list, only what it was opened with.
  const now = list.filter(({ item }) => followed.has(item.slug)).length;
  const shown = arrangeFollowed(list, filter, order);
  return (
    <div className="flex flex-col gap-6">
      <TabHeading title="Siguiendo">
        {now === 1 ? "Sigues 1 proyecto." : `Sigues ${now} proyectos.`} Aquí ves su último cambio.
      </TabHeading>
      {/* The kit's bar: one line, the filter at the left and the order at the right. */}
      <div className="flex items-center justify-between gap-2 rounded-md border-(length:--border-width-default) border-border-input bg-bg-surface p-2 *:first:min-w-0 *:last:shrink-0">
        <Select
          aria-label="Mostrar"
          value={filter}
          onChange={(event) => setFilter(event.target.value as FollowedFilter)}
          className={cn(BAR_SELECT, "border-transparent font-bold")}
        >
          <option value="todos">Todos ({counts.todos})</option>
          <option value="cambios">Con cambios ({counts.cambios})</option>
          <option value="fuera">Vendidos o retirados ({counts.fuera})</option>
        </Select>
        <Select
          aria-label="Ordenar"
          value={order}
          onChange={(event) => setOrder(event.target.value as FollowedOrder)}
          className={BAR_SELECT}
        >
          <option value="cambio">Último cambio</option>
          <option value="precio">Menor precio</option>
          <option value="nombre">Nombre</option>
        </Select>
      </div>
      {shown.length === 0 ? (
        <p role="status" className="text-body text-text-secondary">
          Ninguno de los proyectos que sigues está en esta lista.
        </p>
      ) : (
        <ul className="grid gap-6 lg:grid-cols-2">
          {shown.map((one) => {
            const { title, detail } = changeText(one);
            const card = cardProject(one.item);
            // The last change goes at the foot, so the ribbon with the whole rise stays out.
            const from = card.from ? { ...card.from, changePct: null } : null;
            return (
              <li key={one.item.slug}>
                <ProjectCard
                  project={{ ...card, coverImageUrl: one.item.coverImageUrl }}
                  from={from}
                  follow={<FollowButton slug={one.item.slug} name={one.item.name} />}
                  footer={
                    <>
                      <p className="text-body-sm font-bold text-text-primary">{title}</p>
                      {detail && <p className="mt-0.5 text-body-sm text-text-secondary">{detail}</p>}
                    </>
                  }
                />
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
