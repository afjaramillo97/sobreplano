// "Mi cuenta" (SPEC 17a), after the kit's Settings: the tabs on the left with the purple bar
// (underlined on a phone) and one white card with its sections. Everything comes from GET /me;
// downloading and deleting ask for a sign-in of the last 15 minutes, which the same window does.
import { lazy, type ReactNode, Suspense, type SubmitEvent, useCallback, useEffect, useId, useMemo, useRef, useState } from "react";

import { AlertsTab } from "@/components/follow/AlertsTab";
import { FollowingTab } from "@/components/follow/FollowingTab";
import { SearchesTab } from "@/components/follow/SearchesTab";
import { TabLoading } from "@/components/follow/TabParts";
import type { SavedContext } from "@/components/saved/SavedTab";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import {
  type AccountClient,
  type AccountFailure,
  accountClient,
  type AccountPurpose,
  type Deleted,
  type Me,
  type Result,
} from "@/lib/account/api";
import { ACCOUNT_DATA_ENABLED, accountsConfig, ALERTS_ENABLED } from "@/lib/account/config";
import { CONNECTION_TEXT, signInMethodsText } from "@/lib/account/labels";
import { openSignIn } from "@/lib/account/open";
import { lastAnswer } from "@/lib/account/permissions";
import { forgetAccount, onAccountChange, savedAccount, savedToken } from "@/lib/account/session";
import { formatDate } from "@/lib/format";
import { bogotaDay } from "@/lib/legal";
import { cn } from "@/lib/utils";
import { TextInput } from "./TextInput";

// Its Markdown is most of the weight, and most visits do not open it.
const SavedTab = lazy(() => import("@/components/saved/SavedTab"));

type Tab = "#mi-cuenta" | "#siguiendo" | "#busquedas" | "#avisos" | "#guardado" | "#permisos";
const TABS: readonly { hash: Tab; label: string }[] = [
  { hash: "#mi-cuenta", label: "Mi cuenta" },
  // The emails link to #avisos (application/alert_email.py).
  ...(ALERTS_ENABLED
    ? ([
        { hash: "#siguiendo", label: "Siguiendo" },
        { hash: "#busquedas", label: "Búsquedas" },
        { hash: "#avisos", label: "Avisos" },
      ] as const)
    : []),
  ...(ACCOUNT_DATA_ENABLED ? [{ hash: "#guardado", label: "Guardado" } as const] : []),
  { hash: "#permisos", label: "Permisos y datos" },
];
/** The tabs with cards or rows of their own take the whole column, without the white card. */
const WIDE: ReadonlySet<Tab> = new Set(["#siguiendo", "#busquedas", "#guardado"]);

type State =
  | { kind: "loading" }
  | { kind: "signed-out" }
  | { kind: "failed" }
  | { kind: "ready"; me: Me }
  | { kind: "deleted"; record: Deleted };

const linkClass = "font-bold text-action-soft-text underline underline-offset-2 hover:text-action";
const day = (iso: string) => formatDate(bogotaDay(new Date(iso)));

function failureText(failure: AccountFailure): string {
  if (failure === "invalid") return "Escribe un nombre de 1 a 40 caracteres.";
  if (failure === "limit") return "Hiciste muchas solicitudes seguidas. Espera un minuto y vuelve a intentar.";
  return CONNECTION_TEXT;
}

