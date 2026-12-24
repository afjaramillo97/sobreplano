// The question about the emails (SPEC 17b): "Sí, avísame" and "Solo guardarlo", which is an answer
// too and is recorded as one.
import Icon from "@/components/Icon";
import { PermissionDialog } from "@/components/saved/PermissionDialog";
import { type Alerts, fetchAlertNotice, type Notice, type Result } from "@/lib/account/api";
import type { AlertQuestion } from "@/lib/account/following";

export type AlertDialogProps = AlertQuestion & {
  answer: (granted: boolean, notice: Notice) => Promise<Result<Alerts>>;
  onDone: (granted: boolean) => void;
};

export function AlertDialog({ title, done, decline, answer, onDone }: AlertDialogProps) {
  const say = (granted: boolean) => async (notice: Notice) => (await answer(granted, notice)).ok;
  return (
    <PermissionDialog
      title={title}
      label="Aviso de los correos"
      load={fetchAlertNotice}
      yes="Sí, avísame"
      no={decline ?? "Ahora no"}
      answer={say(true)}
      refuse={decline ? say(false) : undefined}
      onDone={onDone}
    >
      {done && (
        <p className="mt-3 flex items-center justify-center gap-2 text-body-sm font-bold text-text-secondary sm:hidden">
          <Icon name="love-bold" size={20} className="shrink-0 text-follow-on" />
          {done}
        </p>
      )}
    </PermissionDialog>
  );
}
