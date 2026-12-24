/**
 * What this browser knows of what the account keeps (SPEC 17b): whether what is on screen is the
 * same, and which version of the account this browser has already seen. It holds dates only, never
 * an amount, and it is small: the calculator loads it before anyone signs in.
 */
import { localStorageOrNull, readJson, writeJson } from "../browser-storage";
import type { StoredFinances } from "../finances-store";
import type { StoredProfile } from "../profile-store";
import { savedAccount } from "./session";

export const MARKS_KEY = "sobreplano.guardado.v1";

export type KeptKind = "simulation" | "profile";
/** A copy in the account and when it was saved. */
export type Kept<T> = { value: T; savedAt: string };
/** What the save line says. */
export type KeptStatus = "unsaved" | "saved" | "changed";

type Marks = { account: string; simulation?: string; profile?: string; advisorAsked?: true };

/** The marks of whoever is signed in; another account's say nothing about this one. */
function marks(storage: Storage | null): Marks | null {
  const account = savedAccount(storage)?.id;
  if (!account) return null;
  const saved = readJson(storage, MARKS_KEY) as Partial<Marks> | null;
  return saved?.account === account ? (saved as Marks) : { account };
}

function write(change: Partial<Marks>, storage: Storage | null) {
  const now = marks(storage);
  if (now) writeJson(storage, MARKS_KEY, { ...now, ...change });
}

/**
 * Whether this browser saved that version or took it: then what differs here was changed after, and
 * saving replaces it. Any other version is somebody's work on another device, and the person chooses.
 */
export function isSeen(kind: KeptKind, savedAt: string, storage = localStorageOrNull()): boolean {
  return marks(storage)?.[kind] === savedAt;
}

export function markSeen(kind: KeptKind, savedAt: string, storage = localStorageOrNull()): void {
  write({ [kind]: savedAt }, storage);
}

/** Whether "¿El asesor puede usar tu perfil en todos tus dispositivos?" was already asked here. */
export function wasAdvisorAsked(storage = localStorageOrNull()): boolean {
  return marks(storage)?.advisorAsked === true;
}

export function markAdvisorAsked(storage = localStorageOrNull()): void {
  write({ advisorAsked: true }, storage);
}

/** The same simulation, whenever each one was saved. */
export function sameSimulation(a: StoredFinances, b: StoredFinances): boolean {
  const rate = ({ rate }: StoredFinances) => (rate.source === "custom" ? rate.eaPct : null);
  return (
    a.incomeCop === b.incomeCop &&
    a.savingsCop === b.savingsCop &&
    a.housing === b.housing &&
    a.monthsToDelivery === b.monthsToDelivery &&
    a.years === b.years &&
    a.downPaymentPct === b.downPaymentPct &&
    rate(a) === rate(b)
  );
}

export function sameProfile(a: StoredProfile, b: StoredProfile): boolean {
  return a.incomeBracket === b.incomeBracket && a.caja === b.caja;
}

/** A simulation worth keeping has the income or the savings; the rest are defaults. */
export function hasMoney({ incomeCop, savingsCop }: StoredFinances): boolean {
  return incomeCop !== null || savingsCop !== null;
}

/** `seen` is isSeen of the account's version. A version nobody chose yet still counts as unsaved. */
export function statusOf<T>(
  here: T | null,
  kept: Kept<T> | null,
  seen: boolean,
  same: (a: T, b: T) => boolean,
): KeptStatus {
  if (!kept) return "unsaved";
  if (here === null || same(here, kept.value)) return "saved";
  return seen ? "changed" : "unsaved";
}
