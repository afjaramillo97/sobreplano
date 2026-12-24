// The filters of a saved search, as the search page's chips but only to read.
export function FilterTags({ labels }: { labels: readonly string[] }) {
  return (
    <ul aria-label="Filtros" className="flex flex-wrap gap-2">
      {labels.map((label) => (
        <li
          key={label}
          className="flex min-h-8 items-center rounded-full bg-action-soft px-3 text-body-sm font-bold text-action-soft-text"
        >
          {label}
        </li>
      ))}
    </ul>
  );
}
