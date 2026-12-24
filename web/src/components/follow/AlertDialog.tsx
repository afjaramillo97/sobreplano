// The question about the emails (SPEC 17b), in the sign-in's window: the notice of legal/, its one
// checkbox, "Sí, avísame" and "Solo guardarlo", which is an answer too and is recorded as one.
import { useEffect, useRef, useState } from "react";

import { NoticeBox } from "@/components/account/NoticeBox";
import Icon from "@/components/Icon";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { NativeCheckbox } from "@/components/ui/native-checkbox";
import { Skeleton } from "@/components/ui/skeleton";
import { type AlertNotice, type Alerts, fetchAlertNotice, type Result } from "@/lib/account/api";
import type { AlertQuestion } from "@/lib/account/following";
import { CONNECTION_TEXT } from "@/lib/account/labels";

export type AlertDialogProps = AlertQuestion & {
  answer: (granted: boolean, notice: AlertNotice) => Promise<Result<Alerts>>;
  onDone: (granted: boolean) => void;
};

export function AlertDialog({ title, done, decline, answer, onDone }: AlertDialogProps) {
  const [open, setOpen] = useState(true);
  const [notice, setNotice] = useState<AlertNotice | null>(null);
  const [checked, setChecked] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const granted = useRef(false);

  useEffect(() => {
    void fetchAlertNotice().then((loaded) => (loaded ? setNotice(loaded) : setError(CONNECTION_TEXT)));
  }, []);

  const say = async (yes: boolean) => {
    if (!notice || busy) return;
    setBusy(true);
    setError(null);
    const saved = await answer(yes, notice);
    setBusy(false);
    if (!saved.ok) return setError(CONNECTION_TEXT);
    granted.current = yes;
    setOpen(false);
  };

  return (
    <Dialog open={open} onClose={() => onDone(granted.current)} title={title} fullOnPhone>
      {done && (
        <p className="mt-3 flex items-center justify-center gap-2 text-body-sm font-bold text-text-secondary sm:hidden">
          <Icon name="love-bold" size={20} className="shrink-0 text-follow-on" />
          {done}
        </p>
      )}
      {notice ? (
        <>
          <NoticeBox label="Aviso de los correos" html={notice.html} className="mt-6 h-[270px] sm:h-50" />
          <div className="mt-5">
            <NativeCheckbox checked={checked} onChange={setChecked}>
              {notice.checkboxes[0]}
            </NativeCheckbox>
          </div>
        </>
      ) : (
        !error && <Skeleton className="mt-6 h-[270px] w-full sm:h-50" />
      )}
      {error && (
        <p role="alert" className="mt-4 text-body-sm font-bold text-destructive">
          {error}
        </p>
      )}
      <div className="mt-6 flex flex-col gap-3">
        <Button type="button" disabled={!notice || !checked || busy} onClick={() => void say(true)}>
          {busy ? "Un momento…" : "Sí, avísame"}
        </Button>
        <Button
          type="button"
          variant="outline"
          disabled={busy}
          // Without the notice there is nothing to answer: it only closes.
          onClick={() => (decline && notice ? void say(false) : setOpen(false))}
        >
          {decline ?? "Ahora no"}
        </Button>
      </div>
    </Dialog>
  );
}
