// "Tienes dos simulaciones distintas" (SPEC 17b): the account's and this browser's, side by side (one
// over the other on a phone), with their dates. None comes chosen, and closing changes neither.
import { useId, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import type { Version, Versions } from "@/lib/account/simulation";
import { Rows } from "./Rows";

type Choice = "account" | "browser";

export function VersionsDialog({ versions, onDone }: { versions: Versions; onDone: (chosen: Choice | null) => void }) {
  const [open, setOpen] = useState(true);
  const [chosen, setChosen] = useState<Choice | null>(null);
  const answer = useRef<Choice | null>(null);
  const name = useId();
  const card = (choice: Choice) => (
    <VersionCard name={name} version={versions[choice]} checked={chosen === choice} onChoose={() => setChosen(choice)} />
  );
  return (
    <Dialog open={open} onClose={() => onDone(answer.current)} title={versions.title} fullOnPhone wide>
      <p className="mt-2 text-body text-text-secondary max-sm:text-center">
        Elige con cuál te quedas. La otra se reemplaza.
      </p>
      <fieldset className="mt-6 grid gap-4 sm:grid-cols-2">
        <legend className="sr-only">{versions.title}</legend>
        {card("account")}
        {card("browser")}
      </fieldset>
      {versions.equal && <p className="mt-4 text-body-sm text-text-secondary">{versions.equal}</p>}
      <div className="mt-6 flex flex-col gap-3">
        <Button
          type="button"
          disabled={!chosen}
          onClick={() => {
            answer.current = chosen;
            setOpen(false);
          }}
        >
          {versions.choose}
        </Button>
        <Button type="button" variant="outline" onClick={() => setOpen(false)}>
          Decidir después
        </Button>
      </div>
    </Dialog>
  );
}

type CardProps = { name: string; version: Version; checked: boolean; onChoose: () => void };

/** The whole card is the label of its radio, so a tap anywhere chooses it. */
function VersionCard({ name, version, checked, onChoose }: CardProps) {
  const titleId = useId();
  const textId = useId();
  return (
    <label className="flex cursor-pointer flex-col gap-3 rounded-md border-(length:--border-width-strong) border-border-input bg-bg-surface p-4 has-checked:border-action has-checked:bg-bg-subtle has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-solid has-focus-visible:outline-ring">
      <span className="flex items-center gap-3">
        <input
          type="radio"
          name={name}
          checked={checked}
          onChange={onChoose}
          aria-labelledby={titleId}
          aria-describedby={textId}
          className="size-5 shrink-0 cursor-pointer appearance-none rounded-full border-(length:--border-width-strong) border-primary bg-bg-surface outline-hidden checked:border-[6px]"
        />
        <span id={titleId} className="text-label text-text-primary">
          {version.title}
        </span>
      </span>
      <span id={textId} className="flex flex-col gap-3">
        {(version.day || version.newest) && (
          <span className="flex min-h-6 flex-wrap items-center gap-2 text-body-sm text-text-secondary">
            {version.day}
            {version.newest && (
              <span className="rounded-sm bg-action-soft px-2 py-1 text-caption font-bold text-action-soft-text">
                Más reciente
              </span>
            )}
          </span>
        )}
        <Rows rows={version.rows} />
      </span>
    </label>
  );
}
