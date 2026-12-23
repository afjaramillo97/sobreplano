// A native checkbox with its label, drawn like ui/checkbox: Radix adds a hidden input with a
// style attribute, which the CSP blocks. The permissions of legal/ use it (SPEC 15b, 17a).
export function NativeCheckbox({
  checked,
  onChange,
  children,
}: {
  checked: boolean;
  onChange: (checked: boolean) => void;
  children: string;
}) {
  return (
    <label className="flex cursor-pointer items-start gap-3 text-body-sm text-text-primary">
      {/* Native, drawn like ui/checkbox, in the action color even unchecked (DESIGN.md, rule 11). */}
      <span className="relative mt-0.5 flex size-5 shrink-0">
        <input
          type="checkbox"
          checked={checked}
          onChange={(event) => onChange(event.target.checked)}
          className="peer size-5 cursor-pointer appearance-none rounded-sm border-(length:--border-width-strong) border-primary bg-background outline-hidden checked:bg-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-solid focus-visible:outline-ring"
        />
        <span
          aria-hidden="true"
          className="pointer-events-none absolute top-1 left-[7px] hidden h-2.5 w-1.5 rotate-45 border-r-2 border-b-2 border-primary-foreground peer-checked:block"
        />
      </span>
      <span>{children}</span>
    </label>
  );
}
