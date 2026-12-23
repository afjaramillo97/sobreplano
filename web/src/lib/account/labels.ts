/** The fixed texts of the sign-in window and of the invitations (SPEC 17a). */
import type { PromptReason } from "../events";
import type { AuthFailure } from "./auth";

/** What the advisor gives a day; the API's defaults (settings.py). */
export const ANONYMOUS_QUESTIONS = 10;
export const ACCOUNT_QUESTIONS = 30;

/** The line of the window that says why it opened; null when the person opened it themselves. */
export const REASON_LINES: Record<PromptReason, string | null> = {
  header: null,
  advisor_quota: `Con tu cuenta gratis tienes ${ACCOUNT_QUESTIONS} preguntas al día.`,
  advisor_budget: "Con tu cuenta todavía puedes preguntarle hoy.",
};

/** The invitation in the advisor. */
export const INVITATIONS: Record<Exclude<PromptReason, "header">, { title: string; text: string }> = {
  advisor_quota: {
    // "Desde esta conexión" is literal: several people may share an IP.
    title: `Llegaste a las ${ANONYMOUS_QUESTIONS} preguntas gratis de hoy desde esta conexión.`,
    text: `Crea tu cuenta gratis y sigue ahora: ${ACCOUNT_QUESTIONS} preguntas al día.`,
  },
  advisor_budget: {
    title: "El asesor ya respondió todo lo que podía hoy sin cuenta.",
    text: "Con tu cuenta gratis todavía puedes preguntarle hoy.",
  },
};

export const CONNECTION_TEXT = "No pudimos continuar. Revisa tu conexión y vuelve a intentar.";

/** What the window says about a failure. */
export function failureText(failure: AuthFailure): string {
  switch (failure.kind) {
    case "wait":
      return `Pediste varios códigos. Espera ${failure.seconds} ${failure.seconds === 1 ? "segundo" : "segundos"} y vuelve a intentar.`;
    case "turnstile":
      return "No pudimos comprobar que eres una persona. Vuelve a intentar.";
    case "email":
      return "Escribe un correo como nombre@ejemplo.com.";
    case "code":
      return "El código no es válido o ya venció. Pide uno nuevo.";
    case "connection":
      return CONNECTION_TEXT;
  }
}

/** "Con Google o con un código que enviamos a tu correo." */
export function signInMethodsText(methods: readonly string[]): string {
  const google = methods.includes("google");
  const email = methods.includes("email");
  if (google && email) return "Con Google o con un código que enviamos a tu correo.";
  return google ? "Con tu cuenta de Google." : "Con un código que enviamos a tu correo.";
}

/** "0:59". */
export function countdown(seconds: number): string {
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}
