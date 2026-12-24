// A notice of legal/ in a box that scrolls, as the windows and /cuenta/ show it (SPEC 17a, 17b).
import { cn } from "@/lib/utils";

export function NoticeBox({ label, html, className }: { label: string; html: string; className?: string }) {
  return (
    <div
      role="region"
      aria-label={label}
      // Focusable, so the keyboard can scroll it.
      tabIndex={0}
      className={cn(
        "flex flex-col gap-2.5 overflow-y-auto rounded-md border-(length:--border-width-default) border-border-input px-4 py-3.5 text-body-sm text-text-secondary outline-hidden focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-solid focus-visible:outline-ring [&_a]:font-bold [&_a]:text-action-soft-text [&_a]:underline [&_strong]:text-text-primary",
        className,
      )}
      // Our own file from legal/, rendered at build time.
      dangerouslySetInnerHTML={{ __html: html }}
    />
  );
}
