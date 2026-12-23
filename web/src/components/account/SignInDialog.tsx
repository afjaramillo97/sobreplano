// The sign-in window (SPEC 17a), after the kit's Login: one door to enter and to sign up, without
// a password, over the page the person was on. Three screens: the email (or Google), the code,
// and, only for a new account, the name with the notice of legal/.
//
// It never says whether an email has an account: the second screen is the same for both. Whoever
// closes the third has no account; the window opens there again while their session lasts.
import { type ReactNode, type SubmitEvent, useCallback, useEffect, useId, useMemo, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { NativeCheckbox } from "@/components/ui/native-checkbox";
import { Skeleton } from "@/components/ui/skeleton";
import { type AccountNotice, accountClient, fetchNotice, type Me } from "@/lib/account/api";
import { type AuthResult, sendCode, signInWithGoogle, verifyCode } from "@/lib/account/auth";
import { accountsConfig } from "@/lib/account/config";
import { isInAppBrowser, renderGoogleButton } from "@/lib/account/google";
import { CONNECTION_TEXT, countdown, failureText, REASON_LINES } from "@/lib/account/labels";
import type { SignInOptions } from "@/lib/account/open";
import { type SavedAccount, savedToken } from "@/lib/account/session";
import { TurnstileTokens } from "@/lib/advisor/turnstile";
import { TextInput } from "./TextInput";

const CODE_LENGTH = 6;
/** Supabase sends one code a minute to each address. */
const RESEND_SECONDS = 60;
const NAME_MAX = 40;
const linkClass = "font-bold text-action-soft-text underline underline-offset-2 hover:text-action";
const textButtonClass =
  "min-h-11 rounded-sm px-1 text-body-sm font-bold text-action-soft-text outline-hidden hover:text-action focus-visible:outline-2 focus-visible:outline-solid focus-visible:outline-ring disabled:font-medium disabled:text-text-muted";

type Screen = "checking" | "email" | "code" | "name";

type Props = SignInOptions & { onDone: (account: SavedAccount | null) => void };

const saved = (me: Me): SavedAccount => ({ id: me.id, displayName: me.display_name });

export function SignInDialog({ reason, confirmEmail, onDone }: Props) {
  const config = useMemo(accountsConfig, []);
  const api = useMemo(accountClient, []);
  const [open, setOpen] = useState(true);
  // Someone who left at the last screen still has a session: go back there.
  const [screen, setScreen] = useState<Screen>(() => (!confirmEmail && savedToken() ? "checking" : "email"));
  const [email, setEmail] = useState(confirmEmail ?? "");
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [notice, setNotice] = useState<AccountNotice | null>(null);
  const [permission, setPermission] = useState(false);
  const [adult, setAdult] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [wait, setWait] = useState(0);
  const result = useRef<SavedAccount | null>(null);
  const errorId = useId();
  const emailRef = useRef<HTMLInputElement>(null);
  const codeRef = useRef<HTMLInputElement>(null);
  const nameRef = useRef<HTMLInputElement>(null);
  const turnstileRef = useRef<HTMLDivElement>(null);
  const tokens = useMemo(
    () => (config?.turnstileSiteKey ? new TurnstileTokens(config.turnstileSiteKey, () => turnstileRef.current) : null),
    [config],
  );

  const finish = useCallback((me: Me) => {
    result.current = saved(me);
    setOpen(false);
  }, []);

  /** After Supabase let them in: an account ends here, someone new goes on to the last screen. */
  const enter = useCallback(
    async (suggestedName: string) => {
      const me = await api.read();
      if (me.ok) return finish(me.data);
      if (me.failure === "no-account") {
        setName((typed) => typed || suggestedName);
        return setScreen("name");
      }
      // A session that is no longer good: from the start, without an error the person cannot read.
      if (me.failure === "signed-out") return setScreen("email");
      setError(CONNECTION_TEXT);
      setScreen((now) => (now === "checking" ? "email" : now));
    },
    [api, finish],
  );

  const signIn = useCallback(
    async (attempt: Promise<AuthResult>) => {
      setBusy(true);
      setError(null);
      try {
        const signed = await attempt;
        if (signed.ok) await enter(signed.suggestedName);
        else setError(failureText(signed.failure));
      } catch {
        setError(CONNECTION_TEXT);
      } finally {
        setBusy(false);
      }
    },
    [enter],
  );

  useEffect(() => {
    if (screen === "checking") void enter("");
  }, [screen, enter]);

  // The notice is only needed by someone new, and only then is it asked for.
  useEffect(() => {
    if (screen !== "name" || notice) return;
    void fetchNotice().then((loaded) => (loaded ? setNotice(loaded) : setError(CONNECTION_TEXT)));
  }, [screen, notice]);

  // Each screen starts at its field. autoFocus would run before showModal(), which then moves
  // the focus to the close button.
  useEffect(() => {
    if (screen === "email") emailRef.current?.focus();
    if (screen === "code") codeRef.current?.focus();
    if (screen === "name") nameRef.current?.focus();
  }, [screen]);

  const waiting = wait > 0;
  useEffect(() => {
    if (!waiting) return;
    const timer = window.setInterval(() => setWait((left) => Math.max(0, left - 1)), 1000);
    return () => window.clearInterval(timer);
  }, [waiting]);

  const requestCode = async () => {
    const address = email.trim();
    // The browser's own check says it in the browser's language; ours says it in Spanish.
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(address)) return setError(failureText({ kind: "email" }));
    setBusy(true);
    setError(null);
    try {
      const token = tokens ? await tokens.token() : null;
      if (tokens && !token) return setError(failureText({ kind: "turnstile" }));
      const sent = await sendCode(address, token);
      if (!sent.ok) return setError(failureText(sent.failure));
      setEmail(address);
      setCode("");
      setWait(RESEND_SECONDS);
      setScreen("code");
    } catch {
      setError(CONNECTION_TEXT);
    } finally {
      setBusy(false);
    }
  };

  const typeCode = (text: string) => {
    const digits = text.replace(/\D/g, "").slice(0, CODE_LENGTH);
    setCode(digits);
    if (digits.length === CODE_LENGTH && digits !== code && !busy) void signIn(verifyCode(email, digits));
  };

  const create = async () => {
    if (!notice) return;
    setBusy(true);
    setError(null);
    const created = await api.open(name.trim(), reason, notice);
    setBusy(false);
    if (created.ok) return finish(created.data);
    if (created.failure === "signed-out") return setScreen("email");
    setError(
      created.failure === "invalid"
        ? "No pudimos crear la cuenta con esos datos. Revisa el nombre o recarga la página."
        : CONNECTION_TEXT,
    );
  };

  const submit = (action: () => unknown) => (event: SubmitEvent) => {
    event.preventDefault();
    if (!busy) void action();
  };

  const alert = error && (
    <p id={errorId} role="alert" className="mt-3 text-body-sm font-bold text-destructive">
      {error}
    </p>
  );
  const invalid = error ? errorId : undefined;
  const reasonLine = REASON_LINES[reason];

  return (
    <Dialog
      open={open}
      onClose={() => {
        setOpen(false);
        onDone(result.current);
      }}
      title={
        screen === "code"
          ? "Revisa tu correo"
          : screen === "name"
            ? "Termina de crear tu cuenta"
            : confirmEmail
              ? "Confirma que eres tú"
              : "Ingresa o crea tu cuenta"
      }
      fullOnPhone
    >
      {screen === "checking" && (
        <div role="status" className="mt-8 flex flex-col gap-4">
          <span className="sr-only">Revisando tu sesión…</span>
          <Skeleton className="h-(--size-control-md) w-full" />
          <Skeleton className="h-(--size-control-md) w-full" />
        </div>
      )}

      {screen === "email" && (
        <form noValidate onSubmit={submit(requestCode)}>
          <Lead>
            {confirmEmail
              ? "Para seguir te enviamos un código nuevo a tu correo."
              : (reasonLine ?? "Escribe tu correo y te enviamos un código. Sin contraseñas.")}
          </Lead>
          <TextInput
            ref={emailRef}
            label="Correo electrónico"
            type="email"
            name="email"
            autoComplete="email"
            placeholder="tucorreo@ejemplo.com"
            value={email}
            readOnly={confirmEmail !== undefined}
            onChange={(event) => setEmail(event.target.value)}
            errorId={invalid}
          />
          {alert}
          <Button type="submit" disabled={busy} className="mt-6 w-full max-sm:mt-8">
            {busy ? "Un momento…" : confirmEmail ? "Enviar código" : "Continuar"}
          </Button>
          {config?.googleClientId && !confirmEmail && !isInAppBrowser(navigator.userAgent) && (
            <GoogleButton
              clientId={config.googleClientId}
              onCredential={(token, nonce) => void signIn(signInWithGoogle(token, nonce))}
            />
          )}
          {!confirmEmail && (
            <p className="mt-6 text-center text-body-sm text-text-muted max-sm:mt-8">
              Usaremos tu correo solo para enviarte el código de ingreso.{" "}
              <a href="/privacidad/" target="_blank" className={linkClass}>
                Política de datos
              </a>
            </p>
          )}
        </form>
      )}

      {screen === "code" && (
        <form noValidate onSubmit={submit(() => signIn(verifyCode(email, code)))}>
          <Lead>
            Escribe el código de 6 dígitos que enviamos a{" "}
            <strong className="break-all text-text-primary">{email}</strong>. Vence en 10 minutos.
          </Lead>
          <TextInput
            ref={codeRef}
            label="Código"
            type="text"
            inputMode="numeric"
            autoComplete="one-time-code"
            value={code}
            onChange={(event) => typeCode(event.target.value)}
            errorId={invalid}
            className="h-(--size-control-lg) text-center text-h3 tracking-[6px] tabular-nums"
          />
          {alert}
          <Button type="submit" disabled={busy || code.length < CODE_LENGTH} className="mt-6 w-full max-sm:mt-8">
            {busy ? "Un momento…" : "Continuar"}
          </Button>
          <p className="mt-6 text-center text-body-sm text-text-muted max-sm:mt-8">
            ¿No te llegó? Revisa spam o promociones.
          </p>
          <div className="mt-1 flex flex-wrap justify-center gap-x-6">
            <button type="button" disabled={busy || waiting} onClick={() => void requestCode()} className={textButtonClass}>
              {waiting ? `Reenviar en ${countdown(wait)}` : "Reenviar código"}
            </button>
            {!confirmEmail && (
              <button
                type="button"
                onClick={() => {
                  setError(null);
                  setScreen("email");
                }}
                className={textButtonClass}
              >
                Cambiar correo
              </button>
            )}
          </div>
        </form>
      )}

      {screen === "name" && (
        <form noValidate onSubmit={submit(create)} className="mt-6">
          <TextInput
            ref={nameRef}
            label="¿Cómo te llamamos?"
            type="text"
            autoComplete="given-name"
            maxLength={NAME_MAX}
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
          {notice ? (
            <>
              <div
                role="region"
                aria-label="Aviso de tu cuenta"
                // Focusable, so the keyboard can scroll it.
                tabIndex={0}
                className="mt-5 flex h-[270px] flex-col gap-2.5 overflow-y-auto rounded-md border-(length:--border-width-default) border-border-input px-4 py-3.5 text-body-sm text-text-secondary outline-hidden focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-solid focus-visible:outline-ring [&_a]:font-bold [&_a]:text-action-soft-text [&_a]:underline [&_strong]:text-text-primary"
                // Our own file from legal/, rendered at build time.
                dangerouslySetInnerHTML={{ __html: notice.html }}
              />
              <div className="mt-5 flex flex-col gap-3.5">
                <NativeCheckbox checked={permission} onChange={setPermission}>
                  {notice.checkboxes[0]}
                </NativeCheckbox>
                <NativeCheckbox checked={adult} onChange={setAdult}>
                  {notice.checkboxes[1]}
                </NativeCheckbox>
              </div>
            </>
          ) : (
            <Skeleton className="mt-5 h-[270px] w-full" />
          )}
          {alert}
          <Button
            type="submit"
            disabled={busy || !notice || !permission || !adult || name.trim() === ""}
            className="mt-6 w-full"
          >
            {busy ? "Un momento…" : "Crear mi cuenta"}
          </Button>
          <p className="mt-4 text-center text-body-sm text-text-muted">
            Al crearla aceptas los{" "}
            <a href="/terminos/" target="_blank" className={linkClass}>
              Términos de uso
            </a>
            .
          </p>
        </form>
      )}
      {/* Turnstile draws here only when it needs a click. */}
      <div ref={turnstileRef} className="mt-4 empty:hidden" />
    </Dialog>
  );
}

