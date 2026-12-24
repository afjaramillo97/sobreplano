// Label at the left, value at the right: the rows of a simulation or a profile (SPEC 17b).
import type { Row } from "@/lib/account/simulation";

/** Spans, not a <dl>: the window puts them inside a <label>, which only takes phrasing content. */
export function Rows({ rows }: { rows: readonly Row[] }) {
  return rows.map(([label, value]) => (
    <span key={label} className="flex items-baseline justify-between gap-4 text-body-sm">
      <span className="text-text-secondary">{label}</span>{" "}
      <span className="text-right font-bold text-text-primary tabular-nums">{value}</span>
    </span>
  ));
}
