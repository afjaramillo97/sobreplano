/** The projects the account follows, as the islands of a page read them (SPEC 17b). */
import { useSyncExternalStore } from "react";

import { NOTHING_FOLLOWED } from "@/lib/account/follow-store";
import { follows } from "@/lib/account/follows";

export const useFollows = (): ReadonlySet<string> =>
  useSyncExternalStore(follows.subscribe, follows.snapshot, () => NOTHING_FOLLOWED);
