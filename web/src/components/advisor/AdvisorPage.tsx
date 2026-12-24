// The advisor page (SPEC 11c), after the kit's Message screen: the conversations on the left,
// the thread in the middle and the project in context on the right. Below 1024 px the thread
// takes the screen and the other two open as sheets (Message and Message - Details, mobile).
//
// One island (client:load). Its server render is the empty state; in the browser it reads the
// stored conversations and the URL (?c=thread, ?proyecto=slug), sends one question at a time
// and turns every failure into the text and action of §6.
//
// The subsidy profile (SPEC 15b) lives here too: it goes with a question only while the last
// local record is a "yes" to the notice of this build, the person has not turned it off for
// the conversation, and the server has not answered consent_missing since. With an account, its
// last answer decides, and the profile may be the one it keeps (SPEC 17b).
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import Icon from "@/components/Icon";
import { Button, buttonVariants } from "@/components/ui/button";
import { useKept } from "@/components/saved/useKept";
import { Sheet } from "@/components/ui/sheet";
import type { Permission } from "@/lib/account/api";
import { ACCOUNT_DATA_ENABLED, ACCOUNTS_ENABLED } from "@/lib/account/config";
import { sameProfile, wasAdvisorAsked } from "@/lib/account/kept";
import { INVITATIONS } from "@/lib/account/labels";
import { openSignIn } from "@/lib/account/open";
import { accessToken, onAccountChange, savedAccount } from "@/lib/account/session";
import { errorView, invitationFor, remainingLabel, type Viewer } from "@/lib/advisor/labels";
import { linkPolicy } from "@/lib/advisor/links";
import {
  type AdvisorStore,
  appendMessage,
  browserStorage,
  clearStore,
  closeConversation,
  EMPTY_STORE,
  findConversation,
  newConversation,
  readStore,
  setKeepHistory,
  type StoredConversation,
  type StoredMessage,
  upsertConversation,
  writeStore,
} from "@/lib/advisor/store";
import { STORAGE_TEXTS } from "@/lib/advisor/labels";
import { AdvisorClient, type AdvisorError } from "@/lib/advisor/stream";
import { suggestionsFor } from "@/lib/advisor/suggestions";
import { TurnstileTokens } from "@/lib/advisor/turnstile";
import { conversationProjects, knownProjects, unansweredQuestion } from "@/lib/advisor/view";
import { fetchMinimumWage, postConsent } from "@/lib/advisor/consents";
import { countPrompt, type PromptReason } from "@/lib/events";
import { localStorageOrNull } from "@/lib/browser-storage";
import { readFinances } from "@/lib/finances-store";
import {
  addRecord,
  type ConsentRecord,
  EMPTY_PRIVACY,
  exportData,
  isAuthorized,
  needsNewPermission,
  readPrivacy,
  type StoredPrivacy,
  withSubject,
  writePrivacy,
} from "@/lib/privacy-store";
import {
  clearProfile,
  type IncomeBracket,
  profileForApi,
  profileUpdatedAt,
  readProfile,
  type StoredProfile,
  suggestBracket,
  writeProfile,
} from "@/lib/profile-store";
import type { SearchItem } from "@/lib/search";
import { cn } from "@/lib/utils";
import { Switch } from "@/components/ui/switch";
import { Composer } from "./Composer";
import { ConversationList } from "./ConversationList";
import { ProjectPanel } from "./ProjectPanel";
import type { StepView } from "./StepTrace";
import { Suggestions } from "./Suggestions";
import { MyProfile, ProfileConsent, type ProfileNotice } from "./SubsidyProfile";
import { Thread } from "./Thread";

/** The legal texts of the build (SPEC 15b), read from legal/ by the page. */
export type PrivacyTexts = {
  notice: ProfileNotice;
  policyVersion: number;
  /** The line under the message box (legal/notices/advisor_chat), as HTML. */
  chatNoticeHtml: string;
};

type Props = {
  /** The catalog of the build: the cards, the panel and the project in context come from it. */
  items: SearchItem[];
  /** Hosts of the developers' sites, the only external links an answer may keep. */
  allowedHosts: string[];
  /** Which project each page of a developer's site is about (projectPages). */
  pages: Record<string, string>;
  privacy: PrivacyTexts;
};

