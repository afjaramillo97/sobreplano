// "Avisos" (SPEC 17b), after the kit's Settings - Notifications: one switch over everything, what
// to tell in groups with checkboxes, and how often. The switch is the permission itself: turning it
// on shows the notice of legal/, turning it off withdraws it, and what is followed stays.
import { type ReactNode, type SubmitEvent, useId, useState } from "react";

import { NoticeBox } from "@/components/account/NoticeBox";
import { Button } from "@/components/ui/button";
import { NativeCheckbox } from "@/components/ui/native-checkbox";
import { Switch } from "@/components/ui/switch";
import {
  type AccountClient,
  type AlertChoices,
  type AlertNotice,
  type Alerts,
  fetchAlertNotice,
} from "@/lib/account/api";
import { followingFailure } from "@/lib/account/following";
import { CONNECTION_TEXT } from "@/lib/account/labels";
import { TabFailed, TabLoading } from "./TabParts";
import { useLoaded } from "./useLoaded";

const PAUSED: Record<NonNullable<Alerts["paused_reason"]>, string> = {
  bounce: "Los pausamos porque tu correo rechazó el último mensaje. Si ya puede recibirlos, reactívalos.",
  complaint: "Los pausamos porque marcaste uno de nuestros correos como no deseado. Si fue un error, reactívalos.",
};

const GROUPS: readonly {
  legend: string;
  options: readonly { key: "projects" | "searches" | "subsidy" | "wage"; label: string; text: string }[];
}[] = [
  {
    legend: "Lo que sigues",
    options: [
      {
        key: "projects",
        label: "Cambios en mis proyectos",
        text: "Precio, tipologías vendidas o nuevas, y si se vende o vuelve al catálogo.",
      },
      {
        key: "searches",
        label: "Proyectos nuevos en mis búsquedas",
        text: "Cuando uno empieza a cumplir una búsqueda guardada.",
      },
    ],
  },
  {
    legend: "Noticias",
    options: [
      { key: "subsidy", label: "Subsidios de vivienda", text: "Cuando abre o cambia un programa." },
      {
        key: "wage",
        label: "Salario mínimo del año",
        text: "Cómo cambian el tope VIS y el subsidio de las cajas.",
      },
    ],
  },
];

const FREQUENCIES: readonly { value: AlertChoices["frequency"]; label: string; text: string }[] = [
  { value: "weekly", label: "Semanal", text: "Un resumen los lunes o, si es festivo, el siguiente día hábil." },
  { value: "daily", label: "Diario", text: "Máximo un correo al día, de lunes a sábado." },
];

export function AlertsTab({ api, email }: { api: AccountClient; email: string }) {
  const [loaded, retry] = useLoaded(async () => {
    const [alerts, notice] = await Promise.all([api.alerts(), fetchAlertNotice()]);
    return alerts.ok && notice ? { alerts: alerts.data, notice } : null;
  });
  if (loaded.state === "ready") return <AlertsForm api={api} email={email} {...loaded.data} />;
  return (
    <div className="p-6">
      {loaded.state === "loading" ? <TabLoading label="Cargando tus avisos…" /> : <TabFailed onRetry={retry} />}
    </div>
  );
}

