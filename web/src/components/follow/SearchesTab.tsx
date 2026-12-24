// "Búsquedas" (SPEC 17b), a list of rows after the kit's Notification: the name, the filters, how
// many projects pass today and the newest one it has found.
import { useState } from "react";

import { buttonVariants, Button } from "@/components/ui/button";
import { type AccountClient, fetchCards, type SavedSearch } from "@/lib/account/api";
import { followingFailure, MAX_SEARCHES } from "@/lib/account/following";
import { stateOf } from "@/lib/account/saved-search";
import { formatDate, formatDayMonth, formatMillions } from "@/lib/format";
import { bogotaDay } from "@/lib/legal";
import { activeChips, developerOptions, type SearchItem, serializeSearch } from "@/lib/search";
import { FilterTags } from "./FilterTags";
import { TabFailed, TabHeading, TabLoading } from "./TabParts";
import { useLoaded } from "./useLoaded";

type Data = { searches: SavedSearch[]; cards: ReadonlyMap<string, SearchItem> };

const dayOf = (iso: string) => bogotaDay(new Date(iso));

/** "Nuevo el 16 dic: Entrebosques, desde $ 260,2 millones". */
function newest({ latest_match: match }: SavedSearch, cards: Data["cards"]): string {
  const item = match && cards.get(match.slug);
  if (!match || !item) return "Nada nuevo desde que la guardaste";
  const price = (item.units[0] ?? item.projectFrom)?.priceCop;
  const from = price === undefined ? "" : `, desde ${formatMillions(price)}`;
  return `Nuevo el ${formatDayMonth(dayOf(match.found_at))}: ${item.name}${from}`;
}

export function SearchesTab({ api }: { api: AccountClient }) {
  const [loaded, retry, set] = useLoaded<Data>(async () => {
    const [searches, cards] = await Promise.all([api.searches(), fetchCards()]);
    return searches.ok && cards ? { searches: searches.data, cards } : null;
  });
  const [deleting, setDeleting] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState("");

  if (loaded.state === "loading") return <TabLoading label="Cargando tus búsquedas…" />;
  if (loaded.state === "failed") return <TabFailed onRetry={retry} />;
  const { searches, cards } = loaded.data;
  const developers = new Map(developerOptions([...cards.values()]).map(({ slug, name }) => [slug, name]));

  const remove = async (search: SavedSearch) => {
    setDeleting(search.id);
    setError(null);
    const deleted = await api.deleteSearch(search.id);
    setDeleting(null);
    // A 404 is a search another tab deleted: gone all the same.
    if (!deleted.ok && deleted.failure !== "no-account") return setError(followingFailure(deleted.failure));
    setStatus(`Borramos la búsqueda ${search.name}.`);
    set({ searches: searches.filter(({ id }) => id !== search.id), cards });
  };

  return (
    <div className="flex flex-col gap-6">
      <TabHeading title="Búsquedas guardadas">
        {searches.length === 0
          ? "Todavía no guardas búsquedas. Filtra en Proyectos y toca “Guardar esta búsqueda”."
          : "Te avisamos cuando un proyecto empiece a cumplir una de ellas. Los que ya la cumplían al guardarla no cuentan."}
      </TabHeading>
      <p role="status" className="sr-only">
        {status}
      </p>
      {error && (
        <p role="alert" className="text-body-sm font-bold text-destructive">
          {error}
        </p>
      )}
      {searches.length === 0 ? (
        <a href="/proyectos/" className={buttonVariants({ variant: "outline", className: "self-start" })}>
          Ver proyectos
        </a>
      ) : (
        <>
          <ul className="rounded-md border-(length:--border-width-default) border-border-input bg-bg-surface">
            {searches.map((search) => {
              const state = stateOf(search.filters);
              return (
                <li
                  key={search.id}
                  className="flex flex-col gap-4 border-border p-6 not-first:border-t-(length:--border-width-default) lg:flex-row lg:items-start lg:justify-between lg:gap-8"
                >
                  <div className="flex min-w-0 flex-col gap-3">
                    <h2 className="text-label text-text-primary">{search.name}</h2>
                    <FilterTags labels={activeChips(state, developers).map((chip) => chip.label)} />
                    <p className="text-body-sm text-text-secondary">
                      <span className="font-bold text-text-primary">
                        {search.matching === 1 ? "1 proyecto la cumple hoy" : `${search.matching} proyectos la cumplen hoy`}
                      </span>{" "}
                      · Guardada el {formatDate(dayOf(search.created_at))}
                    </p>
                    <p className="text-body-sm text-text-secondary">{newest(search, cards)}</p>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    <a
                      href={`/proyectos/?${serializeSearch(state)}`}
                      className={buttonVariants({ variant: "outline", size: "sm" })}
                    >
                      Ver proyectos<span className="sr-only"> de {search.name}</span>
                    </a>
                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      disabled={deleting !== null}
                      aria-label={`Borrar la búsqueda ${search.name}`}
                      onClick={() => void remove(search)}
                      className="text-destructive"
                    >
                      Borrar
                    </Button>
                  </div>
                </li>
              );
            })}
          </ul>
          <p className="text-body-sm text-text-secondary">
            Puedes guardar hasta {MAX_SEARCHES}. Para agregar otra, filtra en Proyectos y toca “Guardar esta búsqueda”.
          </p>
        </>
      )}
    </div>
  );
}
