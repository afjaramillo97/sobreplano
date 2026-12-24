/** Reads what a tab of /cuenta/ shows, once, and again on retry (SPEC 17b). */
import { useCallback, useEffect, useRef, useState } from "react";

/** `read` answers null when it failed. */
export type Loaded<T> = { state: "loading" } | { state: "failed" } | { state: "ready"; data: T };

export function useLoaded<T>(read: () => Promise<T | null>): [Loaded<T>, () => void, (data: T) => void] {
  const [loaded, setLoaded] = useState<Loaded<T>>({ state: "loading" });
  const latest = useRef(read);
  latest.current = read;
  const mounted = useRef(true);
  const load = useCallback(() => {
    setLoaded({ state: "loading" });
    void latest.current().then((data) => {
      if (mounted.current) setLoaded(data === null ? { state: "failed" } : { state: "ready", data });
    });
  }, []);
  useEffect(() => {
    mounted.current = true;
    load();
    return () => {
      mounted.current = false;
    };
  }, [load]);
  const set = useCallback((data: T) => setLoaded({ state: "ready", data }), []);
  return [loaded, load, set];
}