function Lead({ children }: { children: ReactNode }) {
  return <p className="mt-2 mb-8 text-body text-text-muted max-sm:text-center">{children}</p>;
}

/** Google draws its button in an iframe. Until it arrives it shows a stand-in whose inline styles
    the CSP blocks, a logo as wide as the window: hidden, in a box of the button's own height
    (docs/accounts.md, 6), with our own block behind so the gap does not look empty. All of it goes
    away if Google does not load.

    In Safari, Google puts over the iframe a second div[role=button] that takes the tap and opens its
    window. Hidden, the button is there and does nothing: hence only what does not follow an iframe. */
function GoogleButton({
  clientId,
  onCredential,
}: {
  clientId: string;
  onCredential: (idToken: string, nonce: string) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const latest = useRef(onCredential);
  latest.current = onCredential;
  const [state, setState] = useState<"loading" | "drawn" | "failed">("loading");
  useEffect(() => {
    const container = box.current;
    if (!container) return;
    // "load" does not bubble: the capture phase is what sees Google's iframe arrive.
    const drawn = (event: Event) => event.target instanceof HTMLIFrameElement && setState("drawn");
    container.addEventListener("load", drawn, true);
    renderGoogleButton(container, clientId, (token, nonce) => latest.current(token, nonce)).catch(() => setState("failed"));
    return () => container.removeEventListener("load", drawn, true);
  }, [clientId]);
  if (state === "failed") return null;
  return (
    <div className="relative mt-4">
      {state === "loading" && <Skeleton data-testid="google-loading" aria-hidden className="absolute inset-x-0 top-0 h-10" />}
      <div ref={box} data-testid="google" className="relative flex h-11 justify-center overflow-hidden [&_div[role=button]:not(iframe~*)]:invisible" />
    </div>
  );
}
