/**
 * Views and clicks per project (SPEC 16), and invitations to open an account (SPEC 17a): one
 * beacon to POST /events, which adds one to the day's total. It carries the project and the kind, nothing about the person: no cookie, no id.
 *
 * Each (project, kind) goes once per browser session, remembered in sessionStorage, and only
 * from a visible tab. The markup says what counts: data-event on a link or button, inside an
 * element with data-event-project; data-event-view on that element counts the page itself.
 */

export type EventKind = "view" | "site" | "whatsapp" | "tour" | "video" | "plan" | "advisor_link";

const KINDS: readonly string[] = [
  "view",
  "site",
  "whatsapp",
  "tour",
  "video",
  "plan",
  "advisor_link",
] satisfies EventKind[];

/** Why an invitation to open an account was shown (SPEC 17a). */
export type PromptReason =
  | "header"
  | "advisor_quota"
  | "advisor_budget"
  /** Following a project, saving a search, asking for news (SPEC 17b). */
  | "follow"
  | "saved_search"
  | "topic"
  /** Keeping an answer, or the simulation and the profile, in the account (SPEC 17b). */
  | "save_note"
  | "sync";

/** The events already sent in this session, as "slug:kind" or "auth_prompt:reason". */
export const SENT_KEY = "sobreplano.eventos.v1";

/** What sending needs from the browser, so the tests can stand in for it. */
export type Browser = {
  apiUrl: string | undefined;
  storage: Storage | null;
  visible: () => boolean;
  beacon: (url: string, body: Blob) => boolean;
};

// Without sessionStorage (blocked) the page itself remembers, until it is left.
const sentHere = new Set<string>();

function sessionStorageOrNull(): Storage | null {
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

function currentBrowser(): Browser {
  return {
    apiUrl: import.meta.env.PUBLIC_API_URL,
    storage: sessionStorageOrNull(),
    visible: () => document.visibilityState === "visible",
    beacon: (url, body) => navigator.sendBeacon(url, body),
  };
}

function sentBefore(storage: Storage | null): Set<string> {
  try {
    const saved: unknown = JSON.parse(storage?.getItem(SENT_KEY) ?? "[]");
    return new Set(Array.isArray(saved) ? saved.filter((entry) => typeof entry === "string") : []);
  } catch {
    return new Set();
  }
}

/** Counts one event, unless it already was in this session or the tab is hidden. Never throws. */
export function countEvent(project: string, kind: EventKind, browser: Browser = currentBrowser()): boolean {
  return countOnce(`${project}:${kind}`, { project, kind }, browser);
}

/** Counts an invitation to open an account, under the same rules. */
export function countPrompt(reason: PromptReason, browser: Browser = currentBrowser()): boolean {
  // A slug has no underscore, so this key is never a project's.
  return countOnce(`auth_prompt:${reason}`, { site: "auth_prompt", detail: reason }, browser);
}

function countOnce(key: string, event: Record<string, string>, browser: Browser): boolean {
  if (!browser.apiUrl || !browser.visible() || sentHere.has(key)) return false;
  const sent = sentBefore(browser.storage);
  if (sent.has(key)) return false;
  try {
    const body = new Blob([JSON.stringify(event)], { type: "application/json" });
    if (!browser.beacon(`${browser.apiUrl}/events`, body)) return false;
  } catch {
    // Counting must never get in the way of the click.
    return false;
  }
  sentHere.add(key);
  try {
    browser.storage?.setItem(SENT_KEY, JSON.stringify([...sent, key]));
  } catch {
    // Full storage: sentHere still covers this page.
  }
  return true;
}

/** The event a click on this element counts, from the markup; null when it counts none. */
export function eventOf(target: Element): { project: string; kind: EventKind } | null {
  const source = target.closest<HTMLElement>("[data-event]");
  const project = source?.closest<HTMLElement>("[data-event-project]")?.dataset.eventProject;
  const kind = source?.dataset.event;
  if (!project || kind === undefined || !KINDS.includes(kind)) return null;
  return { project, kind: kind as EventKind };
}

/** Counts the page's view, now or when a tab opened in the background is first looked at, and
    its clicks from here on. Call once per page. */
export function initEvents(doc: Document = document): void {
  const viewed = doc.querySelector<HTMLElement>("[data-event-view]")?.dataset.eventProject;
  if (viewed) {
    const count = () => {
      if (doc.visibilityState !== "visible") return;
      doc.removeEventListener("visibilitychange", count);
      countEvent(viewed, "view");
    };
    doc.addEventListener("visibilitychange", count);
    count();
  }
  const onClick = (event: MouseEvent) => {
    // Buttons 0 and 1: a middle click opens the link in another tab. The right one only a menu.
    if (event.button > 1 || !(event.target instanceof Element)) return;
    const clicked = eventOf(event.target);
    if (clicked) countEvent(clicked.project, clicked.kind);
  };
  // Capturing: an island may remove the button it was on (the video facade).
  doc.addEventListener("click", onClick, true);
  doc.addEventListener("auxclick", onClick, true);
}
