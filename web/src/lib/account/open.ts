/** Opens the sign-in window from anywhere (SPEC 17a); its code is downloaded only then. */
import { countPrompt, type PromptReason } from "../events";
import type { SavedAccount } from "./session";

export type SignInOptions = {
  reason: PromptReason;
  /** The line that says why the window opened, when it names something: a project, a topic. */
  line?: string;
  /** Only confirm who is already signed in, with a new code to this email. */
  confirmEmail?: string;
};

/** Resolves with the account once signed in, or null when the window was closed before. */
export async function openSignIn(options: SignInOptions): Promise<SavedAccount | null> {
  // The advisor counts its invitation when it shows; "Ingresar" and the hearts are on every page,
  // so only a click.
  const shown = options.reason === "advisor_quota" || options.reason === "advisor_budget";
  if (!shown && !options.confirmEmail) countPrompt(options.reason);
  const { showSignIn } = await import("@/components/account/mount");
  return showSignIn(options);
}
