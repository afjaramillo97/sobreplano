/**
 * What "Guardar en mi cuenta" and "Guardar esta respuesta" do (SPEC 17b): sign in first if needed,
 * ask for the permission the first time, and let the person choose when the account and the browser
 * hold different things. Nothing goes up without a click. Loaded with import(), so the pages do not
 * carry it.
 */
import type { StoredFinances } from "../finances-store";
import { type StoredProfile, profileForApi } from "../profile-store";
import type { ReferenceRate } from "../reference-rate";
import {
  type AccountClient,
  type AccountFailure,
  accountClient,
  fetchSyncNotice,
  type Note,
  type Notice,
  type Permission,
  type Result,
} from "./api";
import { followingFailure } from "./following";
import { isSeen, type Kept, type KeptKind, markAdvisorAsked, markSeen, sameProfile, sameSimulation } from "./kept";
import { openSignIn } from "./open";
import { lastAnswer } from "./permissions";
import { savedAccount } from "./session";
import {
  profileFrom,
  profileVersions,
  simulationForApi,
  simulationFrom,
  simulationVersions,
  type Versions,
} from "./simulation";

/** The API's limit (domain/account_data.py). */
export const MAX_NOTES = 50;
/** As many as an answer names; the API takes no more. */
const MAX_NOTE_PROJECTS = 6;

let client: AccountClient | null = null;
const api = () => {
  client ??= accountClient();
  return client;
};

/** Something the account can keep one of: how it is read, saved, compared and shown. */
export type Thing<T> = {
  kind: KeptKind;
  /** The title of the window that asks for the permission. */
  question: string;
  read: () => Promise<Result<Kept<T> | null>>;
  save: (value: T) => Promise<Result<Kept<T>>>;
  same: (a: T, b: T) => boolean;
  versions: (kept: Kept<T>, here: T, changedAt: string | null) => Versions;
};

/** The same result with its data turned into what the page uses. */
function mapped<A, B>(result: Result<A>, map: (data: A) => B): Result<B> {
  return result.ok ? { ok: true, data: map(result.data) } : result;
}

export const simulation = (reference: ReferenceRate): Thing<StoredFinances> => ({
  kind: "simulation",
  question: "¿Guardamos tu simulación en tu cuenta?",
  read: async () => mapped(await api().simulation(), (saved) => saved && simulationFrom(saved)),
  save: async (value) => mapped(await api().saveSimulation(simulationForApi(value)), simulationFrom),
  same: sameSimulation,
  versions: (kept, here, changedAt) => simulationVersions(kept, here, changedAt, reference),
});

export const profile = (): Thing<StoredProfile> => ({
  kind: "profile",
  question: "¿Guardamos tu perfil en tu cuenta?",
  read: async () => mapped(await api().profile(), (saved) => saved && profileFrom(saved)),
  save: async (value) => mapped(await api().saveProfile(profileForApi(value)), profileFrom),
  same: sameProfile,
  versions: profileVersions,
});

/** What this browser holds; `changedAt` is null when it does not know when it changed. */
export type Here<T> = { value: T | null; changedAt: string | null };

export type Settled<T> = {
  kept: Kept<T> | null;
  /** Whether this browser has seen the account's version (kept.ts). */
  seen: boolean;
  /** What the page must show instead: the account's, because it was `chosen` or there was nothing. */
  take?: { value: T; chosen: boolean };
};

/**
 * Puts the account and the browser side by side. `look` only reads; `ask` also opens the window of
 * the two versions when they differ and nobody has chosen; `save` signs in first and saves. Null
 * when the account could not be read or nobody signed in: the page stays as it was.
 *
 * `here` is asked after the account answers: the person may have typed meanwhile.
 */
