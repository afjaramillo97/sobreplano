/**
 * What the hearts, "Guardar esta búsqueda" and "Avísame" do (SPEC 17b): sign in first if needed,
 * do what the person asked without a second click, and ask about the emails the first time.
 * The buttons load it with import() on the click, so the pages do not carry it.
 */
import { type AccountClient, type AccountFailure, accountClient, type AlertChoices, type Alerts } from "./api";
import { follows } from "./follows";
import { CONNECTION_TEXT } from "./labels";
import { openSignIn } from "./open";
import { savedAccount } from "./session";

export type Topic = "subsidy" | "wage";
export type FollowedProject = { slug: string; name: string };

/** The API's limits (domain/alerts.py). */
export const MAX_FOLLOWED = 50;
export const MAX_SEARCHES = 10;

let client: AccountClient | null = null;
const api = () => {
  client ??= accountClient();
  return client;
};

/** What the page says when following, saving or choosing failed. */
export function followingFailure(failure: AccountFailure): string {
  if (failure === "full") return `Ya sigues ${MAX_FOLLOWED} proyectos, el máximo. Deja de seguir alguno en Mi cuenta.`;
  if (failure === "limit") return "Hiciste muchas solicitudes seguidas. Espera un minuto y vuelve a intentar.";
  if (failure === "signed-out" || failure === "no-account") return "Tu sesión terminó. Ingresa otra vez.";
  return CONNECTION_TEXT;
}

/** The sentence of the sign-in window over a heart. */
export function followLine(projects: readonly FollowedProject[]): string {
  const [only] = projects;
  return projects.length === 1 && only
    ? `Guarda ${only.name} y te avisamos si cambia su precio.`
    : `Guarda estos ${projects.length} proyectos y te avisamos si cambia su precio.`;
}

/** The question about the emails after following. */
export function followQuestion(projects: readonly FollowedProject[]): string {
  const [only] = projects;
  return projects.length === 1 && only
    ? `¿Te avisamos por correo si ${only.name} cambia de precio o se vende?`
    : "¿Te avisamos por correo si estos proyectos cambian de precio o se venden?";
}

async function signedIn(options: Parameters<typeof openSignIn>[0]): Promise<boolean> {
  return savedAccount() !== null || (await openSignIn(options)) !== null;
}

/** Follows them, asking to sign in first; whoever closes that window follows nothing. */
export async function followProjects(projects: readonly FollowedProject[]): Promise<void> {
  if (!(await signedIn({ reason: "follow", line: followLine(projects) }))) return;
  for (const { slug } of projects) {
    const followed = await follows.set(slug, true);
    if (!followed.ok) return tell(followingFailure(followed.failure));
  }
  await askOnce({
    title: followQuestion(projects),
    done: projects.length === 1 ? `Ya sigues a ${projects[0]?.name}` : `Ya sigues estos ${projects.length} proyectos`,
    turnOn: { projects: true },
    decline: "Solo guardarlo",
  });
}

export async function unfollowProject({ slug }: FollowedProject): Promise<void> {
  const unfollowed = await follows.set(slug, false);
  if (!unfollowed.ok) await tell(followingFailure(unfollowed.failure));
}

/** Signs in if needed; then the window that names the search opens. True once it was saved. */
export async function saveSearch(search: { name: string; filters: Parameters<AccountClient["saveSearch"]>[1]; chips: string[] }) {
  if (!(await signedIn({ reason: "saved_search" }))) return false;
  const { showSaveSearch } = await import("@/components/follow/windows");
  const saved = await showSaveSearch({ ...search, save: (name) => api().saveSearch(name, search.filters) });
  if (!saved) return false;
  await askOnce({
    title: `¿Te avisamos por correo cuando un proyecto nuevo cumpla “${saved.name}”?`,
    done: "Guardamos tu búsqueda",
    turnOn: { searches: true },
    decline: "Solo guardarla",
  });
  return true;
}

const TOPIC_LINES: Record<Topic, string> = {
  subsidy: "Te avisamos por correo cuando abra o cambie un subsidio de vivienda.",
  wage: "Te avisamos por correo cómo cambian el tope VIS y el subsidio con el nuevo salario mínimo.",
};
const TOPIC_QUESTIONS: Record<Topic, string> = {
  subsidy: "¿Te avisamos por correo cuando abra o cambie un subsidio de vivienda?",
  wage: "¿Te avisamos por correo qué cambia con el nuevo salario mínimo?",
};

/** Turns on the news of a topic. True once the person will get them. */
export async function askForTopic(topic: Topic): Promise<boolean> {
  if (!(await signedIn({ reason: "topic", line: TOPIC_LINES[topic] }))) return false;
  const alerts = await api().alerts();
  if (!alerts.ok) {
    await tell(followingFailure(alerts.failure));
    return false;
  }
  if (alerts.data.permission !== "granted") {
    // Asking for the news is asking again, whatever was answered before.
    return ask({ title: TOPIC_QUESTIONS[topic], turnOn: { [topic]: true }, decline: null }, alerts.data);
  }
  const saved = await api().saveAlerts({ ...alerts.data, [topic]: true });
  if (!saved.ok) await tell(followingFailure(saved.failure));
  return saved.ok;
}

export type AlertQuestion = {
  title: string;
  /** What was just done, said on a phone, where the window covers the page. */
  done?: string;
  turnOn: Partial<AlertChoices>;
  /** The button that says no, for good; null when closing the window is the only no. */
  decline: "Solo guardarlo" | "Solo guardarla" | null;
};

// Who was already asked on this page. Closing the window is no answer, so another page asks.
let asked: string | null = null;

/** Asks about the emails unless the account has already answered, either way. */
async function askOnce(question: AlertQuestion): Promise<void> {
  const account = savedAccount()?.id ?? null;
  if (account === null || asked === account) return;
  const alerts = await api().alerts();
  if (!alerts.ok) return; // what was asked for is done; the question can wait
  asked = account;
  if (alerts.data.permission === "none") await ask(question, alerts.data);
}

async function ask(question: AlertQuestion, now: Alerts): Promise<boolean> {
  const { showAlertQuestion } = await import("@/components/follow/windows");
  return showAlertQuestion({
    ...question,
    answer: (granted, notice) =>
      api().saveAlerts(granted ? { ...now, ...question.turnOn } : now, { answer: { granted, notice } }),
  });
}

async function tell(text: string): Promise<void> {
  const { showMessage } = await import("@/components/follow/windows");
  showMessage(text);
}
