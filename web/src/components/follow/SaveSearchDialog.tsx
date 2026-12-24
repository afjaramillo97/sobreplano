// The window of "Guardar esta búsqueda" (SPEC 17b): the proposed name, its filters, and what is not
// saved: the order and the map's zone.
import { type SubmitEvent, useEffect, useId, useRef, useState } from "react";

import { TextInput } from "@/components/account/TextInput";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import type { Result, SavedSearch } from "@/lib/account/api";
import { followingFailure, MAX_SEARCHES } from "@/lib/account/following";
import { NAME_MAX } from "@/lib/account/saved-search";
import { FilterTags } from "./FilterTags";

export type SaveSearchDialogProps = {
  name: string;
  /** The filters as the search shows them. */
  chips: string[];
  save: (name: string) => Promise<Result<SavedSearch>>;
  onDone: (saved: SavedSearch | null) => void;
};

export function SaveSearchDialog({ name: proposed, chips, save, onDone }: SaveSearchDialogProps) {
  const [open, setOpen] = useState(true);
  const [name, setName] = useState(proposed);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const saved = useRef<SavedSearch | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const errorId = useId();

  // autoFocus would run before showModal(), which moves the focus to the close button.
  useEffect(() => input.current?.focus(), []);

  const submit = async (event: SubmitEvent) => {
    event.preventDefault();
    if (busy) return;
    if (name.trim() === "") return setError("Escribe un nombre para la búsqueda.");
    setBusy(true);
    setError(null);
    const result = await save(name.trim());
    setBusy(false);
    if (result.ok) {
      saved.current = result.data;
      return setOpen(false);
    }
    setError(
      result.failure === "full"
        ? `Ya tienes ${MAX_SEARCHES} búsquedas guardadas, el máximo. Borra una en Mi cuenta.`
        : result.failure === "invalid"
          ? "No pudimos guardar la búsqueda con ese nombre. Prueba con otro."
          : followingFailure(result.failure),
    );
  };

  return (
    <Dialog open={open} onClose={() => onDone(saved.current)} title="Guardar esta búsqueda" fullOnPhone>
      <form noValidate onSubmit={(event) => void submit(event)} className="mt-6 flex flex-col gap-5">
        <TextInput
          ref={input}
          label="Nombre"
          autoComplete="off"
          maxLength={NAME_MAX}
          value={name}
          onChange={(event) => setName(event.target.value)}
          errorId={error ? errorId : undefined}
        />
        <FilterTags labels={chips} />
        <p className="text-body-sm text-text-secondary">
          Guardamos los filtros. El orden y la zona del mapa no se guardan.
        </p>
        {error && (
          <p id={errorId} role="alert" className="text-body-sm font-bold text-destructive">
            {error}
          </p>
        )}
        <Button type="submit" disabled={busy} className="w-full">
          {busy ? "Un momento…" : "Guardar búsqueda"}
        </Button>
      </form>
    </Dialog>
  );
}
