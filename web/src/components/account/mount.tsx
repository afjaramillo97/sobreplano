// Puts the sign-in window on any page (SPEC 17a): the header's script, the advisor, the hearts and
// /cuenta/ all open it through lib/account/open.ts.
import type { SignInOptions } from "@/lib/account/open";
import type { SavedAccount } from "@/lib/account/session";
import { windowHost } from "./host";
import { SignInDialog } from "./SignInDialog";

const show = windowHost();
let current: Promise<SavedAccount | null> | null = null;

/** Shows the window and resolves once it closes; a second call while open waits for the same one. */
export function showSignIn(options: SignInOptions): Promise<SavedAccount | null> {
  current ??= show<SavedAccount | null>((done) => <SignInDialog {...options} onDone={done} />).finally(() => {
    current = null;
  });
  return current;
}
