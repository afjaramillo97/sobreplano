/** Opens the sign-in window from anywhere (SPEC 17a); its code is downloaded only then. */
import { countPrompt, type PromptReason } from "../events";
import type { SavedAccount } from "./session";

export type SignInOptions = {
  reason: PromptReason;
  /** Only confirm who is already signed in, with a new code to this email. */
  confirmEmail?: string;
};

/** Resolves with the account once signed in, or null when the window was closed before. */
export async function openSignIn(options: SignInOptions): Promise<SavedAccount | null> {
  // The advisor counts its invitation when it shows; "Ingresar" is on every page, so only a click.
  if (options.reason === "header" && !options.confirmEmail) countPrompt("header");
  const { showSignIn } = await import("@/components/account/mount");
  return showSignIn(options);
}
