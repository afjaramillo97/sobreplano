// The windows of following (SPEC 17b): the question about the emails, the name of a search and the
// message of what failed. lib/account/following.ts loads them the first time one is needed.
import { windowHost } from "@/components/account/host";
import type { SavedSearch } from "@/lib/account/api";
import { AlertDialog, type AlertDialogProps } from "./AlertDialog";
import { Message } from "./Message";
import { SaveSearchDialog, type SaveSearchDialogProps } from "./SaveSearchDialog";

const show = windowHost();
const showNote = windowHost();

/** Resolves with whether the person said yes to the emails. */
export function showAlertQuestion(question: Omit<AlertDialogProps, "onDone">): Promise<boolean> {
  return show<boolean>((done) => <AlertDialog {...question} onDone={done} />);
}

/** Resolves with the search once saved, or null when the window was closed before. */
export function showSaveSearch(search: Omit<SaveSearchDialogProps, "onDone">): Promise<SavedSearch | null> {
  return show<SavedSearch | null>((done) => <SaveSearchDialog {...search} onDone={done} />);
}

/** Says something at the foot of the page until it is closed or another one comes. */
export function showMessage(text: string): void {
  void showNote<undefined>((done) => <Message text={text} onClose={() => done(undefined)} />);
}