/** `saved` is what the build gives to "Guardado"; null with that part of the site off. */
export default function AccountPage({ saved }: { saved: SavedContext | null }) {
  const api = useMemo<AccountClient | null>(() => (accountsConfig() ? accountClient() : null), []);
  const [state, setState] = useState<State>({ kind: "loading" });
  const [tab, setTab] = useState<Tab>("#mi-cuenta");
  const stateRef = useRef(state);
  stateRef.current = state;

  const load = useCallback(async () => {
    if (!api) return setState({ kind: "failed" });
    if (!savedToken()) return setState({ kind: "signed-out" });
    setState({ kind: "loading" });
    const read = await api.read();
    if (read.ok) return setState({ kind: "ready", me: read.data });
    const out = read.failure === "signed-out" || read.failure === "no-account";
    setState({ kind: out ? "signed-out" : "failed" });
  }, [api]);

  useEffect(() => {
    void load();
    return onAccountChange(() => {
      const now = stateRef.current;
      const account = savedAccount();
      // From the newest state: deleting sets its own just before the session goes.
      if (!account) return setState((last) => (last.kind === "ready" ? { kind: "signed-out" } : last));
      if (now.kind === "ready" && account.id !== now.me.id) void load();
      if (now.kind === "signed-out") void load();
      // Signing up again from the header: what was said of the deleted account is over.
      if (now.kind === "deleted" && account.id !== now.record.id) void load();
    });
  }, [load]);

  useEffect(() => {
    const read = () => setTab(TABS.find(({ hash }) => hash === window.location.hash)?.hash ?? "#mi-cuenta");
    read();
    window.addEventListener("hashchange", read);
    return () => window.removeEventListener("hashchange", read);
  }, []);

  // On a phone the tabs are a strip that scrolls: the one shown must be in sight.
  const tabs = useRef<HTMLElement>(null);
  const shown = state.kind === "loading" || state.kind === "ready";
  useEffect(() => {
    const strip = tabs.current;
    const active = strip?.querySelector<HTMLElement>("[aria-current=page]");
    if (!shown || !strip || !active) return;
    const { left, width } = active.getBoundingClientRect();
    const box = strip.getBoundingClientRect();
    strip.scrollLeft += left - box.left - (box.width - width) / 2;
  }, [tab, shown]);

  if (state.kind === "deleted") return <DeletedNotice record={state.record} />;
  if (state.kind === "signed-out") {
    return (
      <Notice title="Mi cuenta" text="Ingresa para ver tu cuenta, tus permisos y tus datos.">
        <Button type="button" onClick={() => void openSignIn({ reason: "header" })}>
          Ingresar
        </Button>
      </Notice>
    );
  }
  if (state.kind === "failed") {
    return (
      <Notice title="Mi cuenta" text={CONNECTION_TEXT} alert>
        <Button type="button" onClick={() => void load()}>
          Reintentar
        </Button>
      </Notice>
    );
  }
  return (
    <div className="page flex flex-col gap-6 pt-6 pb-14 md:flex-row md:items-start md:gap-10 md:pt-10 lg:gap-20">
      <nav ref={tabs} aria-label="Mi cuenta" className="flex border-border-input max-md:overflow-x-auto max-md:border-b md:w-55 md:shrink-0 md:flex-col">
        {TABS.map(({ hash, label }) => (
          <a
            key={hash}
            href={hash}
            aria-current={tab === hash ? "page" : undefined}
            className="flex h-14 shrink-0 items-center whitespace-nowrap border-transparent text-body text-text-secondary outline-hidden hover:text-text-primary focus-visible:outline-2 focus-visible:outline-solid focus-visible:outline-ring aria-[current=page]:font-bold aria-[current=page]:text-text-primary max-md:border-b-3 max-md:px-4 max-md:aria-[current=page]:border-b-action md:border-b-(length:--border-width-default) md:border-l-3 md:border-b-border-input md:pl-5 md:aria-[current=page]:border-l-action"
          >
            {label}
          </a>
        ))}
      </nav>
      <div
        className={cn(
          "w-full min-w-0",
          !WIDE.has(tab) &&
            "max-w-157 rounded-md border-(length:--border-width-default) border-border-input bg-bg-surface",
        )}
      >
        {state.kind === "loading" ? (
          <div role="status" className="flex flex-col gap-5 p-6">
            <span className="sr-only">Cargando tu cuenta…</span>
            <Skeleton className="h-8 w-40" />
            <Skeleton className="h-(--size-control-md) w-full" />
            <Skeleton className="h-(--size-control-md) w-full" />
          </div>
        ) : api && tab === "#mi-cuenta" ? (
          <Profile
            api={api}
            me={state.me}
            onMe={(me) => setState({ kind: "ready", me })}
            onDeleted={(record) => setState({ kind: "deleted", record })}
          />
        ) : api && tab === "#siguiendo" ? (
          <FollowingTab key={state.me.id} api={api} />
        ) : api && tab === "#busquedas" ? (
          <SearchesTab key={state.me.id} api={api} />
        ) : api && tab === "#avisos" ? (
          <AlertsTab key={state.me.id} api={api} email={state.me.email} />
        ) : api && saved && tab === "#guardado" ? (
          <Suspense fallback={<TabLoading label="Cargando lo que guardaste…" />}>
            <SavedTab key={state.me.id} api={api} context={saved} />
          </Suspense>
        ) : (
          api && (
            <Permissions
              api={api}
              me={state.me}
              onMe={(me) => setState({ kind: "ready", me })}
              onDeleted={(record) => setState({ kind: "deleted", record })}
            />
          )
        )}
      </div>
    </div>
  );
}

