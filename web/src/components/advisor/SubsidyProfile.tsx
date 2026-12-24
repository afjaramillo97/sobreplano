// The subsidy profile's screens (SPEC 15b), shown inside a Sheet of the advisor page:
//
// - ProfileConsent: the notice with its two unchecked boxes (pantalla 1); the income bracket and
//   the caja stay disabled until both are checked (pantalla 2). "Guardar perfil" records the
//   permission on the server and only then keeps the profile in the browser.
// - MyProfile: see and change the profile, delete it, download it, withdraw the permission and
//   the id to quote by email (pantalla 4). With accounts, also save it in the account (SPEC 17b).
//
// The notice is our own file from legal/, rendered to HTML at build time, so it is trusted.
import { useId, useState } from "react";

import { KeepLine } from "@/components/saved/KeepLine";
import type { KeptState } from "@/components/saved/useKept";
import { Button } from "@/components/ui/button";
import { NativeCheckbox } from "@/components/ui/native-checkbox";
import { Select } from "@/components/ui/select";
import type { ConsentRecord } from "@/lib/privacy-store";
import {
  CAJA_LABELS,
  CAJAS,
  type Caja,
  INCOME_BRACKETS,
  INCOME_LABELS,
  type IncomeBracket,
  bracketInPesos,
  type StoredProfile,
} from "@/lib/profile-store";

/** The notice this build shows, read from legal/notices/advisor_profile/ at build time. */
export type ProfileNotice = {
  version: number;
  /** SHA-256 of the normalized file, the same the API checks. */
  hash: string;
  /** The text above the checkboxes, as HTML. */
  html: string;
  /** The permission, then the age. */
  checkboxes: [string, string];
};

const day = new Intl.DateTimeFormat("es-CO", { day: "numeric", month: "long", year: "numeric" });

/** "Autorizaste el uso de tu perfil el 20 de diciembre de 2026 · aviso v1". */
export function recordLine(record: ConsentRecord): string {
  const when = day.format(new Date(record.at));
  return record.granted
    ? `Autorizaste el uso de tu perfil el ${when} · aviso v${record.version}`
    : `Retiraste tu autorización el ${when} · aviso v${record.version}`;
}

/** "Hasta 2 salarios mínimos · Comfama", for "Usé tu perfil". */
export function profileSummary(profile: { incomeBracket: string; caja: string }): string {
  const income = INCOME_LABELS[profile.incomeBracket as IncomeBracket] ?? profile.incomeBracket;
  const caja = CAJA_LABELS[profile.caja as Caja] ?? profile.caja;
  return `${income} · ${caja}`;
}

type FieldsProps = {
  value: { incomeBracket: IncomeBracket | ""; caja: Caja | "" };
  onChange: (value: { incomeBracket: IncomeBracket | ""; caja: Caja | "" }) => void;
  disabled: boolean;
  /** The year's minimum wage, to show the brackets in pesos; null while unknown. */
  minimumWage: number | null;
  /** The bracket of the calculator's saved income, computed here; the person still picks. */
  suggestion: IncomeBracket | null;
};

function ProfileFields({ value, onChange, disabled, minimumWage, suggestion }: FieldsProps) {
  const incomeId = useId();
  const cajaId = useId();
  const hintId = useId();
  const optionLabel = (bracket: IncomeBracket) => {
    const pesos = minimumWage ? bracketInPesos(bracket, minimumWage) : null;
    return pesos ? `${INCOME_LABELS[bracket]} (${pesos})` : INCOME_LABELS[bracket];
  };
  return (
    <fieldset disabled={disabled} className="flex flex-col gap-4 disabled:opacity-50">
      <legend className="sr-only">Tu perfil de subsidio</legend>
      <div className="flex flex-col gap-2">
        <label htmlFor={incomeId} className="text-label text-text-primary">
          Ingresos mensuales de tu hogar
        </label>
        <Select
          id={incomeId}
          value={value.incomeBracket}
          aria-describedby={suggestion ? hintId : undefined}
          onChange={(event) => onChange({ ...value, incomeBracket: event.target.value as IncomeBracket })}
        >
          <option value="" disabled>
            Elige una opción
          </option>
          {INCOME_BRACKETS.map((bracket) => (
            <option key={bracket} value={bracket}>
              {optionLabel(bracket)}
            </option>
          ))}
        </Select>
        {suggestion && (
          <p id={hintId} className="text-body-sm text-text-secondary">
            Con el ingreso que guardaste en la calculadora, tu tramo sería: {INCOME_LABELS[suggestion]}.
            Elígelo tú.
          </p>
        )}
      </div>
      <div className="flex flex-col gap-2">
        <label htmlFor={cajaId} className="text-label text-text-primary">
          Caja de compensación
        </label>
        <Select
          id={cajaId}
          value={value.caja}
          onChange={(event) => onChange({ ...value, caja: event.target.value as Caja })}
        >
          <option value="" disabled>
            Elige una opción
          </option>
          {CAJAS.map((caja) => (
            <option key={caja} value={caja}>
              {CAJA_LABELS[caja]}
            </option>
          ))}
        </Select>
      </div>
    </fieldset>
  );
}