type ProfileSheet = "consent" | "profile" | null;

type Pending = { question: string; steps: StepView[] };
type Failure = { error: AdvisorError; question: string; at: Date };

/** The errors that signing in, or signing out, may solve. */
const QUOTA_ERRORS: ReadonlySet<AdvisorError["kind"]> = new Set([
  "rate-day",
  "budget",
  "reserved-budget",
  "signed-out",
]);

/** The session of a finished account; anyone else asks without one (SPEC 17a). */
const session = (renew: boolean) => (savedAccount() ? accessToken(renew) : null);

/** The code of what the account keeps, only for who is signed in (SPEC 17b). */
const loadKeeping = () => import("@/lib/account/keeping");
const signedIn = () => ACCOUNT_DATA_ENABLED && savedAccount() !== null;

/** An answer of the account, as the browser keeps its own. */
const recordOf = (answer: Permission): ConsentRecord => ({
  id: answer.id,
  at: answer.created_at,
  version: answer.purpose_version,
  granted: answer.granted,
});

/** The API the browser talks to; the page says so when it is missing instead of failing. */
const API_URL = import.meta.env.PUBLIC_API_URL as string | undefined;
/** Without it (local development against the API) messages go without a Turnstile token. */
const TURNSTILE_SITE_KEY = import.meta.env.PUBLIC_TURNSTILE_SITE_KEY as string | undefined;

