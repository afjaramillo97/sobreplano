// The question about a permission (SPEC 17b), in the sign-in's window: the notice of legal/, its
// checkboxes, unchecked, and two buttons. The yes stays off until every box is checked.
import { type ReactNode, useEffect, useRef, useState } from "react";

import { NoticeBox } from "@/components/account/NoticeBox";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { NativeCheckbox } from "@/components/ui/native-checkbox";
import { Skeleton } from "@/components/ui/skeleton";
import type { Notice } from "@/lib/account/api";
import { CONNECTION_TEXT } from "@/lib/account/labels";

export type PermissionDialogProps = {
  title: string;
  /** Under the title. */
  text?: string;
  children?: ReactNode;
  /** The name of the notice's box. */
  label: string;
  load: () => Promise<Notice | null>;
  yes: string;
  no: string;
  /** Records the yes; false when it could not. */
  answer: (notice: Notice) => Promise<boolean>;
  /** Records the no, where a no is an answer too; without it the button only closes. */
  refuse?: ((notice: Notice) => Promise<boolean>) | undefined;
  onDone: (granted: boolean) => void;
};

export function PermissionDialog(props: PermissionDialogProps) {
  const { title, text, children, label, load, yes, no, answer, refuse, onDone } = props;
  const [open, setOpen] = useState(true);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [checked, setChecked] = useState<ReadonlySet<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const granted = useRef(false);

  useEffect(() => {
    void load().then((loaded) => (loaded ? setNotice(loaded) : setError(CONNECTION_TEXT)));
    // Once, when it opens.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const say = async (record: (notice: Notice) => Promise<boolean>, isYes: boolean) => {
    if (!notice || busy) return;
    setBusy(true);
    setError(null);
    const saved = await record(notice);
    setBusy(false);
    if (!saved) return setError(CONNECTION_TEXT);
    granted.current = isYes;
    setOpen(false);
  };
  const check = (box: string, on: boolean) => {
    const next = new Set(checked);
    if (on) next.add(box);
    else next.delete(box);
    setChecked(next);
  };

  return (
    <Dialog open={open} onClose={() => onDone(granted.current)} title={title} fullOnPhone>
      {text && <p className="mt-2 text-body text-text-secondary max-sm:text-center">{text}</p>}
      {children}
      {notice ? (
        <>
          <NoticeBox label={label} html={notice.html} className="mt-6 h-[270px] sm:h-50" />
          <div className="mt-5 flex flex-col gap-3">
            {notice.checkboxes.map((box) => (
              <NativeCheckbox key={box} checked={checked.has(box)} onChange={(on) => check(box, on)}>
                {box}
              </NativeCheckbox>
            ))}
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
        <Button
          type="button"
          disabled={!notice || checked.size < notice.checkboxes.length || busy}
          onClick={() => void say(answer, true)}
        >
          {busy ? "Un momento…" : yes}
        </Button>
        <Button
          type="button"
          variant="outline"
          disabled={busy}
          // Without the notice there is nothing to answer: it only closes.
          onClick={() => (refuse && notice ? void say(refuse, false) : setOpen(false))}
        >
          {no}
        </Button>
      </div>
    </Dialog>
  );
}