function Notice({ title, text, alert, children }: { title: string; text: string; alert?: boolean; children: ReactNode }) {
  return (
    <div className="page flex flex-col items-start gap-4 py-16">
      <h1 className="text-h2 text-text-primary">{title}</h1>
      <p role={alert ? "alert" : undefined} className="text-body text-text-secondary">
        {text}
      </p>
      {children}
    </div>
  );
}

/** The last thing shown of a deleted account: what is left, and what it is for. */
function DeletedNotice({ record }: { record: Deleted }) {
  const title = useRef<HTMLHeadingElement>(null);
  // The button that deleted is gone: the focus goes to what happened.
  useEffect(() => title.current?.focus(), []);
  return (
    <div className="page flex max-w-2xl flex-col gap-4 py-16">
      <h1 ref={title} tabIndex={-1} className="text-h2 text-text-primary outline-hidden">
        Borramos tu cuenta
      </h1>
      <p className="text-body text-text-secondary">
        Ya no tenemos tu nombre ni tu correo. Solo queda la constancia de que diste y retiraste tu permiso, con este
        identificador:
      </p>
      <p className="rounded-md border-(length:--border-width-default) border-border-input bg-bg-surface px-4 py-3 text-body-sm font-bold break-all text-text-primary">
        {record.id}
      </p>
      <p className="text-body-sm text-text-secondary">
        Guárdalo si quieres poder pedir esa constancia: escribe a datos@viviendasobreplano.com con el identificador. Sin
        él no podemos saber cuál es la tuya.
      </p>
      <a href="/" className={cn(linkClass, "text-body")}>
        Ir al inicio
      </a>
    </div>
  );
}

function Section({ title, text, children }: { title: string; text: ReactNode; children?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-4 border-t-(length:--border-width-default) border-border p-6">
      <div className="min-w-0">
        <h2 className="text-label text-text-primary">{title}</h2>
        <p className="mt-1 text-body-sm text-text-secondary">{text}</p>
      </div>
      {children}
    </div>
  );
}

function Alert({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="px-6 pb-6 text-body-sm font-bold text-destructive">
      {children}
    </p>
  );
}

/** Runs what needs a recent sign-in, asking for a new code when the API says so. Null: given up. */
async function recently<T>(email: string, action: () => Promise<Result<T>>): Promise<Result<T> | null> {
  const first = await action();
  if (first.ok || first.failure !== "recent-sign-in") return first;
  return (await openSignIn({ reason: "header", confirmEmail: email })) ? action() : null;
}

type PanelProps = { api: AccountClient; me: Me; onDeleted: (record: Deleted) => void };
type EditProps = PanelProps & { onMe: (me: Me) => void };

