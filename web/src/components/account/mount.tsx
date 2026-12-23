// Puts the sign-in window on a page that may have no React of its own (SPEC 17a): the header's
// script, the advisor and /cuenta/ all open it through lib/account/open.ts.
import { createRoot, type Root } from "react-dom/client";

import type { SignInOptions } from "@/lib/account/open";
import type { SavedAccount } from "@/lib/account/session";
import { SignInDialog } from "./SignInDialog";

let root: Root | null = null;
let opened = 0;
let current: Promise<SavedAccount | null> | null = null;

/** Shows the window and resolves once it closes; a second call while open waits for the same one. */
export function showSignIn(options: SignInOptions): Promise<SavedAccount | null> {
  if (current) return current;
  if (!root) {
    const container = document.createElement("div");
    document.body.append(container);
    root = createRoot(container);
  }
  opened += 1;
  current = new Promise((resolve) => {
    root?.render(
      <SignInDialog
        key={opened}
        {...options}
        onDone={(account) => {
          current = null;
          root?.render(null);
          resolve(account);
        }}
      />,
    );
  });
  return current;
}
