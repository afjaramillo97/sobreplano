// "Guardar esta búsqueda" (SPEC 17b), only with filters: a search without any is the whole catalog.
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import type { FilterChip, SearchState } from "@/lib/search";

type Props = { state: SearchState; chips: readonly FilterChip[]; developers: ReadonlyMap<string, string> };

export default function SaveSearchButton({ state, chips, developers }: Props) {
  const [busy, setBusy] = useState(false);
  // The filters last saved here: changing one offers to save again.
  const [saved, setSaved] = useState<string | null>(null);
  const message = useRef<HTMLParagraphElement>(null);
  // The button goes away: the focus goes to what happened, which is then read.
  useEffect(() => {
    if (saved !== null) message.current?.focus();
  }, [saved]);
  // Only the filters: the order and the map are not part of a saved search.
  const key = JSON.stringify({ ...state, sort: null, map: null, searchOnMove: null, view: null });
  const save = async () => {
    if (busy) return; // Not disabled meanwhile: it would lose the focus that the window gives back.
    setBusy(true);
    try {
      const [{ saveSearch }, { filtersOf, searchName }] = await Promise.all([
        import("@/lib/account/following"),
        import("@/lib/account/saved-search"),
      ]);
      const search = { name: searchName(state, developers), filters: filtersOf(state), chips: chips.map((chip) => chip.label) };
      if (await saveSearch(search)) setSaved(key);
    } finally {
      setBusy(false);
    }
  };
  if (saved === key) {
    return (
      <p
        ref={message}
        tabIndex={-1}
        className="flex min-h-(--size-control-sm) shrink-0 flex-wrap items-center gap-x-2 text-body-sm text-text-secondary outline-hidden"
      >
        Guardamos tu búsqueda.
        <a
          href="/cuenta/#busquedas"
          className="font-bold text-action-soft-text underline underline-offset-4 hover:text-action"
        >
          Ver mis búsquedas
        </a>
      </p>
    );
  }
  return (
    <Button
      type="button"
      size="sm"
      variant="outline"
      aria-disabled={busy}
      onClick={(event) => {
        // Safari does not focus a clicked button, and the window gives the focus back to it.
        event.currentTarget.focus();
        void save();
      }}
      // Kit's 48 px and the whole width on a phone, where it stands alone under the chips.
      className="max-sm:h-(--size-control-md) max-sm:w-full"
    >
      Guardar esta búsqueda
    </Button>
  );
}