function Profile({ api, me, onMe, onDeleted }: EditProps) {
  const [name, setName] = useState(me.display_name);
  const [status, setStatus] = useState<"idle" | "saving" | "saved">("idle");
  const [error, setError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const errorId = useId();

  const save = async (event: SubmitEvent) => {
    event.preventDefault();
    if (status === "saving") return;
    setStatus("saving");
    setError(null);
    const renamed = await api.rename(name.trim());
    setStatus(renamed.ok ? "saved" : "idle");
    if (renamed.ok) {
      setName(renamed.data.display_name);
      onMe(renamed.data);
    } else setError(failureText(renamed.failure));
  };
  const signOut = async () => {
    try {
      const auth = await import("@/lib/account/auth");
      await auth.signOut();
    } catch {
      forgetAccount(); // this browser signs out even without the network
    }
  };

  return (
    <>
      <div className="flex flex-col gap-5 p-6">
        <h1 className="text-body-lg font-bold text-text-primary">Mi cuenta</h1>
        <form noValidate onSubmit={(event) => void save(event)} className="flex flex-col gap-2">
          <div className="flex flex-wrap items-end gap-3">
            <TextInput
              label="Cómo te llamamos"
              autoComplete="given-name"
              maxLength={40}
              value={name}
              onChange={(event) => {
                setName(event.target.value);
                setStatus("idle");
              }}
              errorId={error ? errorId : undefined}
              className="min-w-50"
            />
            <Button
              type="submit"
              disabled={status === "saving" || name.trim() === "" || name.trim() === me.display_name}
              className="max-sm:w-full"
            >
              Guardar cambios
            </Button>
          </div>
          <p role="status" className="text-body-sm text-text-secondary empty:hidden">
            {status === "saved" ? "Guardamos tu nombre." : ""}
          </p>
          {error && (
            <p id={errorId} role="alert" className="text-body-sm font-bold text-destructive">
              {error}
            </p>
          )}
        </form>
        <TextInput label="Correo electrónico" type="email" value={me.email} readOnly />
      </div>
      <Section title="Cómo ingresas" text={signInMethodsText(me.sign_in_methods)} />
      <Section title="Sesión" text="Ciérrala si usas un equipo compartido.">
        <Button type="button" size="sm" variant="outline" onClick={() => void signOut()}>
          Cerrar sesión
        </Button>
      </Section>
      <Section title="Borrar mi cuenta" text="Se borra de inmediato y no se puede deshacer.">
        <Button type="button" size="sm" variant="danger" onClick={() => setDeleting(true)}>
          Borrar mi cuenta
        </Button>
      </Section>
      <DeleteDialog api={api} me={me} open={deleting} onClose={() => setDeleting(false)} onDeleted={onDeleted} />
    </>
  );
}

/** The permissions given apart from the account's own, and what withdrawing each one does (SPEC 17b). */
const OPTIONAL: readonly { purpose: AccountPurpose; title: string; text: string; done: string }[] = [
  {
    purpose: "account_sync",
    title: "Guardar tus datos en tu cuenta",
    text: "Si lo retiras, borramos de tu cuenta tu simulación y tu perfil. Lo que hay en este navegador se queda.",
    done: "Retiraste el permiso y borramos de tu cuenta tu simulación y tu perfil.",
  },
  {
    purpose: "advisor_profile",
    title: "Usar tu perfil con el asesor",
    text: "Vale en todos tus dispositivos. Si lo retiras, el asesor deja de recibirlo.",
    done: "Retiraste el permiso: el asesor ya no recibe tu perfil.",
  },
];

function Permissions({ api, me, onMe, onDeleted }: EditProps) {
  const [deleting, setDeleting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // The API lists them oldest first: the newest "yes" to the account is the one in force.
  const permission = me.permissions.findLast((event) => event.purpose_code === "account" && event.granted);

  const [status, setStatus] = useState("");
  const message = useRef<HTMLParagraphElement>(null);
  // "Retirar" goes away with its row: the focus goes to what happened, which is then read.
  useEffect(() => {
    if (status) message.current?.focus();
  }, [status]);
  const given = ACCOUNT_DATA_ENABLED
    ? OPTIONAL.flatMap((option) => {
        const answer = lastAnswer(me.permissions, option.purpose);
        return answer?.granted ? [{ ...option, answer }] : [];
      })
    : [];

  const withdraw = async ({ purpose, done }: (typeof OPTIONAL)[number]) => {
    setBusy(true);
    setError(null);
    setStatus("");
    const withdrawn = await api.withdrawPermission(purpose);
    const now = withdrawn.ok ? await api.read() : withdrawn;
    setBusy(false);
    if (!now.ok) return setError(failureText(now.failure));
    onMe(now.data);
    setStatus(done);
  };

  const download = async () => {
    setBusy(true);
    setError(null);
    const exported = await recently(me.email, () => api.export());
    setBusy(false);
    if (!exported) return;
    if (!exported.ok) return setError(failureText(exported.failure));
    const url = URL.createObjectURL(new Blob([JSON.stringify(exported.data, null, 2)], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "sobreplano-mi-cuenta.json";
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <>
      <div className="p-6">
        <h1 className="text-body-lg font-bold text-text-primary">Permisos y datos</h1>
        <p className="mt-1 text-body-sm text-text-secondary">
          Lo que nos autorizaste y lo que guardamos de ti. Todo está en la{" "}
          <a href="/privacidad/" className={linkClass}>
            Política de datos
          </a>
          .
        </p>
        <p ref={message} tabIndex={-1} className="mt-3 text-body-sm font-bold text-text-primary outline-hidden empty:hidden">
          {status}
        </p>
      </div>
      {permission && (
        <Section
          title="Crear y mantener tu cuenta"
          text={`Lo autorizaste el ${day(permission.created_at)} · aviso v${permission.purpose_version} · política v${permission.policy_version}. Si lo retiras, se borra tu cuenta.`}
        >
          <Button type="button" size="sm" variant="danger" onClick={() => setDeleting(true)}>
            Retirar
          </Button>
        </Section>
      )}
      {given.map((option) => (
        <Section
          key={option.purpose}
          title={option.title}
          text={`Lo autorizaste el ${day(option.answer.created_at)} · aviso v${option.answer.purpose_version}. ${option.text}`}
        >
          <Button
            type="button"
            size="sm"
            variant="danger"
            disabled={busy}
            aria-label={`Retirar: ${option.title}`}
            onClick={() => void withdraw(option)}
          >
            Retirar
          </Button>
        </Section>
      ))}
      {!given.some(({ purpose }) => purpose === "advisor_profile") && <Section
        title="Tu perfil de subsidio"
        text={
          <>
            Ese permiso no está en tu cuenta: vive en este navegador. Míralo o retíralo en{" "}
            <a href="/asesor/#mi-perfil" className={linkClass}>
              Mi perfil
            </a>
            .
          </>
        }
      />}
      <Section
        title="Tus datos"
        text={`Un archivo JSON con todo lo que guardamos de ti${ACCOUNT_DATA_ENABLED ? ", incluido lo de Guardado" : ""}.`}
      >
        <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => void download()}>
          Descargar mis datos
        </Button>
      </Section>
      {error && <Alert>{error}</Alert>}
      <DeleteDialog api={api} me={me} open={deleting} onClose={() => setDeleting(false)} onDeleted={onDeleted} />
    </>
  );
}

/** Deleting the account and withdrawing its permission are the same act. */
function DeleteDialog({ api, me, open, onClose, onDeleted }: PanelProps & { open: boolean; onClose: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const remove = async () => {
    setBusy(true);
    setError(null);
    const deleted = await recently(me.email, () => api.delete());
    setBusy(false);
    if (!deleted) return;
    if (!deleted.ok) return setError(failureText(deleted.failure));
    // The state first: forgetting the session tells the page, which would show "Ingresar".
    onDeleted(deleted.data);
    forgetAccount();
  };
  return (
    <Dialog open={open} onClose={onClose} title="¿Borrar tu cuenta?">
      <p className="mt-2 text-body text-text-secondary">
        Borramos tu nombre, tu correo y tu forma de ingresar, y retiramos tu permiso. No se puede deshacer. Solo queda la
        constancia del permiso, sin tu nombre ni tu correo.
      </p>
      {error && (
        <p role="alert" className="mt-3 text-body-sm font-bold text-destructive">
          {error}
        </p>
      )}
      <div className="mt-6 flex flex-col gap-3">
        <Button type="button" variant="danger" disabled={busy} onClick={() => void remove()}>
          {busy ? "Un momento…" : "Sí, borrar mi cuenta"}
        </Button>
        <Button type="button" variant="outline" disabled={busy} onClick={onClose}>
          Cancelar
        </Button>
      </div>
    </Dialog>
  );
}
