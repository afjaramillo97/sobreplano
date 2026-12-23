// The kit's input with its label above (SPEC 17a): 48 high, lavender fill, action focus ring.
import { type ComponentProps, useId } from "react";

import { cn } from "@/lib/utils";

type Props = Omit<ComponentProps<"input">, "id"> & {
  label: string;
  /** The id of the message that explains what is wrong with the value, while there is one. */
  errorId?: string | undefined;
};

export function TextInput({ label, errorId, className, ...props }: Props) {
  const id = useId();
  return (
    <div className="flex min-w-0 flex-1 flex-col gap-2">
      <label htmlFor={id} className="text-body-sm font-medium text-text-primary">
        {label}
      </label>
      <input
        id={id}
        aria-invalid={errorId ? true : undefined}
        aria-describedby={errorId}
        className={cn(
          "h-(--size-control-md) w-full rounded-md border-(length:--border-width-strong) border-input bg-muted px-4 text-body text-foreground outline-hidden placeholder:text-text-muted read-only:text-text-secondary focus-visible:border-ring focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-solid focus-visible:outline-ring aria-invalid:border-destructive",
          className,
        )}
        {...props}
      />
    </div>
  );
}