export default function AdvisorPage({ items, allowedHosts, pages, privacy: texts }: Props) {
  const catalog = useMemo(() => new Map(items.map((item) => [item.slug, item])), [items]);
  const policy = useMemo(() => linkPolicy(allowedHosts, pages), [allowedHosts, pages]);
  // Turnstile renders here, empty unless a challenge needs a click (SPEC 12 §4).
  const turnstileRef = useRef<HTMLDivElement>(null);
  // One fresh token per POST: every message and every consent event.
  const tokenSource = useMemo(() => {
    if (!API_URL || !TURNSTILE_SITE_KEY) return null;
    const tokens = new TurnstileTokens(TURNSTILE_SITE_KEY, () => turnstileRef.current);
    return () => tokens.token();
  }, []);
  const client = useMemo(
    () => (API_URL ? new AdvisorClient(API_URL, undefined, tokenSource, ACCOUNTS_ENABLED ? session : null) : null),
    [tokenSource],
  );
  const noticeVersion = texts.notice.version;

  const [ready, setReady] = useState(false);
  const storage = useRef<Storage | null>(null);
  const [store, setStore] = useState<AdvisorStore>(EMPTY_STORE);
  const [persistent, setPersistent] = useState(true);
  const [activeId, setActiveId] = useState<string | null>(null);
  // The project of a new conversation; a stored one carries its own.
  const [contextSlug, setContextSlug] = useState<string | null>(null);
  const [pending, setPending] = useState<Pending | null>(null);
  const [failure, setFailure] = useState<Failure | null>(null);
  const [secondsLeft, setSecondsLeft] = useState(0);
  const [remaining, setRemaining] = useState<number | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [viewer, setViewer] = useState<Viewer>(ACCOUNTS_ENABLED ? "anonymous" : "accounts-off");
  const [draft, setDraft] = useState("");
  const [listOpen, setListOpen] = useState(false);
  const [panelOpen, setPanelOpen] = useState(false);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  // The store as of the last render, for the handlers that run after an await.
  const storeRef = useRef(store);
  storeRef.current = store;

  // The subsidy profile and its permission, both only in this browser (SPEC 15b).
  const privacyStorage = useRef<Storage | null>(null);
  const [privacy, setPrivacy] = useState<StoredPrivacy>(EMPTY_PRIVACY);
  const [profile, setProfile] = useState<StoredProfile | null>(null);
  const [sheet, setSheet] = useState<ProfileSheet>(null);
  const [minimumWage, setMinimumWage] = useState<number | null>(null);
  const [suggestion, setSuggestion] = useState<IncomeBracket | null>(null);
  // The server answered consent_missing: the profile stops going until a new permission.
  const [refused, setRefused] = useState(false);
  // "Responder sin mi perfil", for the open conversation only.
  const [withoutProfile, setWithoutProfile] = useState(false);
  // The account's last answer; null without a session or when it has never said (SPEC 17b).
  const [answer, setAnswer] = useState<Permission | null>(null);
  const current = answer?.purpose_version === noticeVersion;
  const authorized = answer ? answer.granted && current : isAuthorized(privacy, noticeVersion);
  const outdated = answer ? answer.granted && !current : needsNewPermission(privacy, noticeVersion);
  const profileOn = authorized && profile !== null && !refused;
  // The values send() reads after its awaits.
  const outgoing = useRef<{ profile: StoredProfile; subject: string | null } | null>(null);
  outgoing.current =
    profileOn && !withoutProfile && (answer || privacy.subjectRef)
      ? { profile, subject: answer ? null : privacy.subjectRef }
      : null;
  // Bumped when the account's profile takes the place of the one in the form.
  const [profileKey, setProfileKey] = useState(0);
  const kept = useKept({
    thing: (keeping) => keeping.profile(),
    same: sameProfile,
    value: profile,
    changedAt: () => profileUpdatedAt(privacyStorage.current),
    take: (saved, chosen) => {
      if (saved && chosen) writeProfile(privacyStorage.current, saved);
      setProfile(saved ?? readProfile(privacyStorage.current));
      setProfileKey((key) => key + 1);
    },
    asks: false, // not over a conversation: when "Mi perfil" opens
  });

  const active = activeId ? findConversation(store, activeId) : null;
  const projectSlug = active ? active.projectSlug : contextSlug;
  const project = projectSlug ? (catalog.get(projectSlug) ?? null) : null;
  const messages = active?.messages ?? [];
  const mentioned = knownProjects(conversationProjects(messages), catalog);
  const busy = pending !== null;
  const blocked = busy || secondsLeft > 0 || client === null;

  // Read the stored conversations and the URL once, in the browser.
  useEffect(() => {
    storage.current = browserStorage();
    const read = readStore(storage.current, new Date());
    setStore(read);
    // Saving at once makes the 7-day deletion stick.
    setPersistent(writeStore(storage.current, read));
    const params = new URLSearchParams(window.location.search);
    const id = params.get("c");
    const slug = params.get("proyecto");
    if (id && findConversation(read, id)) setActiveId(id);
    else if (slug && catalog.has(slug)) setContextSlug(slug);
    privacyStorage.current = localStorageOrNull();
    setPrivacy(readPrivacy(privacyStorage.current));
    setProfile(readProfile(privacyStorage.current));
    // The footer's "Mi perfil" link.
    if (window.location.hash === "#mi-perfil") setSheet("profile");
    setReady(true);
    inputRef.current?.focus();
  }, [catalog]);

  // Another account, or none: what was left today and the limits reached belonged to the other.
  useEffect(() => {
    if (!ACCOUNTS_ENABLED) return;
    let id: string | null = savedAccount()?.id ?? null;
    setViewer(id ? "account" : "anonymous");
    return onAccountChange(() => {
      const now = savedAccount()?.id ?? null;
      if (now === id) return;
      id = now;
      setViewer(now ? "account" : "anonymous");
      setRemaining(null);
      // The question stays in the box: the person sends it.
      setFailure((failed) => (now && failed && QUOTA_ERRORS.has(failed.error.kind) ? null : failed));
    });
  }, []);

  // What the account answered about the profile; who only said so in this browser is asked once.
  useEffect(() => {
    if (viewer !== "account" || !ACCOUNT_DATA_ENABLED) return setAnswer(null);
    let mine = true;
    const read = async () => {
      const keeping = await loadKeeping();
      const said = await keeping.advisorAnswer();
      if (!mine || said === undefined) return;
      setAnswer(said);
      const local = localStorageOrNull();
      const here = isAuthorized(readPrivacy(local), noticeVersion) && readProfile(local) !== null;
      if (said || !here || wasAdvisorAsked()) return;
      const given = await keeping.confirmAdvisor({ ...texts.notice, policyVersion: texts.policyVersion });
      if (mine && given) setAnswer(given);
    };
    void read().catch(() => null); // its code did not load: this browser's permission still counts
    return () => {
      mine = false;
    };
  }, [viewer, noticeVersion, texts]);

  // The footer's "Mi perfil" on this same page changes only the hash.
  useEffect(() => {
    const onHash = () => {
      if (window.location.hash === "#mi-perfil") setSheet("profile");
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  // The brackets in pesos and the calculator's suggestion, once a profile screen opens.
  useEffect(() => {
    if (sheet === null || minimumWage !== null || !API_URL) return;
    const year = new Date().getFullYear();
    void fetchMinimumWage(API_URL, year).then((wage) => {
      setMinimumWage(wage);
      const income = readFinances(privacyStorage.current)?.incomeCop ?? null;
      if (wage && income) setSuggestion(suggestBracket(income, wage));
    });
  }, [sheet, minimumWage]);

  // Two different profiles, and nobody has chosen: it is asked where the profile is.
  const undecided = kept.status === "unsaved" ? kept.savedAt : null;
  useEffect(() => {
    if (sheet === "profile" && undecided) void kept.ask();
    // Once each time it opens, not after "Decidir después".
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sheet, undecided]);

  const savePrivacy = useCallback((next: StoredPrivacy) => {
    setPrivacy(next);
    writePrivacy(privacyStorage.current, next);
  }, []);

  /** Pantalla 2: record the permission, then keep the profile; false when it could not. */
  const authorize = async (chosen: StoredProfile): Promise<boolean> => {
    if (!API_URL) return false;
    const accept = () => {
      writeProfile(privacyStorage.current, chosen);
      setProfile(chosen);
      setProfileKey((key) => key + 1);
      setRefused(false);
      setSheet("profile");
      return true;
    };
    if (signedIn()) {
      // In the account's name: it holds on every device.
      const keeping = await loadKeeping().catch(() => null);
      const given = await keeping?.allowAdvisor({ ...texts.notice, policyVersion: texts.policyVersion });
      if (!given?.ok) return false;
      setAnswer(given.data);
      return accept();
    }
    const withId = withSubject(privacy);
    savePrivacy(withId);
    const recorded = await postConsent(
      API_URL,
      {
        subjectRef: withId.subjectRef as string,
        noticeVersion,
        noticeHash: texts.notice.hash,
        policyVersion: texts.policyVersion,
        granted: true,
        ageConfirmed: true,
      },
      tokenSource,
    );
    if (!recorded.ok) return false;
    savePrivacy(addRecord(withId, { id: recorded.id, at: recorded.createdAt, version: noticeVersion, granted: true }));
    return accept();
  };

  /** "Retirar autorización": the profile goes first, then the event; false if it was not recorded. */
  const withdraw = async (): Promise<boolean> => {
    clearProfile(privacyStorage.current);
    setProfile(null);
    if (answer?.granted) {
      const keeping = await loadKeeping().catch(() => null);
      if (!(await keeping?.withdrawAdvisor())?.ok) return false;
      setAnswer({ ...answer, granted: false, created_at: new Date().toISOString() });
      // This browser's own yes would count again after signing out: it goes too.
      if (!isAuthorized(privacy, noticeVersion)) return true;
    }
    if (!API_URL || !privacy.subjectRef) return false;
    const recorded = await postConsent(
      API_URL,
      {
        subjectRef: privacy.subjectRef,
        noticeVersion,
        noticeHash: texts.notice.hash,
        policyVersion: texts.policyVersion,
        granted: false,
        ageConfirmed: false,
      },
      tokenSource,
    );
    if (!recorded.ok) return false;
    savePrivacy(addRecord(privacy, { id: recorded.id, at: recorded.createdAt, version: noticeVersion, granted: false }));
    return true;
  };

  const download = () => {
    const blob = new Blob([exportData(privacy, profile, new Date())], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "sobreplano-mis-datos.json";
    link.click();
    URL.revokeObjectURL(url);
  };

  const closeSheet = (open: boolean) => {
    if (open) return;
    // Closed without both boxes: the notice does not open by itself again (pantalla 1).
    if (sheet === "consent" && !authorized) {
      savePrivacy({ ...privacy, promptDismissed: true });
    }
    setSheet(null);
  };

  // The URL follows the open conversation, so a reload or a shared link brings it back.
  useEffect(() => {
    if (!ready) return;
    const params = new URLSearchParams();
    if (activeId) params.set("c", activeId);
    else if (contextSlug) params.set("proyecto", contextSlug);
    const query = params.toString();
    window.history.replaceState(null, "", query ? `?${query}` : window.location.pathname);
  }, [ready, activeId, contextSlug]);

  // The newest message stays in view; the empty state starts at its title.
  useEffect(() => {
    const element = scrollRef.current;
    if (element && (messages.length > 0 || pending)) element.scrollTop = element.scrollHeight;
  }, [messages.length, pending, failure]);

  // The per-minute limit counts down; at zero the send button comes back by itself.
  useEffect(() => {
    if (failure?.error.kind !== "rate-minute") return;
    const until = failure.at.getTime() + failure.error.retryAfterSeconds * 1000;
    const tick = () => {
      const left = Math.max(0, Math.ceil((until - Date.now()) / 1000));
      setSecondsLeft(left);
      if (left === 0) setFailure(null);
    };
    tick();
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, [failure]);

  const save = useCallback((next: AdvisorStore) => {
    storeRef.current = next;
    setStore(next);
    if (!writeStore(storage.current, next)) setPersistent(false);
  }, []);

  /** Store the conversation first in the list, telling when the oldest one had to go. */
  const saveConversation = useCallback(
    (conversation: StoredConversation) => {
      const { store: next, dropped } = upsertConversation(storeRef.current, conversation);
      save(next);
      if (dropped) setNotice(STORAGE_TEXTS.dropped);
    },
    [save],
  );

  const send = useCallback(
    async (question: string, conversation: StoredConversation | null, slug: string | null) => {
      if (!client || client.busy) return;
      const asked: StoredMessage = { role: "user", text: question, at: new Date().toISOString() };
      // In a stored conversation the question is kept before the answer: if the tab closes
      // mid-turn, the page shows it unanswered and offers to ask it again.
      let current = conversation ? appendMessage(conversation, asked) : null;
      if (current) saveConversation(current);
      setPending({ question, steps: [] });
      setFailure(null);
      setNotice(null);
      setDraft("");

      const sent = outgoing.current;
      const result = await client.send({
        message: question,
        threadId: conversation?.id ?? null,
        profile: sent ? { profile: profileForApi(sent.profile), subject: sent.subject } : null,
        onStep: (step) =>
          setPending((now) => {
            if (!now) return now;
            if (step.phase === "start") {
              return { ...now, steps: [...now.steps, { tool: step.tool, done: false }] };
            }
            const index = now.steps.findIndex((s) => s.tool === step.tool && !s.done);
            if (index === -1) return now;
            const steps = now.steps.map((s, i) => (i === index ? { ...s, done: true } : s));
            return { ...now, steps };
          }),
      });
      setPending(null);

      if (result.ok) {
        const { answer } = result;
        const reply: StoredMessage = {
          role: "advisor",
          text: answer.reply,
          tools: answer.toolsUsed,
          projects: answer.projects,
          at: new Date().toISOString(),
          ...(sent && answer.profileStatus === "used"
            ? { usedProfile: { incomeBracket: sent.profile.incomeBracket, caja: sent.profile.caja } }
            : {}),
        };
        if (sent && answer.profileStatus === "consent_missing") {
          // The server has no permission in force: ask again, unless the person declined.
          setRefused(true);
          if (!readPrivacy(privacyStorage.current).promptDismissed) setSheet("consent");
        }
        current = current
          ? appendMessage(current, reply)
          : newConversation(answer.threadId, [asked, reply], slug);
        saveConversation(current);
        setActiveId(current.id);
        setRemaining(answer.remainingToday);
        inputRef.current?.focus();
        return;
      }

      const { error } = result;
      if (error.kind === "busy") return;
      // The question did not get an answer: it leaves the conversation and waits elsewhere.
      if (current) {
        current = { ...current, messages: current.messages.slice(0, -1) };
        saveConversation(current);
      }
      if (error.kind === "gone" || error.kind === "full") {
        save(closeConversation(storeRef.current, conversation?.id ?? ""));
      }
      const failed = { error, question, at: new Date() };
      if (error.kind === "gone") {
        // The server forgot the conversation: the question goes on in a new one by itself.
        // send() clears the alert before its first await, so the alert is set after it.
        setActiveId(null);
        setContextSlug(slug);
        void send(question, null, slug);
        setFailure(failed);
        return;
      }
      setFailure(failed);
      if (error.kind === "rate-minute" || QUOTA_ERRORS.has(error.kind)) {
        setDraft(question); // nothing was asked: the question waits in the box
      }
      inputRef.current?.focus();
    },
    [client, save, saveConversation],
  );

  const ask = (question: string) => {
    const text = question.trim();
    if (!text || blocked) return;
    const writable = active && !active.closed ? active : null;
    void send(text, writable, writable ? writable.projectSlug : projectSlug);
  };

  const startNew = (keepProject: boolean, question = "") => {
    setWithoutProfile(false);
    setActiveId(null);
    setContextSlug(keepProject ? projectSlug : null);
    setFailure(null);
    setNotice(null);
    setDraft(question);
    setListOpen(false);
    inputRef.current?.focus();
  };

  const select = (id: string) => {
    setWithoutProfile(false);
    setActiveId(id);
    setFailure(null);
    setNotice(null);
    setListOpen(false);
    inputRef.current?.focus();
  };

  const retryUnanswered = (question: string) => {
    if (!active || blocked) return;
    // Drop the unanswered question; send() writes it again with its answer.
    const trimmed = { ...active, messages: active.messages.slice(0, -1) };
    saveConversation(trimmed);
    void send(question, trimmed.closed ? null : trimmed, trimmed.projectSlug);
  };

  const invitation = busy ? null : invitationFor(viewer, failure?.error ?? null, remaining);
  const view = failure && !invitation ? errorView(failure.error, failure.at, secondsLeft, viewer) : null;
  useEffect(() => {
    if (invitation) countPrompt(invitation);
  }, [invitation]);
  const signIn = async (reason: PromptReason) => {
    // The button that opened the window goes away once signed in, so the focus goes to the box.
    if (await openSignIn({ reason })) inputRef.current?.focus();
  };
  const unanswered = !busy && !failure ? unansweredQuestion(active) : null;
  const suggestions = suggestionsFor(project);
  const empty = messages.length === 0 && !pending;
  // While a question runs it shows as pending; in a stored conversation it is already saved
  // as the last message (for a closed tab), so the thread leaves that copy out.
  const shownMessages =
    pending && messages.at(-1)?.role === "user" && messages.at(-1)?.text === pending.question
      ? messages.slice(0, -1)
      : messages;

  const list = (heading: boolean) => (
    <ConversationList
      heading={heading}
      conversations={store.conversations}
      activeId={activeId}
      catalog={catalog}
      now={new Date()}
      onSelect={select}
      onNew={() => startNew(false)}
      keepHistory={store.keepHistory}
      onKeepHistory={(keep) => save(setKeepHistory(storeRef.current, keep))}
      onClear={() => {
        clearStore(storage.current);
        storeRef.current = { ...EMPTY_STORE, keepHistory: store.keepHistory };
        setStore(storeRef.current);
        writeStore(storage.current, storeRef.current);
        startNew(false);
      }}
      persistent={persistent}
    />
  );
  const panel = (
    <ProjectPanel
      project={project}
      mentioned={mentioned}
      onClose={
        project && !active
          ? () => {
              setContextSlug(null);
              setPanelOpen(false);
            }
          : undefined
      }
    />
  );

  return (
    // As wide as the kit's 1440 px screen, wider than the site's container: the thread needs
    // the room between the list and the panel.
    <div className="mx-auto grid h-[calc(100dvh-var(--size-nav-mobile))] w-full max-w-[1440px] grid-cols-1 gap-6 px-4 py-4 sm:px-6 md:h-[calc(100dvh-var(--size-nav))] lg:grid-cols-[280px_minmax(0,1fr)_280px] lg:py-6 xl:grid-cols-[351px_minmax(0,1fr)_323px]">
      <h1 className="sr-only">Asesor de Sobreplano</h1>

      <aside aria-label="Tus conversaciones" className="hidden min-h-0 lg:block">
        {list(true)}
      </aside>

      <section
        aria-label={active ? active.title : "Nueva consulta"}
        className="flex min-h-0 flex-col gap-4 rounded-lg bg-bg-subtle p-3 sm:p-6"
      >
        <div className="flex h-(--size-control-md) shrink-0 items-center justify-between gap-3 rounded-md border-(length:--border-width-default) border-border-input bg-bg-surface px-4 sm:px-6">
          <p className="min-w-0 truncate text-body-sm font-bold text-text-primary">
            {active ? active.title : "Nueva consulta"}
          </p>
          <div className="flex shrink-0 items-center gap-1 lg:hidden">
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              onClick={() => setListOpen(true)}
              aria-label="Tus conversaciones"
              title="Tus conversaciones"
            >
              <Icon name="unordered-list-outline" size={20} />
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              onClick={() => setPanelOpen(true)}
              aria-label={project ? `Proyecto: ${project.name}` : "Proyectos en esta conversación"}
              title={project ? project.name : "Proyectos"}
            >
              <Icon name="properties-outline" size={20} />
            </Button>
          </div>
        </div>

        <div
          ref={scrollRef}
          // A conversation of plain text has nothing to focus: without this a keyboard cannot scroll it.
          tabIndex={empty ? undefined : 0}
          className="flex min-h-0 flex-1 flex-col gap-6 overflow-y-auto rounded-md px-1 py-2 outline-hidden focus-visible:outline-2 focus-visible:outline-solid focus-visible:outline-ring"
        >
          {empty ? (
            <Suggestions
              projectName={project?.name ?? null}
              questions={suggestions}
              onPick={ask}
              disabled={blocked}
            />
          ) : (
            <Thread messages={shownMessages} pending={pending} catalog={catalog} policy={policy} />
          )}
          {active?.closed && !failure && (
            <div className="flex flex-col items-start gap-3 rounded-md border-(length:--border-width-default) border-border-input bg-bg-surface p-4">
              <p className="text-body-sm text-text-primary">
                Esta conversación ya no recibe preguntas. Puedes leerla o seguir en una nueva.
              </p>
              <Button type="button" size="sm" onClick={() => startNew(true)}>
                Nueva consulta
              </Button>
            </div>
          )}
          {unanswered && (
            <div className="flex flex-col items-start gap-3 rounded-md border-(length:--border-width-default) border-border-input bg-bg-surface p-4">
              <p className="text-body-sm text-text-primary">Esta pregunta quedó sin respuesta.</p>
              <Button type="button" size="sm" variant="soft" onClick={() => retryUnanswered(unanswered)} disabled={blocked}>
                Preguntar de nuevo
              </Button>
            </div>
          )}
        </div>

        <div className="flex shrink-0 flex-col gap-3">
          {invitation && (
            <div
              role={failure ? "alert" : "status"}
              className="flex flex-col items-start gap-3 rounded-md border-(length:--border-width-default) border-border-input bg-bg-surface p-4"
            >
              <div className="flex flex-col gap-1">
                <p className="text-body-sm font-bold text-text-primary">{INVITATIONS[invitation].title}</p>
                <p className="text-body-sm text-text-secondary">{INVITATIONS[invitation].text}</p>
              </div>
              <div className="flex flex-wrap gap-2">
                <Button type="button" size="sm" onClick={() => void signIn(invitation)}>
                  Crear cuenta o ingresar
                </Button>
                <a href="/proyectos/" className={cn(buttonVariants({ size: "sm", variant: "soft" }))}>
                  Seguir con la búsqueda
                </a>
              </div>
            </div>
          )}
          {view && view.text && failure && (
            <div
              role="alert"
              className="flex flex-col items-start gap-3 rounded-md border-(length:--border-width-default) border-border-input bg-bg-surface p-4"
            >
              <p className="text-body-sm font-bold text-text-primary">{view.text}</p>
              {view.note && <p className="text-body-sm text-text-secondary">{view.note}</p>}
              {view.action === "retry" && (
                <Button type="button" size="sm" onClick={() => ask(failure.question)} disabled={blocked}>
                  Reintentar
                </Button>
              )}
              {/* The day's limit and the budget: the search and the calculator still work. */}
              {view.action === "search" && (
                <div className="flex flex-wrap gap-2">
                  <a href="/proyectos/" className={buttonVariants({ size: "sm", variant: "soft" })}>
                    Seguir con la búsqueda
                  </a>
                  <a href="/calculadora/" className={buttonVariants({ size: "sm", variant: "soft" })}>
                    Probar la calculadora
                  </a>
                </div>
              )}
              {view.action === "sign-in" && (
                <Button type="button" size="sm" onClick={() => void signIn("header")}>
                  Ingresar
                </Button>
              )}
              {view.action === "new-conversation" && (
                <Button type="button" size="sm" onClick={() => startNew(true, failure.question)}>
                  Nueva consulta
                </Button>
              )}
            </div>
          )}
          {notice && (
            <p role="status" className="text-body-sm text-text-secondary">
              {notice}
            </p>
          )}
          {client === null && (
            <p role="alert" className="text-body-sm font-bold text-text-primary">
              El asesor no está disponible en esta versión del sitio.
            </p>
          )}
          <div ref={turnstileRef} className="empty:hidden" />
          {outdated && (
            <div className="flex flex-col items-start gap-3 rounded-md border-(length:--border-width-default) border-border-input bg-bg-surface p-4">
              <p className="text-body-sm text-text-primary">
                Actualizamos el aviso de tu perfil de subsidio. No lo enviamos con tus preguntas hasta
                que lo vuelvas a autorizar.
              </p>
              <Button type="button" size="sm" variant="soft" onClick={() => setSheet("consent")}>
                Revisar el aviso
              </Button>
            </div>
          )}
          <Composer
            noticeHtml={texts.chatNoticeHtml}
            value={draft}
            onChange={setDraft}
            onSubmit={() => ask(draft)}
            disabled={blocked || (active?.closed ?? false)}
            remaining={remainingLabel(remaining)}
            inputRef={inputRef}
          />
          {/* After the box: the suggestions stay just before it for the keyboard. */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            {profileOn ? (
              <>
                <label className="flex items-center gap-2 text-body-sm text-text-secondary">
                  <Switch
                    checked={withoutProfile}
                    onCheckedChange={setWithoutProfile}
                    aria-label="Responder sin mi perfil"
                  />
                  Responder sin mi perfil
                </label>
                <Button type="button" size="sm" variant="ghost" onClick={() => setSheet("profile")}>
                  Mi perfil
                </Button>
              </>
            ) : (
              <Button type="button" size="sm" variant="soft" onClick={() => setSheet(authorized ? "profile" : "consent")}>
                Personalizar con mi perfil de subsidio
              </Button>
            )}
          </div>
        </div>
      </section>

      <aside aria-label="Proyecto" className="hidden min-h-0 overflow-y-auto lg:block">
        {panel}
      </aside>

      <Sheet open={listOpen} onOpenChange={setListOpen} title="Tus conversaciones" className="lg:hidden">
        {list(false)}
      </Sheet>
      <Sheet
        open={panelOpen}
        onOpenChange={setPanelOpen}
        title={project ? "Proyecto" : "Proyectos"}
        className="lg:hidden"
      >
        {panel}
      </Sheet>
      <Sheet
        open={sheet !== null}
        onOpenChange={closeSheet}
        title={sheet === "profile" ? "Mi perfil" : "Personalizar con mi perfil de subsidio"}
      >
        {sheet === "consent" && (
          <ProfileConsent
            notice={texts.notice}
            minimumWage={minimumWage}
            suggestion={suggestion}
            initial={profile}
            onSave={authorize}
          />
        )}
        {sheet === "profile" && (
          <MyProfile
            key={profileKey}
            profile={profile}
            kept={ACCOUNT_DATA_ENABLED ? kept : null}
            subjectRef={privacy.subjectRef}
            records={answer ? [recordOf(answer)] : privacy.records}
            authorized={authorized}
            minimumWage={minimumWage}
            onChange={(next) => {
              writeProfile(privacyStorage.current, next);
              setProfile(next);
            }}
            onDelete={() => {
              clearProfile(privacyStorage.current);
              setProfile(null);
            }}
            onDownload={download}
            onWithdraw={withdraw}
            onAuthorize={() => setSheet("consent")}
          />
        )}
      </Sheet>
    </div>
  );
}
