/**
 * What the account keeps of the simulation or the profile, for an island that edits it here (SPEC
 * 17b). It reads when someone is signed in and saves only when asked; lib/account/keeping.ts, with
 * the windows and the API's client, loads then and not before.
 */
import { useEffect, useRef, useState } from "react";

import { ACCOUNT_DATA_ENABLED } from "@/lib/account/config";
import { type Kept, type KeptStatus, statusOf } from "@/lib/account/kept";
import type { Here, Settled, Thing } from "@/lib/account/keeping";
import { onAccountChange, savedAccount } from "@/lib/account/session";

type Keeping = typeof import("@/lib/account/keeping");

export type KeptState = {
  status: KeptStatus;
  savedAt: string | null;
  /** Whether the account has not answered yet: until then nobody knows what to say. */
  loading: boolean;
  busy: boolean;
  /** "Guardar en mi cuenta" and "Actualizar en mi cuenta". */
  save: () => Promise<void>;
  /** Opens the window of the two versions if they differ and nobody has chosen. */
  ask: () => Promise<void>;
};

type Options<T> = {
  thing: (keeping: Keeping) => Thing<T>;
  same: (a: T, b: T) => boolean;
  /** What is on screen; null when the browser has nothing worth keeping. */
  value: T | null;
  changedAt: () => string | null;
  /**
   * Shows the account's version. `chosen`: the person picked it, so this browser's copy is replaced.
   * Otherwise the browser had none, and it is only shown: on a shared computer nothing must stay
   * behind. Null: whoever was signed in left; back to what the browser has.
   */
  take: (value: T | null, chosen: boolean) => void;
  /** Whether the window of the two versions may open by itself. */
  asks: boolean;
};

export function useKept<T>(options: Options<T>): KeptState {
  const [settled, setSettled] = useState<{ kept: Kept<T> | null; seen: boolean }>({ kept: null, seen: false });
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const latest = useRef(options);
  latest.current = options;
  const saving = useRef(false);
  // Only shown here, from the account.
  const borrowed = useRef<T | null>(null);
  // Bumped by every reading and every change of account: an older answer is of no use.
  const turn = useRef(0);

  const run = async (mode: "look" | "ask" | "save") => {
    const mine = (turn.current += 1);
    const here = (): Here<T> => ({ value: latest.current.value, changedAt: latest.current.changedAt() });
    let result: Settled<T> | null = null;
    try {
      const keeping = await import("@/lib/account/keeping");
      result = await keeping.settle(latest.current.thing(keeping), here, mode);
    } catch {
      // Its code did not load: the page stays as it was.
    }
    if (mine !== turn.current) return;
    setLoading(false);
    if (!result) return;
    setSettled({ kept: result.kept, seen: result.seen });
    if (!result.take) return;
    borrowed.current = result.take.chosen ? null : result.take.value;
    latest.current.take(result.take.value, result.take.chosen);
  };

  useEffect(() => {
    if (!ACCOUNT_DATA_ENABLED) return;
    let account: string | null = null;
    const look = () => {
      setLoading(true);
      void run(latest.current.asks ? "ask" : "look");
    };
    const match = () => {
      const now = savedAccount()?.id ?? null;
      if (now === account) return;
      account = now;
      // Signing in from "Guardar en mi cuenta": what it does next already reads the account.
      if (saving.current) return;
      turn.current += 1;
      setLoading(false);
      setSettled({ kept: null, seen: false });
      const { value, same, take } = latest.current;
      if (borrowed.current !== null && value !== null && same(value, borrowed.current)) take(null, false);
      borrowed.current = null;
      if (now) look();
    };
    // Back from the history cache: "Guardado" may have deleted it meanwhile.
    const onShow = (event: PageTransitionEvent) => {
      if (event.persisted && savedAccount()) look();
    };
    match();
    const stop = onAccountChange(match);
    window.addEventListener("pageshow", onShow);
    return () => {
      stop();
      window.removeEventListener("pageshow", onShow);
      turn.current += 1;
    };
    // Once, on mount: everything it uses comes from refs.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const save = async () => {
    if (saving.current) return;
    saving.current = true;
    setBusy(true);
    await run("save");
    saving.current = false;
    setBusy(false);
  };

  return {
    status: statusOf(options.value, settled.kept, settled.seen, options.same),
    savedAt: settled.kept?.savedAt ?? null,
    loading,
    busy,
    save,
    ask: () => run("ask"),
  };
}