type ConsentProps = {
  notice: ProfileNotice;
  minimumWage: number | null;
  suggestion: IncomeBracket | null;
  /** The profile there already is: asking again must not mean filling it in again. */
  initial: StoredProfile | null;
  /** Records the permission and keeps the profile; resolves false when it could not. */
  onSave: (profile: StoredProfile) => Promise<boolean>;
};

/** Pantallas 1 and 2: the notice, the two boxes and, once both are checked, the fields. */
export function ProfileConsent({ notice, minimumWage, suggestion, initial, onSave }: ConsentProps) {
  const [permission, setPermission] = useState(false);
  const [adult, setAdult] = useState(false);
  const [value, setValue] = useState<{ incomeBracket: IncomeBracket | ""; caja: Caja | "" }>(
    initial ?? { incomeBracket: "", caja: "" },
  );
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);
  const checked = permission && adult;
  const complete = checked && value.incomeBracket !== "" && value.caja !== "";

  return (
    <form
      className="flex flex-col gap-6"
      aria-label="Personalizar con mi perfil de subsidio"
      onSubmit={async (event) => {
        event.preventDefault();
        if (!complete || saving) return;
        setSaving(true);
        setFailed(false);
        const ok = await onSave({
          incomeBracket: value.incomeBracket as IncomeBracket,
          caja: value.caja as Caja,
        });
        setSaving(false);
        setFailed(!ok);
      }}
    >
      <div
        className="flex flex-col gap-3 text-body-sm text-text-secondary [&_a]:font-bold [&_a]:text-action-soft-text [&_a]:underline [&_a]:underline-offset-2 [&_strong]:text-text-primary"
        // Our own file from legal/, rendered at build time.
        dangerouslySetInnerHTML={{ __html: notice.html }}
      />
      <div className="flex flex-col gap-3">
        <NativeCheckbox
          checked={permission}
          onChange={setPermission}
        >
          {notice.checkboxes[0]}
        </NativeCheckbox>
        <NativeCheckbox
          checked={adult}
          onChange={setAdult}
        >
          {notice.checkboxes[1]}
        </NativeCheckbox>
      </div>
      <ProfileFields
        value={value}
        onChange={setValue}
        disabled={!checked}
        minimumWage={minimumWage}
        suggestion={checked ? suggestion : null}
      />
      {failed && (
        <p role="alert" className="text-body-sm font-bold text-text-primary">
          No pudimos registrar tu autorización, así que tu perfil no se guardó. Revisa tu conexión e
          intenta de nuevo.
        </p>
      )}
      <Button type="submit" disabled={!complete || saving}>
        {saving ? "Guardando…" : "Guardar perfil"}
      </Button>
    </form>
  );
}

type MyProfileProps = {
  profile: StoredProfile | null;
  /** What the account keeps of it; null with that part of the site off. */
  kept: KeptState | null;
  /** The browser's consent id, to quote by email; null before the first permission. */
  subjectRef: string | null;
  records: ConsentRecord[];
  authorized: boolean;
  minimumWage: number | null;
  onChange: (profile: StoredProfile) => void;
  onDelete: () => void;
  onDownload: () => void;
  /** Resolves false when the withdrawal could not be recorded on the server. */
  onWithdraw: () => Promise<boolean>;
  onAuthorize: () => void;
};

