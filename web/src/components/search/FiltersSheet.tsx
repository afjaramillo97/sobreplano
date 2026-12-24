// The kit's "Más filtros" panel (Search Result - Filter, Map v2): every filter, applied at once,
// with a live count and the "Limpiar" and "Ver N proyectos" actions. SearchPage loads it on first
// use, starting when the pointer or focus reaches the button.
import { Button } from "@/components/ui/button";
import { Sheet } from "@/components/ui/sheet";
import type { Municipality } from "@/lib/api/client";
import { formatCount } from "@/lib/format";
import { clearFilters, type PriceHistogram, type SearchState } from "@/lib/search";
import FiltersSheetBody from "./FiltersSheetBody";
import type { HistoryWrite } from "./useSearchState";

type Props = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  state: SearchState;
  update: (change: (state: SearchState) => SearchState, write?: HistoryWrite) => void;
  count: number;
  histogram: PriceHistogram | null;
  areaRange: { min: number; max: number } | null;
  municipalities: Municipality[];
  developers: { slug: string; name: string }[];
};

export default function FiltersSheet({
  open,
  onOpenChange,
  state,
  update,
  count,
  histogram,
  areaRange,
  municipalities,
  developers,
}: Props) {
  const countText = formatCount(count, "proyecto", "proyectos");
  return (
    <Sheet
      open={open}
      onOpenChange={onOpenChange}
      title="Más filtros"
      footer={
        <>
          <Button type="button" variant="outline" onClick={() => update(clearFilters)}>
            Limpiar
          </Button>
          <Button type="button" onClick={() => onOpenChange(false)}>
            Ver {countText}
          </Button>
        </>
      }
    >
      {/* The page behind is inert while the sheet is open, so its live count is not heard. */}
      <p role="status" className="sr-only">
        {countText}
      </p>
      <FiltersSheetBody
        state={state}
        update={update}
        histogram={histogram}
        areaRange={areaRange}
        municipalities={municipalities}
        developers={developers}
      />
    </Sheet>
  );
}
