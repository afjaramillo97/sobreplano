// What the tabs of /cuenta/ share (SPEC 17b): their heading, and the waiting and failed states.
import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { CONNECTION_TEXT } from "@/lib/account/labels";

export function TabHeading({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div>
      <h1 className="text-h3 text-text-primary">{title}</h1>
      <p className="mt-1 text-body text-text-secondary">{children}</p>
    </div>
  );
}

export function TabLoading({ label }: { label: string }) {
  return (
    <div role="status" className="flex flex-col gap-5">
      <span className="sr-only">{label}</span>
      <Skeleton className="h-8 w-48" />
      <Skeleton className="h-(--size-control-md) w-full" />
      <Skeleton className="h-60 w-full" />
    </div>
  );
}

export function TabFailed({ onRetry }: { onRetry: () => void }) {
  return (
    <div className="flex flex-col items-start gap-4">
      <p role="alert" className="text-body text-text-secondary">
        {CONNECTION_TEXT}
      </p>
      <Button type="button" onClick={onRetry}>
        Reintentar
      </Button>
    </div>
  );
}