export async function settle<T>(
  thing: Thing<T>,
  here: () => Here<T>,
  mode: "look" | "ask" | "save",
): Promise<Settled<T> | null> {
  const saving = mode === "save";
  if (saving && !savedAccount() && !(await openSignIn({ reason: "sync" }))) return null;
  // The permission is checked before anything is sent: no amount leaves without it.
  const [read, me] = await Promise.all([thing.read(), saving ? api().read() : null]);
  if (!read.ok || (me && !me.ok)) {
    if (saving) await tell(failureText(read.ok ? "unavailable" : read.failure));
    return null;
  }
  const kept = read.data;
  const { value, changedAt } = here();
  const seenNow = (now: Kept<T>) => {
    markSeen(thing.kind, now.savedAt);
    return { kept: now, seen: true };
  };
  if (kept && value === null) return { ...seenNow(kept), take: { value: kept.value, chosen: false } };
  if (kept && value !== null && thing.same(kept.value, value)) return seenNow(kept);
  if (value === null) return { kept, seen: false };

  let save = saving;
  const seen = kept !== null && isSeen(thing.kind, kept.savedAt);
  if (kept && !seen) {
    if (mode === "look") return { kept, seen };
    const { showVersions } = await import("@/components/saved/windows");
    const chosen = await showVersions(thing.versions(kept, value, changedAt));
    if (chosen === null) return { kept, seen };
    if (chosen === "account") return { ...seenNow(kept), take: { value: kept.value, chosen: true } };
    save = true;
  }
  if (!save) return { kept, seen };

  const allowed = !me || lastAnswer(me.data.permissions, "account_sync")?.granted === true;
  let saved = allowed ? await thing.save(value) : null;
  if (!saved || (!saved.ok && saved.failure === "permission")) {
    saved = await askToKeep(thing.question, () => thing.save(value));
    if (!saved) return { kept, seen }; // "Ahora no"
  }
  if (saved.ok) return seenNow(saved.data);
  await tell(failureText(saved.failure));
  return { kept, seen };
}

/** The window of `account_sync`; it saves on "Sí, guardar". Null when the person did not say yes. */
async function askToKeep<T>(title: string, save: () => Promise<Result<T>>): Promise<Result<T> | null> {
  let given = false;
  let saved: Result<T> | null = null;
  const { showPermission } = await import("@/components/saved/windows");
  await showPermission({
    title,
    label: "Aviso de guardar en tu cuenta",
    load: fetchSyncNotice,
    yes: "Sí, guardar",
    answer: async (notice) => {
      // One yes is one record, even if saving fails after it and is tried again.
      given ||= (await api().givePermission("account_sync", notice)).ok;
      if (!given) return false;
      const now = await save();
      if (now.ok) saved = now;
      return now.ok;
    },
  });
  return saved;
}

/** The account's last answer about the advisor using the profile; undefined when it cannot be read. */
export async function advisorAnswer(): Promise<Permission | null | undefined> {
  const me = await api().read();
  return me.ok ? lastAnswer(me.data.permissions, "advisor_profile") : undefined;
}

export const allowAdvisor = (notice: Notice): Promise<Result<Permission>> =>
  api().givePermission("advisor_profile", notice);

export const withdrawAdvisor = (): Promise<Result<undefined>> => api().withdrawPermission("advisor_profile");

/**
 * Asks once, in a browser where the advisor may already use the profile, to say so for the account.
 * "Ahora no" sends nothing: the permission of this browser still counts.
 */
export async function confirmAdvisor(notice: Notice): Promise<Permission | null> {
  markAdvisorAsked();
  let given: Permission | null = null;
  const { showPermission } = await import("@/components/saved/windows");
  await showPermission({
    title: "¿El asesor puede usar tu perfil en todos tus dispositivos?",
    text: "Ya lo autorizaste en este navegador. Confírmalo una vez y valdrá en todos.",
    label: "Aviso de tu perfil de subsidio",
    load: async () => notice,
    yes: "Sí, úsalo",
    answer: async (shown) => {
      const saved = await allowAdvisor(shown);
      if (saved.ok) given = saved.data;
      return saved.ok;
    },
  });
  return given;
}

/** Keeps an answer, signing in first if needed. True once the account has it. */
export async function keepAnswer(answer: { text: string; day: string; projects: readonly string[] }): Promise<boolean> {
  if (!savedAccount() && !(await openSignIn({ reason: "save_note" }))) return false;
  const { text, day, projects } = answer;
  const saved = await api().saveNote({ text, answered_on: day, projects: projects.slice(0, MAX_NOTE_PROJECTS) });
  if (!saved.ok) await tell(failureText(saved.failure));
  return saved.ok;
}

/** The answers the account keeps; empty when they cannot be read. */
export async function keptAnswers(): Promise<Note[]> {
  const notes = await api().notes();
  return notes.ok ? notes.data : [];
}

function failureText(failure: AccountFailure): string {
  if (failure === "full") return `Ya guardas ${MAX_NOTES} respuestas, el máximo. Borra alguna en Guardado.`;
  if (failure === "invalid") return "No pudimos guardarlo. Revisa los datos y vuelve a intentar.";
  return followingFailure(failure);
}

async function tell(text: string): Promise<void> {
  const { showMessage } = await import("@/components/follow/windows");
  showMessage(text);
}
