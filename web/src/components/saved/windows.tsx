// The windows of what the account keeps (SPEC 17b): the permission and the two versions. They wait
// for each other: signing in from "Mi perfil" may call for both. lib/account/keeping.ts loads them.
import type { ReactNode } from "react";

import { windowHost } from "@/components/account/host";
import type { Versions } from "@/lib/account/simulation";
import { PermissionDialog, type PermissionDialogProps } from "./PermissionDialog";
import { VersionsDialog } from "./VersionsDialog";

const show = windowHost();
let last: Promise<unknown> = Promise.resolve();

function inTurn<T>(draw: (done: (answer: T) => void) => ReactNode): Promise<T> {
  const shown = last.then(() => show<T>(draw));
  last = shown.catch(() => null);
  return shown;
}

/** Resolves with whether the person said yes and it was recorded. */
export function showPermission(question: Omit<PermissionDialogProps, "onDone" | "no">): Promise<boolean> {
  return inTurn<boolean>((done) => <PermissionDialog {...question} no="Ahora no" onDone={done} />);
}

/** Resolves with the version chosen, or null for "Decidir después". */
export function showVersions(versions: Versions): Promise<"account" | "browser" | null> {
  return inTurn<"account" | "browser" | null>((done) => <VersionsDialog versions={versions} onDone={done} />);
}