function AlertsForm({
  api,
  email,
  alerts: initial,
  notice,
}: {
  api: AccountClient;
  email: string;
  alerts: Alerts;
  notice: AlertNotice;
}) {
  const [alerts, setAlerts] = useState(initial);
  const [choices, setChoices] = useState<AlertChoices>(initial);
  // Turning them on waits for the notice's checkbox; nothing is sent before.
  const [asking, setAsking] = useState(false);
  const [checked, setChecked] = useState(false);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState<string | null>(null);
  const titleId = useId();
  const frequencyId = useId();
  const on = alerts.permission === "granted";
  const enabled = on && !busy;

  const put = async (what: Parameters<AccountClient["saveAlerts"]>[1], done: string, next = choices) => {
    setBusy(true);
    setError(null);
    setStatus("");
    const saved = await api.saveAlerts(next, what);
    setBusy(false);
    if (!saved.ok) return setError(saved.failure === "invalid" ? CONNECTION_TEXT : followingFailure(saved.failure));
    setAlerts(saved.data);
    setChoices(saved.data);
    setAsking(false);
    setChecked(false);
    setStatus(done);
  };
  const toggle = (next: boolean) => {
    setStatus("");
    if (next) return setAsking(true);
    if (!on) return setAsking(false);
    void put({ answer: { granted: false, notice } }, "Apagamos tus avisos. Lo que sigues se conserva.");
  };
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    if (enabled) void put({}, "Guardamos tus avisos.");
  };

  return (
    <form onSubmit={submit}>
      <div className="flex flex-col gap-6 p-6">
        <h1 className="text-body-lg font-bold text-text-primary">Avisos</h1>
        <div className="flex items-center justify-between gap-6">
          <div className="min-w-0">
            <h2 id={titleId} className="text-label text-text-primary">
              Avisos por correo
            </h2>
            <p className="mt-1 text-body break-words text-text-secondary">
              {on
                ? `Llegan a ${email}.`
                : asking
                  ? "Falta tu permiso para encenderlos."
                  : "Apagados. Lo que sigues se conserva."}
            </p>
          </div>
          <Switch checked={on || asking} onCheckedChange={toggle} disabled={busy} aria-labelledby={titleId} />
        </div>

        {asking && !on && (
          <div className="flex flex-col gap-4 rounded-md bg-bg-subtle p-4">
            <NoticeBox label="Aviso de los correos" html={notice.html} className="h-50 bg-bg-surface" />
            <NativeCheckbox checked={checked} onChange={setChecked}>
              {notice.checkboxes[0]}
            </NativeCheckbox>
            <Button
              type="button"
              disabled={!checked || busy}
              onClick={() => void put({ answer: { granted: true, notice } }, "Encendimos tus avisos.")}
              className="self-start max-sm:w-full"
            >
              Encender los avisos
            </Button>
          </div>
        )}

        {on && alerts.paused_reason && (
          <div className="flex flex-wrap items-center justify-between gap-4 rounded-md bg-bg-subtle p-4">
            <p className="min-w-0 flex-1 basis-60 text-body-sm text-text-primary">{PAUSED[alerts.paused_reason]}</p>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={busy}
              onClick={() => void put({ resume: true }, "Reactivamos tus avisos.")}
            >
              Reactivar
            </Button>
          </div>
        )}

        {GROUPS.map(({ legend, options }) => (
          <Group key={legend} legend={legend} disabled={!enabled}>
            {options.map(({ key, label, text }) => (
              <Choice
                key={key}
                type="checkbox"
                label={label}
                text={text}
                checked={choices[key]}
                onChange={(value) => setChoices((now) => ({ ...now, [key]: value }))}
              />
            ))}
          </Group>
        ))}
        <Group legend="Con qué frecuencia" disabled={!enabled}>
          <div className="flex flex-wrap gap-x-8 gap-y-4">
            {FREQUENCIES.map(({ value, label }) => (
              <Choice
                key={value}
                type="radio"
                name="frecuencia"
                label={label}
                describedBy={frequencyId}
                checked={choices.frequency === value}
                onChange={() => setChoices((now) => ({ ...now, frequency: value }))}
              />
            ))}
          </div>
          <p id={frequencyId} className="text-body-sm text-text-secondary">
            {FREQUENCIES.find(({ value }) => value === choices.frequency)?.text} Si no hay cambios, no escribimos.
          </p>
        </Group>
      </div>

      <div className="flex flex-wrap items-center justify-end gap-x-4 gap-y-3 border-t-(length:--border-width-default) border-border p-6">
        <p role="status" className="text-body-sm text-text-secondary empty:hidden">
          {status}
        </p>
        {error && (
          <p role="alert" className="min-w-0 flex-1 basis-60 text-body-sm font-bold text-destructive">
            {error}
          </p>
        )}
        <Button type="submit" disabled={!enabled} className="max-sm:w-full">
          Guardar cambios
        </Button>
      </div>
    </form>
  );
}

function Group({
  legend,
  disabled,
  children,
}: {
  legend: string;
  disabled: boolean;
  children: ReactNode;
}) {
  return (
    <fieldset
      disabled={disabled}
      className="border-t-(length:--border-width-default) border-border pt-6 disabled:opacity-50"
    >
      <legend className="float-left mb-4 w-full text-label text-text-primary">{legend}</legend>
      <div className="clear-both flex flex-col gap-4">{children}</div>
    </fieldset>
  );
}

/** A checkbox or a radio, with its second line or described by another. Native, like ui/native-checkbox. */
function Choice({
  type,
  name,
  label,
  text,
  describedBy,
  checked,
  onChange,
}: {
  type: "checkbox" | "radio";
  name?: string;
  label: string;
  text?: string;
  describedBy?: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  const textId = useId();
  return (
    <div className="flex items-start gap-4">
      <span className="relative mt-0.5 flex size-5 shrink-0">
        <input
          type={type}
          name={name}
          id={`${textId}-input`}
          aria-describedby={describedBy ?? textId}
          checked={checked}
          onChange={(event) => onChange(event.target.checked)}
          className={`peer size-5 cursor-pointer appearance-none border-(length:--border-width-strong) border-primary bg-background outline-hidden focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-solid focus-visible:outline-ring disabled:cursor-default ${type === "radio" ? "rounded-full" : "rounded-sm checked:bg-primary"}`}
        />
        <span
          aria-hidden="true"
          className={
            type === "radio"
              ? "pointer-events-none absolute inset-1.25 hidden rounded-full bg-primary peer-checked:block"
              : "pointer-events-none absolute top-1 left-[7px] hidden h-2.5 w-1.5 rotate-45 border-r-2 border-b-2 border-primary-foreground peer-checked:block"
          }
        />
      </span>
      <div>
        <label htmlFor={`${textId}-input`} className="cursor-pointer text-body text-text-primary">
          {label}
        </label>
        {text && (
          <p id={textId} className="text-body-sm text-text-secondary">
            {text}
          </p>
        )}
      </div>
    </div>
  );
}