/** Pantalla 4, "Mi perfil": see, change, delete, download, withdraw, and the record's id. */
export function MyProfile({
  profile,
  kept,
  subjectRef,
  records,
  authorized,
  minimumWage,
  onChange,
  onDelete,
  onDownload,
  onWithdraw,
  onAuthorize,
}: MyProfileProps) {
  const [value, setValue] = useState<{ incomeBracket: IncomeBracket | ""; caja: Caja | "" }>(
    profile ?? { incomeBracket: "", caja: "" },
  );
  const [status, setStatus] = useState<string | null>(null);
  const [withdrawFailed, setWithdrawFailed] = useState(false);
  const latest = records.at(-1) ?? null;
  const changed =
    profile !== null &&
    value.incomeBracket !== "" &&
    value.caja !== "" &&
    (value.incomeBracket !== profile.incomeBracket || value.caja !== profile.caja);

  const forget = () => {
    onDelete();
    setValue({ incomeBracket: "", caja: "" });
    setStatus("Borramos tu perfil de este navegador.");
  };

  return (
    <div className="flex flex-col gap-6">
      {latest && <p className="text-body-sm font-bold text-text-primary">{recordLine(latest)}</p>}

      {authorized && profile ? (
        <form
          className="flex flex-col gap-4"
          aria-label="Tu perfil de subsidio"
          onSubmit={(event) => {
            event.preventDefault();
            if (!changed) return;
            onChange({ incomeBracket: value.incomeBracket as IncomeBracket, caja: value.caja as Caja });
            setStatus("Guardamos los cambios de tu perfil.");
          }}
        >
          <ProfileFields
            value={value}
            onChange={setValue}
            disabled={false}
            minimumWage={minimumWage}
            suggestion={null}
          />
          <Button type="submit" variant="soft" disabled={!changed}>
            Guardar cambios
          </Button>
          {kept && <KeepLine kind="profile" state={kept} canSave onForget={forget} />}
        </form>
      ) : (
        <div className="flex flex-col items-start gap-3">
          <p className="text-body-sm text-text-secondary">
            {authorized
              ? "Borraste tu perfil. Tu autorización sigue vigente hasta que la retires."
              : "No tienes un perfil de subsidio guardado en este navegador."}
          </p>
          <Button type="button" size="sm" onClick={onAuthorize}>
            Personalizar con mi perfil de subsidio
          </Button>
        </div>
      )}

      {status && (
        <p role="status" className="text-body-sm text-text-secondary">
          {status}
        </p>
      )}
      {withdrawFailed && (
        <p role="alert" className="text-body-sm font-bold text-text-primary">
          Borramos tu perfil de este navegador, pero no pudimos registrar el retiro. Intenta de nuevo
          o escribe a datos@viviendasobreplano.com con tu identificador.
        </p>
      )}

      <div className="flex flex-wrap gap-2">
        {profile && !kept && (
          <Button type="button" size="sm" variant="outline" onClick={forget}>
            Borrar perfil
          </Button>
        )}
        {(profile || records.length > 0) && (
          <Button type="button" size="sm" variant="outline" onClick={onDownload}>
            Descargar mis datos
          </Button>
        )}
        {(authorized || withdrawFailed) && (
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={async () => {
              const ok = await onWithdraw();
              setValue({ incomeBracket: "", caja: "" });
              setWithdrawFailed(!ok);
              const there = kept?.savedAt ? " de este navegador. El de tu cuenta se borra en Guardado" : "";
              setStatus(ok ? `Retiraste tu autorización y borramos tu perfil${there}.` : null);
            }}
          >
            Retirar autorización
          </Button>
        )}
      </div>

      {subjectRef && (
        <div className="flex flex-col gap-1 rounded-md bg-bg-subtle p-4">
          <p className="text-label text-text-primary">Identificador de tu constancia</p>
          <p className="text-body-sm break-all text-text-secondary tabular-nums">{subjectRef}</p>
          <p className="text-caption text-text-muted">
            Inclúyelo si escribes a datos@viviendasobreplano.com: sin él no podemos encontrar tu
            constancia. Si borras los datos de este navegador, lo pierdes y te pediremos el permiso de
            nuevo.
          </p>
        </div>
      )}
      <p className="text-caption text-text-muted">
        Tu perfil se queda en este navegador{kept ? ", salvo que lo guardes en tu cuenta," : ""} y solo se envía con tus
        preguntas al asesor.{" "}
        <a href="/privacidad/" className="font-bold text-action-soft-text underline underline-offset-2">
          Política de tratamiento de datos
        </a>
      </p>
    </div>
  );
}
